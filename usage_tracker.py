"""
usage_tracker.py

Tracks how many AI calls have been made today, so the bot can
gracefully stop before hitting the free-tier API limit.

Gemini 2.0 Flash free tier (check current limits at
https://ai.google.dev/gemini-api/docs/rate-limits since these change):
roughly 1500 requests/day as of writing. We default to a safer
internal cap so you have buffer room.
"""

import json
import os
from datetime import date

USAGE_PATH = os.path.join(os.path.dirname(__file__), "usage_data.json")

DAILY_LIMIT = 200  # conservative internal cap, adjust as needed


def _load():
    if not os.path.exists(USAGE_PATH):
        return {"date": str(date.today()), "count": 0}
    with open(USAGE_PATH, "r") as f:
        data = json.load(f)
    if data.get("date") != str(date.today()):
        data = {"date": str(date.today()), "count": 0}
    return data


def _save(data):
    with open(USAGE_PATH, "w") as f:
        json.dump(data, f)


def can_make_request():
    data = _load()
    return data["count"] < DAILY_LIMIT


def record_request():
    data = _load()
    data["count"] += 1
    _save(data)
    return data["count"]


def remaining_today():
    data = _load()
    return max(0, DAILY_LIMIT - data["count"])
