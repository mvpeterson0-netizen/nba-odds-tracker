"""Freeze model projections before tip so each model version can be scored on games it called in advance.

data/cbb/projections_v2.csv   append-only; one row per (game, model version, stage). Never edited or rewritten.
data/cbb/projections.csv      the same log up to v2.0's ship date (no neutral-site or league-tempo column). Closed, still scored.

Stages (which market line the projection is set against):
  morning   the 8 AM Central line
  pregame   the capture about 1 hour before tip
A row is written only while now < the game's start, only once per (game, version, stage), and only when both teams match a
Barttorvik rating. The ratings in force (adjoe, adjde, adjt for both teams, and the league average) are stored on the row, so a
projection can be re-derived and a later version can be run on exactly the same inputs.

Every version registered in models.MODELS is logged, so an old version keeps being scored while a new one is tried.
"""

from __future__ import annotations

import csv
import logging
from datetime import datetime
from pathlib import Path

from nba_tracker.props import parse_iso

from . import models, torvik

log = logging.getLogger(__name__)

FIELDS = ["logged_at", "game_id", "model_version", "stage", "torvik_asof", "start_utc", "home", "away", "book", "line_captured_at",
          "minutes_before", "mkt_spread", "mkt_total", "h_adjoe", "h_adjde", "h_adjt", "a_adjoe", "a_adjde", "a_adjt", "avg_eff",
          "proj_poss", "proj_home", "proj_away", "proj_margin", "proj_total", "gap_sp", "gap_tot", "neutral", "avg_adjt"]
LEGACY, LOG = "projections.csv", "projections_v2.csv"


def read_log(data_dir: Path, game_lines: dict) -> list[dict]:
    """Both logs. Rows in the closed one from games the odds feed listed the other way round carry the wrong spread sign
    (the away team's spread stored as the home team's), so that sign is turned back here; the file itself is not touched."""
    old = _read(data_dir / LEGACY)
    for r in old:
        if (game_lines.get(r["game_id"]) or {}).get("swap") and r.get("mkt_spread") not in (None, ""):
            sp = -float(r["mkt_spread"])
            r["mkt_spread"], r["gap_sp"] = str(sp), str(round(float(r["proj_margin"]) + sp, 1))
    return old + _read(data_dir / LOG)


def _read(path: Path) -> list[dict]:
    try:
        with path.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def stages(line: dict) -> list[tuple[str, dict]]:
    """[(stage, {sp, tot, cap, mb})] for the captures this game has. The morning one is `am` once a later capture exists."""
    out = []
    if line.get("pt") == "morning":
        out.append(("morning", line))
    elif line.get("am"):
        out.append(("morning", line["am"]))
    if line.get("pt") == "pregame":
        out.append(("pregame", line))
    return out


def record(data_dir: Path, games: dict, game_lines: dict, now: datetime) -> dict:
    asof, tv_rows = torvik.latest(data_dir)
    if not tv_rows:
        return {"status": "no_ratings", "logged": 0}
    by_key = torvik.index(tv_rows)
    eff = [t["adjoe"] for t in tv_rows if t.get("adjoe") is not None]
    avg_eff = sum(eff) / len(eff)
    tempo = [t["adjt"] for t in tv_rows if t.get("adjt") is not None]
    avg_adjt = sum(tempo) / len(tempo) if tempo else None
    path = data_dir / LOG
    have = {(r["game_id"], r["model_version"], r["stage"]) for r in _read(data_dir / LEGACY) + _read(path)}
    finders = {"prefix": torvik.match_prefix, "alias": torvik.match}
    rows, unmatched = [], set()
    for gid, line in game_lines.items():
        g = games.get(gid) or {}
        if not g.get("start") or g.get("final") or now >= parse_iso(g["start"]):
            continue                                   # started or finished: a projection now could not be called "in advance"
        names = (g.get("home_name") or "", g.get("away_name") or "")
        found = {k: tuple(f(n, by_key) for n in names) for k, f in finders.items()}      # each version keeps its own matcher
        unmatched.update(n for n, t in zip(names, found["alias"]) if n and not t)
        ctx = {"avg_adjt": avg_adjt, "neutral": bool(g.get("neu"))}
        for stage, snap in stages(line):
            sp, tot = snap.get("sp"), snap.get("tot")
            if sp is None and tot is None:
                continue
            for ver in models.versions():
                if (gid, ver, stage) in have:
                    continue
                h, a = found[models.MODELS[ver].get("match", "alias")]
                if not h or not a:
                    continue
                pr = models.project(ver, h, a, avg_eff, ctx)
                if not pr:
                    continue
                rows.append({"logged_at": now.isoformat(timespec="seconds"), "game_id": gid, "model_version": ver, "stage": stage,
                             "torvik_asof": asof, "start_utc": g["start"], "home": g.get("home"), "away": g.get("away"),
                             "book": line.get("book"), "line_captured_at": snap.get("cap"), "minutes_before": snap.get("mb"),
                             "mkt_spread": sp, "mkt_total": tot,
                             "h_adjoe": h["adjoe"], "h_adjde": h["adjde"], "h_adjt": h.get("adjt"),
                             "a_adjoe": a["adjoe"], "a_adjde": a["adjde"], "a_adjt": a.get("adjt"), "avg_eff": round(avg_eff, 6),
                             "proj_poss": pr["poss"], "proj_home": pr["home"], "proj_away": pr["away"],
                             "proj_margin": pr["margin"], "proj_total": pr["total"],
                             "gap_sp": round(pr["margin"] + sp, 1) if sp is not None else None,
                             "gap_tot": round(pr["total"] - tot, 1) if tot is not None else None,
                             "neutral": "" if g.get("neu") is None else int(bool(g["neu"])),
                             "avg_adjt": round(avg_adjt, 6) if avg_adjt else None})
                have.add((gid, ver, stage))
    if rows:
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if new:
                w.writeheader()
            w.writerows(rows)
    log.info("cbb projections   %d logged", len(rows))
    return {"status": "ok", "logged": len(rows), "torvik_asof": asof, "unmatched": sorted(unmatched)[:10]}


def run(data_dir: Path, now: datetime) -> dict:
    from .build import build                          # late import: build reads every data file, so only pay for it when needed
    d = build(data_dir, now, refreshed=False)   # model rules use the 8 AM and pregame lines only
    return record(data_dir, d["games"], d["game_lines"], now)
