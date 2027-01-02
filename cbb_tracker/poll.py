"""The AP Top 25, pieced together from the ranks ESPN prints on its all-Division I scoreboard, saved to data/cbb/poll.json.

Power 4 games alone miss ranked teams from other conferences. ESPN's own rankings feed isn't used because it currently returns only the
Coaches Poll (checked 2027-01-02), while every rank shown elsewhere in Dime is the AP's.

Polls come out on Mondays, so only ranks seen since Monday count. The run's own scoreboards usually cover most teams; if some are still
missing, one sweep a day looks a few days back and ahead. A ranked team with no game in that window is missing until it has one.
{"date": "2027-01-02", "swept": "2027-01-02", "ranks": [{"rank": 1, "abbr": "ILL", "name": "Illinois", "rec": "12-1", "seen": "2027-01-02"}, ...]}
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from . import espn


def collect(games: list[dict], ranks: dict[str, dict]) -> None:
    """Add every ranked team in these games, oldest first, so the newest game wins."""
    for g in sorted(games, key=lambda g: str(g.get("date"))):
        for s in ("home", "away"):
            t = g.get(s) or {}
            ab, seen = t.get("abbr"), str(g.get("date"))
            if ab and seen >= ranks.get(ab, {}).get("seen", ""):
                if t.get("rank"):
                    ranks[ab] = {"rank": t["rank"], "abbr": ab, "name": t.get("loc") or ab, "rec": t.get("record") or None, "seen": seen}
                else:
                    ranks.pop(ab, None)


def run(data_dir: Path, today: date, games: list[dict], fetch: Callable | None = None) -> dict:
    fetch = fetch or (lambda d: espn.parse_scoreboard(espn.fetch_scoreboard(d), d))
    path = data_dir / "poll.json"
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        old = {}
    monday = today - timedelta(days=today.weekday())
    week = lambda gs: [g for g in gs if str(g.get("date")) >= monday.isoformat()]                # noqa: E731
    ranks = {r["abbr"]: r for r in old.get("ranks") or [] if r["seen"] >= monday.isoformat()}
    collect(week(games), ranks)
    swept = old.get("swept")
    if len(ranks) < 25 and swept != today.isoformat():
        for i in range((today - monday).days + 5):
            collect(week(fetch(monday + timedelta(days=i))), ranks)
        swept = today.isoformat()
    out = sorted(ranks.values(), key=lambda r: (r["rank"], r["abbr"]))
    path.write_text(json.dumps({"date": today.isoformat(), "swept": swept, "ranks": out}, indent=0), encoding="utf-8")
    return {"teams": len(out)}
