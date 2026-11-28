"""Automated checks using Flask's test_client. Run: python test_parking.py"""
import os, tempfile, unittest
from datetime import datetime, timedelta

import db
from app import app
from rules import STORE_FORMAT, calculate_parking_charge, normalize_vehicle_number, parse_datetime

FMT = "%Y-%m-%dT%H:%M"


def fresh_client():
    """New temporary database + client for every test."""
    handle, path = tempfile.mkstemp(suffix=".db")
    os.close(handle)
    os.remove(path)
    app.config.update(DATABASE=path, TESTING=True)
    db.init_db(path)
    return app.test_client(), path


def login(client, user, pwd):
    return client.post("/login", data={"username": user, "password": pwd})


def park(client, number, vtype="Car"):
    return client.post("/entry", data={"vehicle_number": number, "vehicle_type": vtype}, follow_redirects=True)


class PricingTests(unittest.TestCase):
    def fee(self, minutes):
        start = datetime(2026, 1, 1, 8, 0)
        return calculate_parking_charge(start, start + timedelta(minutes=minutes))

    def test_pricing_edge_cases(self):
        self.assertEqual(self.fee(30), (1, 20))
        self.assertEqual(self.fee(60), (1, 20))
        self.assertEqual(self.fee(61), (2, 30))
        self.assertEqual(self.fee(9 * 60), (9, 100))
        self.assertEqual(self.fee(15 * 60), (15, 100))

    def test_exit_before_entry_raises(self):
        start = datetime(2026, 1, 1, 8, 0)
        with self.assertRaises(ValueError):
            calculate_parking_charge(start, start - timedelta(minutes=1))

    def test_helpers(self):
        self.assertEqual(normalize_vehicle_number("  ka01ab1234 "), "KA01AB1234")
        self.assertIsNone(parse_datetime("not a date"))


class AppTests(unittest.TestCase):
    def test_login_lockout_after_3_failures(self):
        c, _ = fresh_client()
        for _ in range(3):
            login(c, "attendant1", "wrong")
        self.assertEqual(login(c, "attendant1", "att123").status_code, 403)   # correct password still blocked
        self.assertEqual(c.get("/dashboard").status_code, 302)

    def test_protected_pages_need_login_and_logout_ends_session(self):
        c, _ = fresh_client()
        self.assertEqual(c.get("/dashboard").status_code, 302)
        self.assertEqual(c.post("/entry", data={}).status_code, 302)
        login(c, "attendant1", "att123")
        self.assertEqual(c.get("/dashboard").status_code, 200)
        c.get("/logout")
        self.assertEqual(c.get("/dashboard").status_code, 302)

    def test_duplicate_vehicle_blocked_case_insensitive(self):
        c, _ = fresh_client()
        login(c, "attendant1", "att123")
        self.assertIn(b"parked in slot C-02", park(c, "ka77zz0001").data)
        self.assertIn(b"already parked", park(c, "KA77ZZ0001").data)
        self.assertIn(b"already parked", park(c, "ka01ab1234").data)   # pre-seeded vehicle

    def test_first_free_slot_and_full_type_refused(self):
        c, _ = fresh_client()
        login(c, "attendant1", "att123")
        for i in range(2, 6):                       # C-01 is pre-occupied; fill C-02..C-05
            self.assertIn(f"slot C-0{i}".encode(), park(c, f"CAR{i}").data)
        self.assertIn(b"all Car slots are full", park(c, "CAR99").data)
        self.assertIn(b"parked in slot B-02", park(c, "BIKE1", "Bike").data)   # bikes unaffected

    def test_exit_charge_and_slot_freed(self):
        c, path = fresh_client()
        login(c, "attendant1", "att123")
        conn = db.connect(path)
        rec = db.get_parked_vehicles(conn)[0]       # KA01AB1234 in C-01
        entry = parse_datetime(rec["entry_time"])
        exit_text = (entry + timedelta(hours=15)).strftime(FMT)
        page = c.post("/exit", data={"record_id": rec["id"], "exit_time": exit_text}, follow_redirects=True)
        self.assertIn(b"Fee collected: Rs. 100", page.data)
        self.assertEqual(db.find_first_free_slot(conn, "Car")["slot_number"], "C-01")

    def test_exit_before_entry_rejected(self):
        c, path = fresh_client()
        login(c, "attendant1", "att123")
        rec = db.get_parked_vehicles(db.connect(path))[0]
        early = (parse_datetime(rec["entry_time"]) - timedelta(hours=1)).strftime(FMT)
        page = c.post("/exit", data={"record_id": rec["id"], "exit_time": early}, follow_redirects=True)
        self.assertIn(b"cannot be earlier", page.data)
        self.assertEqual(len(db.get_parked_vehicles(db.connect(path))), 2)    # still parked

    def test_manager_blocked_from_entry_and_exit(self):
        c, path = fresh_client()
        login(c, "manager1", "manager123")
        self.assertEqual(c.post("/entry", data={"vehicle_number": "X1", "vehicle_type": "Car"}).status_code, 403)
        self.assertEqual(c.post("/exit", data={"record_id": 1, "exit_time": "2026-01-01T10:00"}).status_code, 403)
        self.assertEqual(len(db.get_parked_vehicles(db.connect(path))), 2)
        page = c.get("/dashboard")
        self.assertIn(b"KA01AB1234", page.data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
