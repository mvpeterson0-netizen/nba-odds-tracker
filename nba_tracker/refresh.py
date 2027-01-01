"""Line refresh every run (the workflow does one data run per time slot, see gate.py), NBA and college.

Runs after both scheduled pulls. For every game on today's (Central) slate that hasn't tipped, it re-pulls the lines so
the board and bet-slip links stay current. It is kept apart from the graded record:
  data/prop_captures/, odds_log, data/cbb/*_captures.csv are never touched; the 1-hour pre-game pull is still the
  graded line.
  data/refresh/moves/<date>.csv          NBA props, only lines whose number or price changed
  data/refresh/game_moves/<date>.csv     NBA moneyline/spread/total, changes only
  data/cbb/refresh/moves/<date>.csv      college player points, changes only
  data/cbb/refresh/line_moves/<date>.csv college spread/total, changes only
  data/refresh/state.json                last refresh per game and a summary of the last pass

Requests: PropLine counts every call against a daily limit that resets at 00:00 UTC. Scheduled pulls come first; refresh
spends only what is left over. If the slate is too big to refresh every run until the reset, the interval is
stretched (every 2nd, 3rd... half hour) instead of running out early. Tiers in order: NBA game lines, NBA props, college game
lines, college player points.
"""

from __future__ import annotations

import csv
import json
import logging
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import odds, props
from .names import clean_player
from .props import (BOOKS, CAPTURE_FIELDS, CENTRAL, CORE, NBA_MORNING_AT, MORNING_AT, _append_csv, _credits, _read_csv, iso,
                    parse_event_links, parse_event_props, parse_iso, read_captures, save_links, utcnow)

log = logging.getLogger(__name__)

EVERY = timedelta(minutes=30)        # the shortest slot in gate.py
SLACK = timedelta(minutes=8)          # runs don't land exactly 30 minutes apart
CUSHION = 30                          # requests always left unspent
STALE = timedelta(minutes=30)         # ignore an events list older than this
PULL_TYPE = "refresh"


# ---------- reading the change files (used by the site builders)

def upcoming_rows(folder: Path, now: datetime) -> list[dict]:
    """Refresh rows for games that haven't tipped. Finished games are shown and graded from the scheduled pulls only."""
    rows = []
    for f in sorted(folder.glob("*.csv"))[-2:]:
        for r in _read_csv(f):
            try:
                if parse_iso(r["commence_utc"]) > now:
                    if r.get("player"):
                        r["player"] = clean_player(r["player"])
                    rows.append(r)
            except (KeyError, ValueError):
                continue
    return rows


# ---------- change detection

def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def changed(new: list[dict], old: list[dict], keys: tuple, values: tuple, time_field: str = "captured_at") -> list[dict]:
    """Rows of every group (e.g. one player's line at one book) whose values differ from its latest earlier capture."""
    def group(rows):
        out: dict[tuple, list] = {}
        for r in rows:
            out.setdefault(tuple(str(r.get(k)) for k in keys), []).append(r)
        return out

    def signature(rows):
        return sorted(tuple(str(_num(r.get(v))) if v in ("point", "price") else str(r.get(v)) for v in values) for r in rows)

    before = {}
    for k, rows in group(old).items():
        last = max(r[time_field] for r in rows)
        before[k] = signature([r for r in rows if r[time_field] == last])
    return [r for k, rows in group(new).items() if signature(rows) != before.get(k) for r in rows]


# ---------- planning

def runs_left(now: datetime, until: datetime) -> int:
    reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, math.ceil((min(until, reset) - now) / EVERY))


def step_for(starts: list[datetime], spare: float, now: datetime) -> tuple[int, float]:
    """(refresh every N runs, requests this tier will use before the reset) for one request per game. 0 = can't afford."""
    need = sum(runs_left(now, t) for t in starts)
    if not need or spare <= 0:
        return 0, 0
    step = max(1, math.ceil(need / spare))
    return step, need / step


def due(last: str | None, step: int, now: datetime) -> bool:
    return step > 0 and (not last or now - parse_iso(last) >= EVERY * step - SLACK)


def slate(events: list[dict], now: datetime, opens) -> list[dict]:
    """Today's (Central) games that haven't tipped, once the morning pull time has passed."""
    local = now.astimezone(CENTRAL)
    if local.time() < opens:
        return []
    out = []
    for ev in events:
        try:
            start = parse_iso(ev["commence_time"])
        except (KeyError, ValueError, TypeError):
            continue
        if start > now and start.astimezone(CENTRAL).date() == local.date():
            out.append(ev)
    return sorted(out, key=lambda e: e["commence_time"])


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _events(path: Path, now: datetime) -> list[dict]:
    d = _json(path)
    try:
        fresh = now - parse_iso(d["at"]) <= STALE
    except (KeyError, ValueError):
        fresh = False
    return d.get("events", []) if fresh else []


class Api:
    def __init__(self, key: str, remaining: int | None):
        self.key, self.remaining, self.stopped, self.calls = key, remaining, False, 0

    def get(self, url: str, **params):
        if self.stopped or (self.remaining is not None and self.remaining <= CUSHION):
            return None
        code, body, h = props._get(url, {"apiKey": self.key, "oddsFormat": "american", **params})
        self.calls += 1
        _, rem = _credits(h)
        if rem is not None:
            self.remaining = rem
        if code in (401, 429):
            self.stopped = True
        return body if code == 200 else None


def _props_game(api: Api, base: str, ev: dict, markets: list[str], data_dir: Path, history: list[dict],
                now: datetime) -> int | None:
    body = api.get(f"{base}/events/{ev['id']}/odds", bookmakers=",".join(BOOKS), markets=",".join(markets),
                   includeBookIds="true")
    if not isinstance(body, dict):
        return None
    captured = iso(now)
    mins = int((parse_iso(ev["commence_time"]) - now).total_seconds() // 60)
    rows = parse_event_props(body, captured, mins, PULL_TYPE)
    new = changed(rows, [r for r in history if r.get("event_id") == ev["id"]], ("book", "market", "player"),
                  ("side", "point", "price"))
    _append_csv(data_dir / "refresh" / "moves" / f"{now.astimezone(CENTRAL).date()}.csv", CAPTURE_FIELDS, new)
    history.extend(new)
    try:        # links are optional
        save_links(data_dir, ev["id"], parse_event_links(body, captured, PULL_TYPE), now)
    except Exception as e:
        log.warning("refresh links failed: %s", type(e).__name__)
    return len(new)


def run(data_dir: Path, keys: list[tuple[str, str]], now: datetime | None = None) -> dict:
    from cbb_tracker import lines as cbb_lines
    from cbb_tracker import props as cbb

    now = now or utcnow()
    cbb_dir = data_dir / "cbb"
    nba = slate(_events(data_dir / "refresh" / "events.json", now), now, NBA_MORNING_AT)
    college = slate(_events(cbb_dir / "refresh" / "events.json", now), now, MORNING_AT)
    summary = {"at": iso(now), "nba_games": len(nba), "cbb_games": len(college), "every_min": {}, "changed_rows": 0, "calls": 0}
    state_path = data_dir / "refresh" / "state.json"
    state = _json(state_path)
    last = state.get("last", {})
    if not keys or not (nba or college):
        state["summary"] = summary
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
        return summary

    # College runs after the NBA, so its balance is the newer one.
    rem = None
    for d in (data_dir, cbb_dir):
        for v in ((_json(d / "latest" / "run.json").get("props") or {}).get("credits") or {}).values():
            rem = v if v is not None else rem
    api = Api(keys[0][1], rem)

    starts = lambda evs: [parse_iso(e["commence_time"]) for e in evs]
    reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    # Held back: two /events calls on every run until the reset, the scheduled pulls still to come, and the cushion.
    reserve = 2 * runs_left(now, reset) + 2 * len(nba) + 2 * len(college) + CUSHION
    spare = float("inf") if rem is None else rem - reserve
    steps = {}
    for name, when in (("nba_lines", [max(starts(nba))] if nba else []), ("nba_props", starts(nba)),
                       ("cbb_lines", [max(starts(college))] if college else []), ("cbb_props", starts(college))):
        steps[name], used = step_for(when, spare, now)
        spare -= used
        if when:
            summary["every_min"][name] = steps[name] * 30
    today = now.astimezone(CENTRAL).date().isoformat()

    def recent(history, eid):
        """A scheduled pull just took this game's lines, so don't ask again."""
        return any(r.get("event_id") == eid and r.get("pull_type") != PULL_TYPE
                   and now - parse_iso(r["captured_at"]) < EVERY - SLACK for r in history)

    if nba and due(last.get("nba_lines"), steps["nba_lines"], now):
        body = api.get(odds.ODDS_URL, bookmakers=odds.GAME_BOOKS, markets=odds.DEFAULT_MARKETS)
        if isinstance(body, list):
            path = data_dir / "refresh" / "game_moves" / f"{today}.csv"
            rows = [{**r, "fetched_at": iso(now)} for r in odds.parse_odds(body, iso(now)) if not r["in_play"]]
            history = _read_csv(path) + _read_csv(data_dir / "odds_log" / f"{iso(now)[:7]}.csv")
            new = changed(rows, history, ("event_id", "book", "market"), ("outcome", "point", "price"), "fetched_at")
            _append_csv(path, odds.LOG_FIELDS, new)
            summary["changed_rows"] += len(new)
            last["nba_lines"] = iso(now)

    for name, evs, base, markets, folder in (("nba_props", nba, props.BASE, CORE, data_dir),
                                             ("cbb_props", college, cbb.BASE, cbb.MARKETS, cbb_dir)):
        if name == "cbb_props" and college and due(last.get("cbb_lines"), steps["cbb_lines"], now):
            body = api.get(f"{cbb.BASE}/odds", bookmakers=",".join(BOOKS), markets=",".join(cbb_lines.MARKETS),
                           includeBookIds="true")
            if isinstance(body, list):
                path = cbb_dir / "refresh" / "line_moves" / f"{today}.csv"
                rows = cbb_lines.parse_rows(body, {e["id"]: PULL_TYPE for e in college}, iso(now), now)
                history = _read_csv(cbb_dir / "line_captures.csv") + _read_csv(path)
                new = changed(rows, history, ("event_id", "book", "market"), ("name", "point", "price"))
                _append_csv(path, cbb_lines.LINE_FIELDS, new)
                try:        # links are optional
                    cbb_lines.save_links(cbb_dir, rows, now)
                except Exception as e:
                    log.warning("refresh cbb game links failed: %s", type(e).__name__)
                summary["changed_rows"] += len(new)
                last["cbb_lines"] = iso(now)
        ids = {e["id"] for e in evs}
        wanted = [e for e in evs if due(last.get(f"{name}:{e['id']}"), steps[name], now)]
        if not wanted:
            continue
        history = [r for r in read_captures(folder) if r.get("event_id") in ids]
        history += [r for r in upcoming_rows(folder / "refresh" / "moves", now) if r.get("event_id") in ids]
        for ev in wanted:
            if recent(history, ev["id"]):
                continue
            n = _props_game(api, base, ev, markets, folder, history, now)
            if n is not None:
                summary["changed_rows"] += n
                last[f"{name}:{ev['id']}"] = iso(now)

    summary.update(calls=api.calls, requests_left=api.remaining)
    live = {e["id"] for e in nba + college}
    state = {"last": {k: v for k, v in last.items() if ":" not in k or k.split(":", 1)[1] in live}, "summary": summary}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    log.info("refresh           %s", run(Path("data"), props.load_keys(dict(os.environ))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
