"""Flask routes, session handling and access control. HTML lives in templates/."""
import os
from datetime import datetime
from functools import wraps
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

import db
from rules import (MAX_FAILED_ATTEMPTS, STORE_FORMAT, calculate_parking_charge,
                   normalize_vehicle_number, parse_datetime)

app = Flask(__name__)
app.secret_key = "change-this-secret-key-for-demo"
app.config["DATABASE"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "parking.db")


def get_db():
    """One SQLite connection per request."""
    if "db" not in g:
        g.db = db.connect(app.config["DATABASE"])
    return g.db


@app.teardown_appcontext
def close_db(_error):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


# ---------- access-control decorators ----------
def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def role_required(role):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(*args, **kwargs):
            if session.get("role") != role:
                abort(403)          # backend block, not just a hidden button
            return view(*args, **kwargs)
        return wrapper
    return decorator


@app.errorhandler(403)
def forbidden(_error):
    return render_template("login.html", forbidden=True), 403


# ---------- login / logout ----------
@app.route("/")
def home():
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")
    conn = get_db()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    # Locked accounts stay locked even with the correct password.
    if db.get_failed_attempts(conn, username) >= MAX_FAILED_ATTEMPTS:
        flash("Account blocked after 3 failed attempts. Contact the manager.", "error")
        return render_template("login.html"), 403

    user = db.get_user(conn, username)
    if user and check_password_hash(user["password_hash"], password):
        db.reset_failed_attempts(conn, username)
        session.clear()
        session.update(user_id=user["id"], username=user["username"], role=user["role"])
        return redirect(url_for("dashboard"))

    failed = db.add_failed_attempt(conn, username)
    if failed >= MAX_FAILED_ATTEMPTS:
        flash("Wrong details. Account is now blocked after 3 failed attempts.", "error")
    else:
        flash(f"Wrong username or password. {MAX_FAILED_ATTEMPTS - failed} attempt(s) left.", "error")
    return render_template("login.html"), 401


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for("login"))


# ---------- dashboards ----------
@app.route("/dashboard")
@login_required
def dashboard():
    conn = get_db()
    slots = db.get_slots(conn)
    stats = {"free": sum(s["status"] == "Free" for s in slots),
             "occupied": sum(s["status"] == "Occupied" for s in slots)}
    if session["role"] == "manager":
        return render_template("manager_dashboard.html", slots=slots, stats=stats,
                               parked=db.get_parked_vehicles(conn))
    return render_template("attendant_dashboard.html", slots=slots, stats=stats,
                           now_input=datetime.now().strftime("%Y-%m-%dT%H:%M"))


# ---------- attendant-only actions ----------
@app.route("/entry", methods=["POST"])
@role_required("attendant")
def entry():
    conn = get_db()
    vehicle_number = normalize_vehicle_number(request.form.get("vehicle_number"))
    vehicle_type = request.form.get("vehicle_type", "")
    if not vehicle_number or vehicle_type not in ("Car", "Bike"):
        flash("Enter a vehicle number and choose Car or Bike.", "error")
    elif db.find_parked_vehicle(conn, vehicle_number):
        flash(f"{vehicle_number} is already parked and cannot be entered again.", "error")
    else:
        slot = db.find_first_free_slot(conn, vehicle_type)
        if slot is None:
            flash(f"Entry refused: all {vehicle_type} slots are full.", "error")
        else:
            db.create_record(conn, slot["id"], vehicle_number, vehicle_type,
                             datetime.now().strftime(STORE_FORMAT))
            flash(f"{vehicle_number} parked in slot {slot['slot_number']}.", "success")
    return redirect(url_for("dashboard"))


@app.route("/exit", methods=["POST"])
@role_required("attendant")
def exit_vehicle():
    conn = get_db()
    record = None
    if request.form.get("record_id", "").isdigit():
        record = db.get_open_record(conn, int(request.form["record_id"]))
    exit_time = parse_datetime(request.form.get("exit_time"))
    if record is None:
        flash("That vehicle is not currently parked.", "error")
    elif exit_time is None:
        flash("Enter a valid exit date and time.", "error")
    else:
        try:
            hours, fee = calculate_parking_charge(parse_datetime(record["entry_time"]), exit_time)
        except ValueError:
            flash("Exit time cannot be earlier than entry time.", "error")
        else:
            db.close_record(conn, record["id"], exit_time.strftime(STORE_FORMAT), fee)
            flash(f"{record['vehicle_number']} left slot {record['slot_number']}. "
                  f"Duration billed: {hours} hour(s). Fee collected: Rs. {fee}.", "success")
    return redirect(url_for("dashboard"))


db.init_db(app.config["DATABASE"])

if __name__ == "__main__":
    app.run(debug=True)
