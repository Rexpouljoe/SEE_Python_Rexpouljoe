"""Pure business rules. No Flask and no SQL here, so they are easy to test and explain."""
import math
from datetime import datetime

MAX_FAILED_ATTEMPTS = 3
FIRST_HOUR_FEE = 20
EXTRA_HOUR_FEE = 10
MAX_FEE = 100
STORE_FORMAT = "%Y-%m-%d %H:%M:%S"          # format saved in the database
INPUT_FORMATS = ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", STORE_FORMAT)  # browser / manual input


def normalize_vehicle_number(text):
    """'  ka01ab1234 ' -> 'KA01AB1234' so duplicates are caught regardless of case/spaces."""
    return (text or "").strip().upper()


def parse_datetime(text):
    """Convert text to a datetime. Returns None if the text is not a valid date-time."""
    for fmt in INPUT_FORMATS:
        try:
            return datetime.strptime((text or "").strip(), fmt)
        except ValueError:
            continue
    return None


def calculate_parking_charge(entry_time, exit_time):
    """Return (billed_hours, fee). Raises ValueError if exit is before entry."""
    if exit_time < entry_time:
        raise ValueError("Exit time cannot be earlier than entry time.")
    seconds = (exit_time - entry_time).total_seconds()
    billed_hours = max(1, math.ceil(seconds / 3600))   # part hours count as full hours
    fee = min(FIRST_HOUR_FEE + max(billed_hours - 1, 0) * EXTRA_HOUR_FEE, MAX_FEE)
    return billed_hours, fee
