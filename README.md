# Smart Parking Manager

Flask + SQLite + Jinja2 web app for a mall parking lot (5 Car slots, 5 Bike slots).

## Run
```
pip install -r requirements.txt
python app.py          # open http://127.0.0.1:5000
python test_parking.py # automated checks
```
The database `parking.db` is created and seeded automatically on first run (delete it to reset demo data).

## Demo logins
| Role | Username | Password |
|---|---|---|
| Manager | manager1 | manager123 |
| Attendant | attendant1 / attendant2 | att123 |

## Rules implemented
- 3 failed logins block the username (even with the right password afterwards). Unblock: delete `parking.db` or run
  `python -c "import db,app; c=db.connect(app.app.config['DATABASE']); db.reset_failed_attempts(c,'attendant1')"`
- First free slot of the requested type; duplicate vehicles and full types refused.
- Charge: Rs. 20 first hour + Rs. 10 per extra hour, part hours rounded up, max Rs. 100.
- Manager is read-only (403 on `/entry` and `/exit`).

## Files
`app.py` routes/session, `rules.py` pure logic, `db.py` SQLite, `templates/` HTML, `static/style.css`, `test_parking.py` tests.
