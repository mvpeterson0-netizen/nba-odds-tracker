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


def fetch_text(url: str) -> str:
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; nba-odds-tracker/0.1)", "Accept": "text/csv,*/*"}, timeout=30)
    r.raise_for_status()
    return r.text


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


# ESPN school name (through team_key) -> Barttorvik's name, where the two don't line up. ESPN names are
# as its feed spelled them through 2026-12-24. The first group used to pick up a different school's ratings; the second group had no ratings at all.
ESPN_NAMES = {
    "florida international panthers": "FIU", "california baptist lancers": "Cal Baptist",
    "south carolina upstate spartans": "USC Upstate", "lsu new orleans privateers": "New Orleans",
    "texas a m corpus christi islanders": "Texas A&M Corpus Chris",
    "sam houston bearkats": "Sam Houston St.", "grambling tigers": "Grambling St.", "ualbany great danes": "Albany",
    "iu indianapolis jaguars": "IU Indy", "pennsylvania quakers": "Penn", "ut martin skyhawks": "Tennessee Martin",
    "ul monroe warhawks": "Louisiana Monroe", "se louisiana lions": "Southeastern Louisiana",
    "long island university sharks": "LIU", "loyola maryland greyhounds": "Loyola MD",
    "app state mountaineers": "Appalachian St.", "omaha mavericks": "Nebraska Omaha", "nicholls colonels": "Nicholls St.",
    # not in our games yet, so these ESPN names are from general knowledge, not from the feed
    "kansas city roos": "UMKC", "mcneese cowboys": "McNeese St.", "uic flames": "Illinois Chicago",
}
# A leftover word like these means the prefix found a different school ("Florida" in "Florida International Panthers").
QUALIFIERS = {"state", "international", "baptist", "upstate", "corpus", "commerce", "new", "a", "tech", "southern", "northern",
              "eastern", "western", "central", "christian", "atlantic", "gulf", "coast", "valley", "city", "wesleyan", "at", "poly"}


def match(espn_name: str, by_key: dict[str, dict]) -> dict | None:
    """Torvik row for an ESPN name: the alias list first, then the prefix rule unless it lands on a different school.
    No match beats a wrong one: an unmatched team shows no model numbers and is listed on the Teams tab."""
    k = team_key(espn_name)
    if k in ESPN_NAMES:
        return by_key.get(_tkey(ESPN_NAMES[k]))
    hit = match_prefix(espn_name, by_key)
    if hit:
        rest = k[len(_tkey(hit["team"])):].split()
        if len(rest) > 1 and rest[0] in QUALIFIERS:
            return None
    return hit


def match_prefix(espn_name: str, by_key: dict[str, dict]) -> dict | None:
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
