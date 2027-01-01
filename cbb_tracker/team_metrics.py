"""Build site/data/cbb_teams.json: team pace, efficiency and four factors, plus market vs model for games with lines.

    python -m cbb_tracker.team_metrics [data_dir] [site_data_dir]      (run after cbb_tracker.build, which writes cbb.json)

Inputs
  data/cbb/team_games.csv   team box scores summed from ESPN (cbb_tracker/teamstats.py): our own pace and four factors
  data/cbb/torvik/*.csv     Barttorvik ratings (cbb_tracker/torvik.py): opponent-adjusted offense, defense and tempo
  site/data/cbb.json        games and their spread/total captures (cbb_tracker/build.py)

Our numbers use only the Power 4 games we track, so they are raw (not opponent-adjusted) and a mid-major's sample is
small. The adjusted columns come from Barttorvik, which covers every Division I team.

Model: models.CURRENT, described in docs/CBB_TEAM_MODEL.md. Every version that has logged projections is scored in `scorecards`.
The model gap is model minus market. It is not graded here: Barttorvik snapshots only exist from the day we began saving them.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import model_score, models, projlog, torvik

MODEL_VERSION = models.CURRENT     # the version shown on the site. Versions live in models.py and are never edited once they have logged projections
PARAMS = {**models.MODELS[models.CURRENT]["params"], "minutes": 40}      # hca = home-court points swing between the two teams: an assumption, not fitted
SPANS = {"season": None, "l10": 10, "l5": 5}


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _read(path: Path) -> list[dict]:
    try:
        with path.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def poss_est(r: dict) -> float:
    return r["fga"] - r["oreb"] + r["tov"] + 0.475 * r["fta"]


def pair_games(rows: list[dict]) -> dict[str, list[dict]]:
    """team_games rows -> per team, a date-ordered list of game dicts with both sides' numbers."""
    by_game: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        rec = {k: (_f(v) if k not in ("game_id", "game_date", "start_utc", "team_id", "team", "opp", "home_away") else v) for k, v in r.items()}
        by_game[rec["game_id"]][rec["team_id"]] = rec
    out: dict[str, list[dict]] = defaultdict(list)
    for gid, sides in by_game.items():
        if len(sides) != 2:
            continue
        a, b = list(sides.values())
        for me, op in ((a, b), (b, a)):
            if not me["fga"] or not op["fga"]:
                continue
            poss = (poss_est(me) + poss_est(op)) / 2
            length = (me["min"] or 200) / 5            # 40 for regulation, 45 for one overtime
            out[me["team"]].append({"gid": gid, "date": me["game_date"], "start": me["start_utc"], "me": me, "op": op,
                                    "poss": poss, "len": length})
    for lst in out.values():
        lst.sort(key=lambda g: str(g["start"]))
    return out


def summarize(games: list[dict]) -> dict | None:
    """Ratios over summed counting stats (not an average of per-game ratios), so a high-possession game counts for more."""
    if not games:
        return None
    S = lambda side, k: sum(g[side][k] for g in games)      # noqa: E731
    poss, mins = sum(g["poss"] for g in games), sum(g["len"] for g in games)
    me_fga, op_fga = S("me", "fga"), S("op", "fga")
    me_poss_t = S("me", "fga") + 0.475 * S("me", "fta") + S("me", "tov")
    op_poss_t = S("op", "fga") + 0.475 * S("op", "fta") + S("op", "tov")
    pct = lambda x: round(100 * x, 1)                         # noqa: E731
    out = {
        "g": len(games),
        "pace": round(PARAMS["minutes"] * poss / mins, 1),
        "ortg": round(100 * S("me", "pts") / poss, 1),
        "drtg": round(100 * S("op", "pts") / poss, 1),
        "efg": pct((S("me", "fgm") + 0.5 * S("me", "fg3m")) / me_fga),
        "tov": pct(S("me", "tov") / me_poss_t),
        "orb": pct(S("me", "oreb") / (S("me", "oreb") + S("op", "dreb"))),
        "ftr": pct(S("me", "fta") / me_fga),
        "tpar": pct(S("me", "fg3a") / me_fga),
        "d_efg": pct((S("op", "fgm") + 0.5 * S("op", "fg3m")) / op_fga),
        "d_tov": pct(S("op", "tov") / op_poss_t),
        "drb": pct(S("me", "dreb") / (S("me", "dreb") + S("op", "oreb"))),
        "d_ftr": pct(S("op", "fta") / op_fga),
        "d_tpar": pct(S("op", "fg3a") / op_fga),
        "ppg": round(S("me", "pts") / len(games), 1),
        "opp_ppg": round(S("op", "pts") / len(games), 1),
    }
    out["net"] = round(out["ortg"] - out["drtg"], 1)
    return out


def project(h: dict, a: dict, avg_eff: float, hca: float = PARAMS["hca"]) -> dict | None:
    """Model score from two Barttorvik rows (adjoe, adjde, adjt). None when a needed number is missing. Version 1 maths (models._v1)."""
    return models._v1(h, a, avg_eff, hca)


def build_teams(data_dir: Path, cbb: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    paired = pair_games(_read(data_dir / "team_games.csv"))
    games_idx = json.loads((data_dir / "games.json").read_text()) if (data_dir / "games.json").exists() else {}
    all_games = {**games_idx, **{gid: {**games_idx.get(gid, {}), **g} for gid, g in (cbb.get("games") or {}).items()}}
    gl = cbb.get("game_lines") or {}

    asof, tv_rows = torvik.latest(data_dir)
    by_key = torvik.index(tv_rows)
    eff = [t["adjoe"] for t in tv_rows if t.get("adjoe") is not None]
    avg_eff = sum(eff) / len(eff) if eff else None
    tempo = [t["adjt"] for t in tv_rows if t.get("adjt") is not None]
    avg_adjt = sum(tempo) / len(tempo) if tempo else None

    # ---- teams: every team with a tracked box score or an upcoming game
    info: dict[str, dict] = {}
    for gid, g in all_games.items():
        for side in ("home", "away"):
            ab = g.get(side)
            if not ab:
                continue
            t = info.setdefault(ab, {"abbr": ab, "id": g.get(f"{side}_id"), "name": g.get(f"{side}_name"), "conf": None})
            t["conf"] = t["conf"] or g.get("hc" if side == "home" else "ac")
    unmatched = []
    teams = []
    for ab, t in sorted(info.items()):
        games = paired.get(ab, [])
        row = {**t, "season": summarize(games), "l10": summarize(games[-10:]) if len(games) > 10 else None,
               "l5": summarize(games[-5:]) if len(games) > 5 else None}
        tv = torvik.match(t["name"], by_key) if t.get("name") else None
        if tv:
            row["tv"] = {k: tv.get(k) for k in ("rank", "adjoe", "adjde", "adjt", "barthag", "wab")}
            row["tv_name"] = tv["team"]
        elif games or t.get("conf"):
            unmatched.append(t.get("name") or ab)
        teams.append(row)
    tv_of = {t["abbr"]: t.get("tv") for t in teams}
    # National rank of each adjusted rating, 1 = best (tempo: 1 = fastest)
    for k, rev in (("adjoe", True), ("adjde", False), ("adjt", True)):
        order = sorted((t[k] for t in tv_rows if t.get(k) is not None), reverse=rev)
        for t in teams:
            if (t.get("tv") or {}).get(k) is not None:
                t["tv"][f"{k}_rk"] = order.index(t["tv"][k]) + 1

    def projected(g: dict) -> dict | None:
        h, a = tv_of.get(g.get("home")), tv_of.get(g.get("away"))
        if not h or not a:
            return None
        return models.project(models.CURRENT, h, a, avg_eff, {"avg_adjt": avg_adjt, "neutral": bool(g.get("neu"))})

    # ---- matchups: every game with a captured line
    ats, ou = defaultdict(lambda: [0, 0, 0]), defaultdict(lambda: [0, 0, 0])
    matchups = []
    for gid, line in gl.items():
        g = all_games.get(gid)
        if not g or not g.get("home") or not g.get("away"):
            continue
        m = {"gid": gid, "date": g.get("date"), "start": g.get("start"), "home": g["home"], "away": g["away"],
             "final": bool(g.get("final")), "hs": g.get("hs"), "as": g.get("as"), "state": g.get("state"), "status": g.get("status"),
             "sp": line.get("sp"), "tot": line.get("tot"), "book": line.get("book"),
             "am_sp": (line.get("am") or {}).get("sp"), "am_tot": (line.get("am") or {}).get("tot"), "mb": line.get("mb")}
        if g.get("neu"):
            m["neu"] = True
        pr = projected(g)
        if pr:
            m["proj"] = pr
            if m["sp"] is not None:
                m["gap_sp"] = round(pr["margin"] + m["sp"], 1)      # >0: the model likes the home side more than the market does
            if m["tot"] is not None:
                m["gap_tot"] = round(pr["total"] - m["tot"], 1)     # >0: the model is higher than the market total
        if m["final"] and m["hs"] is not None and m["as"] is not None:
            if m["sp"] is not None:
                d = (m["hs"] - m["as"]) + m["sp"]
                i = 0 if d > 0 else 1 if d < 0 else 2           # home covered / away covered / push
                ats[g["home"]][i] += 1
                ats[g["away"]][1 - i if i < 2 else 2] += 1
                m["ats"] = ["home", "away", "push"][i]
            if m["tot"] is not None:
                t = m["hs"] + m["as"] - m["tot"]
                i = 0 if t > 0 else 1 if t < 0 else 2
                for ab in (g["home"], g["away"]):
                    ou[ab][i] += 1
                m["ou"] = ["over", "under", "push"][i]
        matchups.append(m)
    for t in teams:
        t["ats"], t["ou"] = ats.get(t["abbr"]), ou.get(t["abbr"])
    matchups.sort(key=lambda m: str(m["start"]))
    return {
        "generated_utc": now.isoformat(timespec="seconds"),
        "model_version": MODEL_VERSION,
        "versions": {v: {"since": m["since"], "params": m["params"]} for v, m in models.MODELS.items()},
        "scorecards": model_score.score(projlog.read_log(data_dir, gl), all_games),
        "params": PARAMS,
        "torvik": {"asof": asof, "teams": len(tv_rows), "avg_adjoe": round(avg_eff, 1) if avg_eff else None, "unmatched": unmatched[:40]},
        "team_games": sum(len(v) for v in paired.values()) // 2,
        "teams": [t for t in teams if t["season"] or t.get("tv")],
        "matchups": matchups,
        # model line for every game not yet played, with or without a market line (Slate, matchup page)
        "previews": {gid: p for gid, g in (cbb.get("games") or {}).items() if not g.get("final") and (p := projected(g))},
    }


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    data_dir = Path(argv[0] if argv else "data/cbb")
    out_dir = Path(argv[1] if len(argv) > 1 else "site/data")
    try:
        cbb = json.loads((out_dir / "cbb.json").read_text())
    except Exception:
        cbb = {}
    d = build_teams(data_dir, cbb)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "cbb_teams.json").write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    print(f"cbb_teams.json: {len(d['teams'])} teams, {d['team_games']} team games, {len(d['matchups'])} matchups, "
          f"Torvik {d['torvik']['asof'] or 'none'} ({len(d['torvik']['unmatched'])} unmatched)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
