"""Barttorvik (T-Rank) team ratings: one dated snapshot per day, so a rating never shifts after the fact.

Source: https://barttorvik.com/<season>_team_results.csv (a public CSV with a header row; one row per Division I team:
adjusted offense and defense per 100 possessions, adjusted tempo, barthag, and more). Barttorvik publishes no terms of
use that I could find, and the site owner invites people to get in touch about bulk use, so check with him before this
goes beyond personal use. The file is fetched once a day, at the first run on or after 9 AM Eastern.

data/cbb/torvik/<YYYY-MM-DD>.csv   the raw file, saved as received (append-only; one per day)

Columns are read by header name, so a reordered file still parses. Anything missing comes back as None.
"""

from __future__ import annotations

import csv
import io
import logging
import time
from datetime import date, datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

import requests

from .teams import team_key

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
URL = "https://barttorvik.com/{year}_team_results.csv"
FETCH_AFTER_HOUR = 9
WANT = {"team": "team", "conf": "conf", "rank": "rank", "adjoe": "adjoe", "adjde": "adjde", "barthag": "barthag",
        "adjt": "adjt", "wab": "wab", "sos": "sos", "record": "record"}
# Barttorvik short names that don't line up with ESPN's school names (both sides go through teams.team_key first).
ALIASES = {"miami fl": "miami", "miami oh": "miami oh", "connecticut": "uconn", "mississippi": "ole miss",
           "pittsburgh": "pittsburgh", "n c state": "nc state", "nc state": "nc state", "usc": "usc",
           "southern california": "usc", "louisiana st": "lsu", "louisiana state": "lsu", "saint johns": "st johns",
           "st johns": "st johns", "brigham young": "byu", "texas christian": "tcu", "southern methodist": "smu",
           "central florida": "ucf", "california": "california"}


def season_year(day: date) -> int:
    """The season is named for the spring it ends in: December 2026 -> 2027."""
    return day.year + 1 if day.month >= 7 else day.year


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/csv,text/plain,application/octet-stream,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://barttorvik.com/trank.php",
}


def fetch_text(url: str, attempts: int = 3) -> str:
    """GET with browser-like headers; retries 429/5xx. A 403 is not retried: it means the host is blocking this network.

    When that happens, drop the day's file in by hand or with scripts/fetch_torvik.py from another machine; run() uses it.
    """
    last: Exception | None = None
    for i in range(attempts):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            if r.status_code in (429, 500, 502, 503, 504) and i < attempts - 1:
                time.sleep(2 * (i + 1))
                continue
            r.raise_for_status()
            return r.text
        except requests.ConnectionError as e:
            last = e
            if i < attempts - 1:
                time.sleep(2 * (i + 1))
    raise last or RuntimeError("fetch failed")


def parse(text: str) -> list[dict]:
    """Header-named parse of the team results file. Keeps the first column of any repeated name (the file has two 'rank's)."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return []
    header = [h.strip().lower() for h in rows[0]]
    idx: dict[str, int] = {}
    for i, h in enumerate(header):
        idx.setdefault(h, i)
    if "team" not in idx or "adjoe" not in idx or "adjde" not in idx:
        return []

    def num(row: list[str], key: str):
        i = idx.get(key)
        try:
            return float(row[i]) if i is not None and i < len(row) and row[i] != "" else None
        except ValueError:
            return None

    out = []
    for row in rows[1:]:
        if len(row) <= idx["team"] or not row[idx["team"]].strip():
            continue
        rec = {"team": row[idx["team"]].strip(), "conf": row[idx["conf"]].strip() if "conf" in idx and idx["conf"] < len(row) else None}
        for k in ("rank", "adjoe", "adjde", "barthag", "adjt", "wab", "sos"):
            rec[k] = num(row, k)
        out.append(rec)
    return out


def run(data_dir: Path, now: datetime, fetch: Callable[[str], str] | None = None) -> dict:
    local = now.astimezone(ET)
    folder = data_dir / "torvik"
    path = folder / f"{local.date().isoformat()}.csv"
    if path.exists():
        return {"status": "have_today", "file": path.name}
    if local.hour < FETCH_AFTER_HOUR:
        return {"status": "not_due"}
    url = URL.format(year=season_year(local.date()))
    text = (fetch or fetch_text)(url)
    teams = parse(text)
    if len(teams) < 100:            # an error page or a changed file: don't save something the build would trust
        return {"status": "bad_file", "rows": len(teams)}
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    log.info("cbb torvik        %d teams saved to %s", len(teams), path.name)
    return {"status": "ok", "file": path.name, "rows": len(teams)}


def latest(data_dir: Path) -> tuple[str | None, list[dict]]:
    files = sorted((data_dir / "torvik").glob("*.csv"))
    for f in reversed(files):
        teams = parse(f.read_text(encoding="utf-8"))
        if teams:
            return f.stem, teams
    return None, []


def _tkey(name: str) -> str:
    k = team_key(name)
    return ALIASES.get(k, k)


def match(espn_name: str, by_key: dict[str, dict]) -> dict | None:
    """Torvik row whose name is the longest whole-word prefix of the ESPN name ("Michigan State Spartans" -> "Michigan St.")."""
    k = team_key(espn_name)
    best = None
    for tk in by_key:
        if k == tk or k.startswith(tk + " "):
            if best is None or len(tk) > len(best):
                best = tk
    return by_key[best] if best else None


def index(teams: list[dict]) -> dict[str, dict]:
    return {_tkey(t["team"]): t for t in teams}
