"""NBA player prop capture from PropLine.

Two captures per game:
  morning  — the first run at or after 7:00 AM Central on game day (retried each run
             until the books have posted props, as long as tip is more than ~70 min away)
  pregame  — the first run within PREGAME_WINDOW (~1 hour) of tip; if no run lands in
             the window, the next run before tip takes it. This is the graded line.

Each run:
  1. Calls /events — lists upcoming games and reports the requests left today.
  2. Pulls DraftKings + FanDuel main lines for every game that is due (one request per game:
     points, rebounds, assists, threes and the four combos).
  3. Appends every price to data/prop_captures/<month>.csv and every attempt to data/pull_log.csv.
     All of them are append-only: captured lines are irreplaceable.

Nothing is pulled at or after tip-off. The "credits" columns hold PropLine's daily requests.
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from .odds import KEY_VARS
from .propline import BASE as API, normalize

log = logging.getLogger(__name__)

BASE = f"{API}/basketball_nba"
COST = 1                                        # requests per call, however many markets
# Everything pulled, in one request per game. Combos are the books' own lines since 2026-12-24 (PropLine charges per
# request, not per market); build.py still estimates a combo for any player a book didn't post one for.
CORE = ["player_points", "player_rebounds", "player_assists", "player_threes", "player_points_rebounds_assists",
        "player_points_rebounds", "player_points_assists", "player_rebounds_assists"]
# Not pulled. Kept so older captures still map to known markets.
EXTRA = ["player_steals", "player_blocks"]
BOOKS = ["draftkings", "fanduel"]
CENTRAL = ZoneInfo("America/Chicago")
NBA_MORNING_AT = time(7, 0)                     # NBA morning pull: 7:00 AM Central on game day
MORNING_AT = time(8, 0)                         # college (cbb_tracker) morning pull: 8:00 AM Central
PREGAME_WINDOW = timedelta(minutes=70)          # pregame pull: first run within ~1 h of tip
PULLS_PER_GAME = 2
RESERVE = 0                                    # requests to leave untouched
GUARD_RESERVE = 40                             # requests kept back for pre-game pulls

CAPTURE_FIELDS = ["captured_at", "event_id", "commence_utc", "minutes_before", "home_team", "away_team",
                  "book", "market", "player", "side", "point", "price", "market_updated", "pull_type"]
# Bet-slip links: built from the book ids in the same response as the lines (propline.py).
# Only the latest pull of each game is kept, and only until tip. Never changes captures or grading.
LINKS_ENABLED = True
LINK_BOOKS = ["fanduel", "draftkings"]
LINK_FIELDS = ["event_id", "commence_utc", "pull_type", "captured_at", "book", "market", "player", "side",
               "point", "price", "outcome_link"]
PULL_FIELDS = ["at", "event_id", "matchup", "commence_utc", "minutes_before", "status", "markets",
               "rows", "credits_last", "credits_remaining", "key", "note", "pull_type"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _get(url: str, params: dict, timeout: float = 25.0) -> tuple[int, Any, dict]:
    """Single GET without retries (a retry could double-spend credits). Never logs the key."""
    try:
        r = requests.get(url, params=params, timeout=timeout,
                         headers={"User-Agent": "nba-odds-tracker/0.2", "Accept": "application/json"})
    except requests.RequestException as e:
        return 0, None, {"error": type(e).__name__}
    try:
        body = normalize(r.json())
    except ValueError:
        body = None
    return r.status_code, body, dict(r.headers)


def _credits(h: dict) -> tuple[int | None, int | None]:
    def num(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return None
    low = {k.lower(): v for k, v in h.items()}
    left = num(low.get("x-daily-remaining"))
    return (None if left is None else COST), left


def load_keys(env: dict) -> list[tuple[str, str]]:
    return [(var, env[var].strip()) for var in KEY_VARS if env.get(var, "").strip()]


def choose_key(remaining: dict, cost: int, tried=()) -> str | None:
    """The key with the most requests left today that can afford the call."""
    eligible = [lab for lab, rem in remaining.items()
                if lab not in tried and rem is not None and rem - RESERVE >= cost]
    return max(eligible, key=lambda lab: remaining[lab]) if eligible else None


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(rows)


def migrate_columns(path: Path, fields: list[str], default_type: str = "pregame") -> None:
    """Add the pull_type column to an older file in place (rows before it existed were pre-game pulls)."""
    if not path.exists():
        return
    with path.open(newline="", encoding="utf-8") as f:
        header = next(csv.reader(f), [])
    if header == fields:
        return
    rows = _read_csv(path)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({**r, "pull_type": r.get("pull_type") or default_type})
    tmp.replace(path)


def save_events(data_dir: Path, events: list[dict], now: datetime) -> None:
    """The upcoming games, for refresh.py (so it doesn't have to spend a request asking again)."""
    path = data_dir / "refresh" / "events.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    keep = [{k: e.get(k) for k in ("id", "commence_time", "home_team", "away_team")} for e in events]
    path.write_text(json.dumps({"at": iso(now), "events": keep}) + "\n", encoding="utf-8")


def read_captures(data_dir: Path) -> list[dict]:
    """Every captured price, oldest first. The NBA keeps one file per month (GitHub rejects files over 100 MiB);
    college still uses the single prop_captures.csv."""
    rows = _read_csv(data_dir / "prop_captures.csv")
    for f in sorted((data_dir / "prop_captures").glob("*.csv")):
        rows.extend(_read_csv(f))
    return rows


def append_captures(data_dir: Path, rows: list[dict]) -> None:
    months: dict[str, list] = {}
    for r in rows:
        months.setdefault(str(r["captured_at"])[:7], []).append(r)
    for month, part in sorted(months.items()):
        _append_csv(data_dir / "prop_captures" / f"{month}.csv", CAPTURE_FIELDS, part)


def done_pulls(data_dir: Path) -> tuple[set, set]:
    """(event, pull_type) pairs already captured, and pairs already logged as 'empty'."""
    done, empty = set(), set()
    for r in _read_csv(data_dir / "pull_log.csv"):
        k = (r.get("event_id"), r.get("pull_type") or "pregame")
        if r.get("status") == "ok":
            done.add(k)
        elif r.get("status") == "empty":
            empty.add(k)
    return done, empty


def plan(events: list[dict], done: set, now: datetime) -> list[tuple[dict, str]]:
    """Games due this run, as (event, pull_type)."""
    local = now.astimezone(CENTRAL)
    morning_open = local.time() >= NBA_MORNING_AT
    out = []
    for ev in events:
        try:
            start = parse_iso(ev["commence_time"])
        except (KeyError, ValueError):
            continue
        if start <= now:
            continue
        eid = ev.get("id")
        if start - now <= PREGAME_WINDOW:
            if (eid, "pregame") not in done:
                out.append((ev, "pregame"))
        elif morning_open and start.astimezone(CENTRAL).date() == local.date() and (eid, "morning") not in done:
            out.append((ev, "morning"))
    # Pre-game pulls first: they're the graded lines.
    return sorted(out, key=lambda x: (x[1] != "pregame", x[0]["commence_time"]))


def parse_event_props(body: dict, captured_at: str, minutes_before: int, pull_type: str = "pregame") -> list[dict]:
    rows = []
    for bk in (body or {}).get("bookmakers") or []:
        for m in bk.get("markets") or []:
            for o in m.get("outcomes") or []:
                rows.append({
                    "captured_at": captured_at,
                    "event_id": body.get("id"),
                    "commence_utc": body.get("commence_time"),
                    "minutes_before": minutes_before,
                    "home_team": body.get("home_team"),
                    "away_team": body.get("away_team"),
                    "book": bk.get("key"),
                    "market": m.get("key"),
                    "player": o.get("description"),
                    "side": o.get("name"),
                    "point": o.get("point"),
                    "price": o.get("price"),
                    "market_updated": m.get("last_update"),
                    "pull_type": pull_type,
                })
    return rows


def parse_event_links(body: dict, captured_at: str, pull_type: str = "pregame") -> list[dict]:
    """One row per FanDuel / DraftKings outcome that came back with a bet-slip link."""
    rows = []
    for bk in (body or {}).get("bookmakers") or []:
        if bk.get("key") not in LINK_BOOKS:
            continue
        for m in bk.get("markets") or []:
            for o in m.get("outcomes") or []:
                if not o.get("link"):
                    continue
                rows.append({"event_id": body.get("id"), "commence_utc": body.get("commence_time"),
                             "pull_type": pull_type, "captured_at": captured_at, "book": bk.get("key"),
                             "market": m.get("key"), "player": o.get("description"), "side": o.get("name"),
                             "point": o.get("point"), "price": o.get("price"), "outcome_link": o.get("link")})
    return rows


def save_links(data_dir: Path, event_id: str, rows: list[dict], now: datetime) -> None:
    """Replace this game's links with the latest pull's and drop games that have already tipped.
    The file is rewritten, never appended to. A pull that returns no links leaves the old ones alone."""
    if not rows:
        return
    path = data_dir / "prop_links.csv"
    keep = []
    for r in _read_csv(path):
        try:
            started = parse_iso(r["commence_utc"]) <= now
        except (KeyError, ValueError):
            started = True
        if r.get("event_id") != event_id and not started:
            keep.append(r)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LINK_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(keep + rows)
    tmp.replace(path)


def _days_left(now: datetime) -> float:
    first_next = (now.replace(day=1) + timedelta(days=32)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return max(1.0, (first_next - now).total_seconds() / 86400)


def budget(total_remaining: int | None, now: datetime, pull_type: str) -> list[str] | None:
    """Markets to request, or None to skip. Pre-game is always pulled; the morning pull is skipped only when
    today's requests are nearly used up."""
    if total_remaining is None or pull_type == "pregame" or total_remaining - GUARD_RESERVE >= COST:
        return list(CORE)
    return None


def run(data_dir: Path, keys: list[tuple[str, str]], now: datetime | None = None) -> dict:
    """One capture pass. Returns a summary for run.json."""
    now = now or utcnow()
    summary: dict[str, Any] = {"keys": len(keys), "credits": {}, "pulled": [], "errors": []}
    if not keys:
        summary["status"] = "no_key"
        return summary

    # 1) Events call: upcoming games + requests left today.
    events: list[dict] | None = None
    remaining: dict[str, int | None] = {}
    for label, key in keys:
        code, body, h = _get(f"{BASE}/events", {"apiKey": key})
        _, rem = _credits(h)
        remaining[label] = rem if code == 200 else (0 if code in (401, 429) else None)
        if code == 200 and events is None and isinstance(body, list):
            events = body
        elif code != 200:
            summary["errors"].append(f"{label}: events HTTP {code or h.get('error')}")
    summary["credits"] = remaining
    if events is None:
        summary["status"] = "failed"
        return summary

    save_events(data_dir, events, now)
    migrate_columns(data_dir / "pull_log.csv", PULL_FIELDS)
    done, empty_logged = done_pulls(data_dir)
    games = plan(events, done, now)
    summary["due"] = len(games)
    summary["pregame_pulled"] = False
    log_rows, cap_rows = [], []

    # 2) One request per due game.
    for ev, ptype in games:
        start = parse_iso(ev["commence_time"])
        mins = int((start - now).total_seconds() // 60)
        matchup = f"{ev.get('away_team')} @ {ev.get('home_team')}"
        total = None if any(v is None for v in remaining.values()) else sum(v for v in remaining.values())
        markets = budget(total, now, ptype)
        if markets is None:
            if (ev["id"], ptype) not in empty_logged:
                log_rows.append({"at": iso(utcnow()), "event_id": ev["id"], "matchup": matchup, "commence_utc": ev["commence_time"],
                                 "minutes_before": mins, "status": "skipped", "rows": 0, "pull_type": ptype,
                                 "note": "credits reserved for pre-game pulls"})
                empty_logged.add((ev["id"], ptype))
            summary["pulled"].append({"matchup": matchup, "type": ptype, "status": "skipped", "rows": 0})
            continue
        cost = COST
        tried: set[str] = set()
        status, note, rows, last, rem_after, used = "failed", "", [], None, None, ""
        while True:
            lab = choose_key(remaining, cost, tried)
            if lab is None:
                note = note or "no key with enough credits left"
                status = "no_credits" if status == "failed" and not note.startswith("HTTP") else status
                break
            tried.add(lab)
            key = dict(keys)[lab]
            captured = iso(utcnow())
            params = {"apiKey": key, "bookmakers": ",".join(BOOKS), "markets": ",".join(markets),
                      "oddsFormat": "american"}
            if LINKS_ENABLED:
                params["includeBookIds"] = "true"
            code, body, h = _get(f"{BASE}/events/{ev['id']}/odds", params)
            if LINKS_ENABLED and code not in (200, 401, 429):
                # The link option must never cost us a line: if the request fails with it, ask again without.
                params.pop("includeBookIds", None)
                code, body, h = _get(f"{BASE}/events/{ev['id']}/odds", params)
            last, rem_after = _credits(h)
            if rem_after is not None:
                remaining[lab] = rem_after
            used = lab
            if code == 200:
                rows = parse_event_props(body, captured, mins, ptype)
                if LINKS_ENABLED and rows:
                    try:   # links are optional: any problem here is ignored
                        save_links(data_dir, ev["id"], parse_event_links(body, captured, ptype), now)
                    except Exception as e:
                        summary["errors"].append(f"links: {type(e).__name__}")
                status = "ok" if rows else "empty"
                note = "" if rows else "no props posted yet"
                break
            note = f"HTTP {code or h.get('error')}"
            if code in (401, 429):           # key rejected or out of credits: try the next key
                remaining[lab] = 0
                continue
            break                            # other errors: retry on the next scheduled run
        mk = sorted({r["market"] for r in rows})
        # An empty answer (props not posted yet) is free and retried next run; log it once.
        if status != "empty" or (ev["id"], ptype) not in empty_logged:
            log_rows.append({"at": iso(utcnow()), "event_id": ev["id"], "matchup": matchup,
                             "commence_utc": ev["commence_time"], "minutes_before": mins, "status": status,
                             "markets": ",".join(mk), "rows": len(rows), "credits_last": last,
                             "credits_remaining": rem_after, "key": used, "note": note, "pull_type": ptype})
            if status == "empty":
                empty_logged.add((ev["id"], ptype))
        cap_rows.extend(rows)
        if ptype == "pregame" and status == "ok":
            summary["pregame_pulled"] = True
        summary["pulled"].append({"matchup": matchup, "type": ptype, "status": status, "rows": len(rows), "markets": len(mk)})
        log.info("props %-8s %-45s %s (%d rows, %s min before tip)", ptype, matchup, status, len(rows), mins)

    append_captures(data_dir, cap_rows)
    _append_csv(data_dir / "pull_log.csv", PULL_FIELDS, log_rows)
    summary["credits"] = remaining
    failed = [p for p in summary["pulled"] if p["status"] == "failed"]
    summary["status"] = "failed" if failed else "ok"
    return summary
