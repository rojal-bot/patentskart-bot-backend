"""
calendar_manager.py

Handles:
- Looking up today's (or any weekday's) fixed content type
- Updating the calendar based on a natural-language request like
  "change Tuesday to a giveaway post" or
  "I want to change the calendar info: Friday should be a quiz"
"""

import json
import os
from datetime import datetime

CALENDAR_PATH = os.path.join(os.path.dirname(__file__), "calendar_data.json")

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def load_calendar():
    with open(CALENDAR_PATH, "r") as f:
        return json.load(f)


def save_calendar(data):
    with open(CALENDAR_PATH, "w") as f:
        json.dump(data, f, indent=2)


def get_today_entry():
    """Returns today's fixed content type and description."""
    today_name = datetime.now().strftime("%A")  # e.g. "Monday"
    calendar = load_calendar()
    return today_name, calendar.get(today_name, {"type": "none", "description": ""})


def get_day_entry(day_name):
    """Returns a specific day's entry. day_name is case-insensitive."""
    calendar = load_calendar()
    for day in WEEKDAYS:
        if day.lower() == day_name.lower():
            return day, calendar.get(day, {"type": "none", "description": ""})
    return None, None


def update_day(day_name, new_type, new_description=None):
    """
    Updates a single day's content type (and optionally description).
    Returns (success: bool, message: str)
    """
    calendar = load_calendar()
    matched_day = None
    for day in WEEKDAYS:
        if day.lower() == day_name.lower():
            matched_day = day
            break

    if not matched_day:
        return False, f"'{day_name}' is not a valid day of the week."

    calendar[matched_day]["type"] = new_type
    if new_description:
        calendar[matched_day]["description"] = new_description

    save_calendar(calendar)
    return True, f"Updated {matched_day} to: {new_type}"


def is_calendar_edit_request(user_message: str) -> bool:
    """
    Quick heuristic check to see if a message is likely a calendar-edit request,
    before sending it to the AI for structured parsing.
    """
    triggers = [
        "change the calendar",
        "change calendar",
        "update the calendar",
        "update calendar",
        "calendar info",
        "edit the calendar",
    ]
    lowered = user_message.lower()
    return any(t in lowered for t in triggers)
