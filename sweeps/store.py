"""State (data/state.json) and entry log (data/entries.csv)."""
import csv
import json
import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

DATA = os.environ.get("SWEEPS_DATA", "data")
STATE = os.path.join(DATA, "state.json")
LOG = os.path.join(DATA, "entries.csv")
TZ = ZoneInfo(os.environ.get("SWEEPS_TZ", "America/Denver"))


def today():
    return datetime.now(TZ).date().isoformat()


def load_state():
    if os.path.exists(STATE):
        with open(STATE) as f:
            s = json.load(f)
    else:
        s = {}
    s.setdefault("sweeps", {})
    s.setdefault("seen_listings", {})
    # forget listings older than 90 days so the file stays small
    cutoff = (date.fromisoformat(today()) - timedelta(days=90)).isoformat()
    s["seen_listings"] = {k: v for k, v in s["seen_listings"].items() if v >= cutoff}
    return s


def save_state(s):
    os.makedirs(DATA, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=1, sort_keys=True)
    os.replace(tmp, STATE)


def log_entry(sid, sweep, result, detail=""):
    os.makedirs(DATA, exist_ok=True)
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "result", "prize", "title", "frequency", "end_date", "entry_url", "detail"])
        w.writerow([
            datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), result, sweep["prize"], sweep["title"],
            sweep["frequency"], sweep.get("end_date") or "", sweep["entry_url"], detail[:200],
        ])


def is_due(sweep, on=None):
    on = date.fromisoformat(on or today())
    if sweep["status"] != "active":
        return False
    if sweep.get("end_date") and sweep["end_date"] < on.isoformat():
        sweep["status"] = "ended"
        return False
    last = sweep.get("last_entered")
    if not last:
        return True
    last = date.fromisoformat(last)
    gap = {"daily": 1, "weekly": 7, "monthly": 30}.get(sweep["frequency"])
    if gap is None:  # single entry, already done
        sweep["status"] = "done"
        return False
    return (on - last).days >= gap
