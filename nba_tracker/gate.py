"""Which triggers do a data run. The triggers fire every few minutes; only the first one in each slot runs.

Central time:
  6 AM - 2 PM    one slot per hour
  2 PM - 11 PM   one slot per half hour
  11 PM - 6 AM   three-hour slots starting 11 PM, 2 AM and 5 AM (the last is cut short at 6 AM)

Standard library only: the workflow runs this file directly, before anything is installed.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
STATE = Path("data/refresh/state.json")


def slot(at: datetime) -> str:
    """The Central-time start of the slot `at` falls in."""
    t = at.astimezone(CENTRAL).replace(second=0, microsecond=0, tzinfo=None)
    if 6 <= t.hour < 14:
        start = t.replace(minute=0)
    elif 14 <= t.hour < 23:
        start = t.replace(minute=30 if t.minute >= 30 else 0)
    else:
        since_11pm = (t.hour - 23) % 24
        start = t.replace(minute=0) - timedelta(hours=since_11pm % 3)
    return start.strftime("%Y-%m-%d %H:%M")


def should_run(last: str | None, now: datetime) -> bool:
    try:
        then = datetime.fromisoformat(last.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return True
    return slot(then) != slot(now)


def main() -> None:
    try:
        last = json.loads(STATE.read_text(encoding="utf-8"))["summary"]["at"]
    except (OSError, ValueError, KeyError, TypeError):
        last = None
    forced = os.environ.get("EVENT") == "push" or os.environ.get("FORCE") == "true"
    run = str(forced or should_run(last, datetime.now(timezone.utc))).lower()
    print(f"last run: {last or 'none'}; run={run}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"run={run}\n")


if __name__ == "__main__":
    main()
