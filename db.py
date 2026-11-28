"""All SQLite code: connection, tables, seeding and small query helpers."""
import sqlite3
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash
from rules import STORE_FORMAT

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('attendant', 'manager'))
);
CREATE TABLE IF NOT EXISTS parking_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_number TEXT UNIQUE NOT NULL,
    vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('Car', 'Bike'))
);
CREATE TABLE IF NOT EXISTS parking_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_id INTEGER NOT NULL REFERENCES parking_slots(id),
    vehicle_number TEXT NOT NULL,
    vehicle_type TEXT NOT NULL,
    entry_time TEXT NOT NULL,
    exit_time TEXT,            -- NULL while the vehicle is still parked
    charge INTEGER
);
CREATE TABLE IF NOT EXISTS login_attempts (
    username TEXT PRIMARY KEY,
    failed_count INTEGER NOT NULL DEFAULT 0
);
"""

# A slot is Occupied when it has a record with no exit_time.
SLOTS_SQL = """
SELECT s.id, s.slot_number, s.vehicle_type, r.id AS record_id, r.vehicle_number, r.entry_time,
       CASE WHEN r.id IS NULL THEN 'Free' ELSE 'Occupied' END AS status
FROM parking_slots s
LEFT JOIN parking_records r ON r.slot_id = s.id AND r.exit_time IS NULL
ORDER BY s.id
"""


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(path):
    """Create tables and seed demo data the first time the app starts."""
    conn = connect(path)
    conn.executescript(SCHEMA)
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        seed_demo_data(conn)
    conn.commit()
    conn.close()


def seed_demo_data(conn):
    for name, pwd, role in [("manager1", "manager123", "manager"),
                            ("attendant1", "att123", "attendant"),
                            ("attendant2", "att123", "attendant")]:
        conn.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                     (name, generate_password_hash(pwd), role))
    for i in range(1, 6):
        conn.execute("INSERT INTO parking_slots (slot_number, vehicle_type) VALUES (?, 'Car')", (f"C-{i:02d}",))
    for i in range(1, 6):
        conn.execute("INSERT INTO parking_slots (slot_number, vehicle_type) VALUES (?, 'Bike')", (f"B-{i:02d}",))
    now = datetime.now()
    # Two pre-parked vehicles so the dashboards and Exit/Charge work immediately.
    for slot_id, number, vtype, ago in [(1, "KA01AB1234", "Car", timedelta(hours=2, minutes=30)),
                                        (6, "KA05XY9999", "Bike", timedelta(minutes=45))]:
        conn.execute("INSERT INTO parking_records (slot_id, vehicle_number, vehicle_type, entry_time) VALUES (?,?,?,?)",
                     (slot_id, number, vtype, (now - ago).strftime(STORE_FORMAT)))


# ---------- users and login attempts ----------
def get_user(conn, username):
    return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()


def get_failed_attempts(conn, username):
    row = conn.execute("SELECT failed_count FROM login_attempts WHERE username = ?", (username,)).fetchone()
    return row["failed_count"] if row else 0


def add_failed_attempt(conn, username):
    conn.execute("INSERT INTO login_attempts (username, failed_count) VALUES (?, 1) "
                 "ON CONFLICT(username) DO UPDATE SET failed_count = failed_count + 1", (username,))
    conn.commit()
    return get_failed_attempts(conn, username)


def reset_failed_attempts(conn, username):
    conn.execute("DELETE FROM login_attempts WHERE username = ?", (username,))
    conn.commit()


# ---------- slots and parking records ----------
def get_slots(conn):
    return conn.execute(SLOTS_SQL).fetchall()


def get_parked_vehicles(conn):
    return conn.execute(
        "SELECT r.id, r.vehicle_number, r.vehicle_type, r.entry_time, s.slot_number "
        "FROM parking_records r JOIN parking_slots s ON s.id = r.slot_id "
        "WHERE r.exit_time IS NULL ORDER BY s.id").fetchall()


def find_parked_vehicle(conn, vehicle_number):
    return conn.execute("SELECT id FROM parking_records WHERE vehicle_number = ? AND exit_time IS NULL",
                        (vehicle_number,)).fetchone()


def find_first_free_slot(conn, vehicle_type):
    """Lowest-numbered free slot of the requested type."""
    return conn.execute(
        "SELECT id, slot_number FROM parking_slots WHERE vehicle_type = ? "
        "AND id NOT IN (SELECT slot_id FROM parking_records WHERE exit_time IS NULL) "
        "ORDER BY id ASC LIMIT 1", (vehicle_type,)).fetchone()


def create_record(conn, slot_id, vehicle_number, vehicle_type, entry_time):
    conn.execute("INSERT INTO parking_records (slot_id, vehicle_number, vehicle_type, entry_time) VALUES (?,?,?,?)",
                 (slot_id, vehicle_number, vehicle_type, entry_time))
    conn.commit()


def get_open_record(conn, record_id):
    return conn.execute(
        "SELECT r.*, s.slot_number FROM parking_records r JOIN parking_slots s ON s.id = r.slot_id "
        "WHERE r.id = ? AND r.exit_time IS NULL", (record_id,)).fetchone()


def close_record(conn, record_id, exit_time, charge):
    conn.execute("UPDATE parking_records SET exit_time = ?, charge = ? WHERE id = ?",
                 (exit_time, charge, record_id))
    conn.commit()
