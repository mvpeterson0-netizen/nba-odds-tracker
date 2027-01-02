"""Build site/data/cbb_scout.json: a profile for every Power 4 and ranked team, and the Rundown (last night + look ahead).

    python -m cbb_tracker.scouting [data_dir] [site_data_dir]      (run after cbb_tracker.team_metrics)

Everything here is computed from files the scheduled runs already save, and every sentence is filled in from a template.
It makes no network calls: no odds requests, no AI.

Inputs
  site/data/cbb.json, cbb_teams.json   games, lines, four factors and ratings (build.py, team_metrics.py)
  data/cbb/player_games.csv, shots.csv, player_stats.csv, team_games.csv   box scores
  data/cbb/torvik/*.csv                rating movement over the past week
  data/cbb/roster_moves.json           offseason transfers, entered once by hand

Text style (Michael, 2027-01-02): few words, every number labeled with its metric (PPG, eFG%), no "points a game", whole-number PPG.
[[efg]] in a sentence marks a metric name: the site shows its short label and explains it when tapped.
A player's night is measured against that player's own average going into the game.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import team_metrics, torvik

ET = ZoneInfo("America/New_York")
MINE = ["ISU", "IOWA"]                       # always covered first
P4 = ("ACC", "Big 12", "Big Ten", "SEC")
DAYS_KEPT = 7                                # past days the Rundown can page back through
MIN_G = 5                                    # fewer games than this: no ranks
REG_MIN, REG_G = 20, 4                       # a "regular": 20+ minutes a game over 4+ games
STRONG, WEAK = 40, 250                       # national rank, of about 365: this good is a strength, this low is a weak spot

# key: higher is better? (None = just style). Labels and definitions for these live in site/metrics.js.
FACTORS = {"efg": True, "tov": False, "orb": True, "ftr": True, "d_efg": False, "d_tov": True, "drb": True, "d_ftr": False,
           "tpar": None, "ppg": True, "opp_ppg": False}
D1_KEYS = ["net", "adjoe", "adjde", "adjt", "barthag", *FACTORS]      # the columns behind the pop-up plots
TRAITS = ("efg", "tov", "orb", "ftr", "d_efg", "d_tov", "drb", "d_ftr")
# What a winning edge is called, by the metric behind it
EDGE = {"efg": "shooting", "d_efg": "shot defense", "tov": "ball security", "d_tov": "turnover pressure", "orb": "offensive rebounding", "drb": "defensive rebounding",
        "ftr": "foul drawing", "d_ftr": "clean defense"}
CLASH = [("efg", "d_efg"), ("orb", "drb"), ("tov", "d_tov"), ("ftr", "d_ftr")]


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


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _n(v) -> str:
    return f"{v:g}" if v is not None else ""


def ftm(t: dict) -> float:
    return t["pts"] - 2 * t["fgm"] - t["fg3m"]


def whole(v: float) -> str:
    return str(int(v + 0.5))


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class Scout:
    def __init__(self, data_dir: Path, cbb: dict, teams: dict, now: datetime):
        self.now, self.today = now, now.astimezone(ET).date().isoformat()
        idx = _json(data_dir / "games.json", {})
        self.games = {gid: {**idx.get(gid, {}), **(cbb.get("games") or {}).get(gid, {})} for gid in {**idx, **(cbb.get("games") or {})}}
        self.teams = {t["abbr"]: t for t in teams.get("teams") or []}
        self.nat = (teams.get("torvik") or {}).get("teams") or 365
        self.lines = {m["gid"]: m for m in teams.get("matchups") or []}
        self.moves = _json(data_dir / "roster_moves.json", {})
        self.frm = {a: p for a, p in (self.moves.get("players") or {}).items()}
        self._load_box(data_dir)
        self._load_ranks(data_dir)
        self.yr = _json(data_dir / "years.json", {})
        self._avg: dict = {}

    # ---------- loading ----------
    def _load_box(self, d: Path) -> None:
        shots = {(r["game_id"], r["athlete_id"]): r for r in _read(d / "shots.csv")}
        stats = {(r["game_id"], r["athlete_id"]): r for r in _read(d / "player_stats.csv")}
        self.box: dict[str, dict[str, dict]] = defaultdict(dict)          # game -> athlete -> row
        for r in _read(d / "player_games.csv"):
            if r["game_id"] not in self.games or not r["athlete_id"]:
                continue
            k = (r["game_id"], r["athlete_id"])
            x = {"id": r["athlete_id"], "name": r["player"], "pos": r["position"], "team": r["team"], "st": r["starter"] == "True",
                 "played": r["played"] == "True" and bool(_f(r["min"])), "min": _f(r["min"]), "pts": _f(r["pts"]),
                 "fga": _f((shots.get(k) or {}).get("fga")), "fta": _f((shots.get(k) or {}).get("fta"))}
            for s in ("fgm", "fg3m", "fg3a", "reb", "ast", "stl", "blk", "tov"):
                x[s] = _f((stats.get(k) or {}).get(s))
            self.box[r["game_id"]][r["athlete_id"]] = x
        self.tg = {(r["game_id"], r["team"]): {k: _f(v) for k, v in r.items() if k not in ("game_id", "team")} for r in _read(d / "team_games.csv")}
        self.sched: dict[str, list[str]] = defaultdict(list)              # team -> finished games in order
        for gid, g in sorted(self.games.items(), key=lambda kv: str(kv[1].get("start"))):
            if g.get("final") and g.get("hs") is not None and g.get("as") is not None:
                for s in ("home", "away"):
                    self.sched[g.get(s)].append(gid)

    def _load_ranks(self, d: Path) -> None:
        self.loc, self.conf, self.ap, self.rec, self.seen = {}, {}, {}, {}, {}
        for gid, g in sorted(self.games.items(), key=lambda kv: str(kv[1].get("start"))):
            for s, c, r, l, w in (("home", "hc", "hr", "hloc", "hrec"), ("away", "ac", "ar", "aloc", "arec")):
                ab = g.get(s)
                if not ab:
                    continue
                self.conf[ab] = g.get(c) or self.conf.get(ab)
                self.loc[ab] = g.get(l) or self.loc.get(ab)
                self.ap[ab], self.seen[ab] = g.get(r), str(g.get("date"))                                    # the poll rank ESPN showed for the team's latest (or next) game
                if g.get(w) or g.get("final"):
                    self.rec[ab] = g.get(w)                               # ESPN's record, dropped once a later game has finished without one
        for ab, t in self.teams.items():
            if not self.loc.get(ab) and t.get("tv_name"):
                n = t["tv_name"]
                self.loc[ab] = n[:-3] + "State" if n.endswith("St.") else n
        poll = _json(d / "poll.json", {})
        self.poll = poll.get("ranks") or [] if str(poll.get("date", "")) >= (date.fromisoformat(self.today) - timedelta(days=10)).isoformat() else []
        if self.poll:                                                     # the full poll, when saved, beats the ranks seen on game listings
            self.ap = {ab: None for ab in self.ap}
            for x in self.poll:
                self.ap[x["abbr"]], self.seen[x["abbr"]] = x["rank"], self.today
                self.loc[x["abbr"]] = x.get("name") or self.loc.get(x["abbr"])
                self.rec[x["abbr"]] = self.rec.get(x["abbr"]) or x.get("rec")
        self._national(d)
        self.week: dict[str, int] = {}                                    # rating places gained over about a week
        files = sorted((d / "torvik").glob("*.csv"))
        if len(files) > 1:
            last = date.fromisoformat(files[-1].stem)
            old = [f for f in files[:-1] if date.fromisoformat(f.stem) <= last - timedelta(days=7)] or files[:1]
            key = torvik.index(torvik.parse(old[-1].read_text(encoding="utf-8")))
            for ab, t in self.teams.items():
                o = torvik.match(t["name"], key) if t.get("name") and t.get("tv") else None
                if o and o.get("rank") and t["tv"].get("rank"):
                    self.week[ab] = int(o["rank"] - t["tv"]["rank"])
        self.covered = [ab for ab, t in self.teams.items() if t.get("conf") in P4 or self.ap.get(ab)]

    def short(self, ab: str) -> str:
        """ISU for teams with a page; the school name for the rest, whose abbreviations are hard to place."""
        return ab if ab in self.covered else self.name(ab)

    def fresh(self, ab: str) -> bool:
        """Is the poll rank current? Teams outside the Power 4 can go weeks between tracked games, and the poll changes weekly."""
        return self.seen.get(ab, "") >= (date.fromisoformat(self.today) - timedelta(days=7)).isoformat()

    def _national(self, d: Path) -> None:
        """Every Division I team's season from box scores (Power 4 games plus d1.py's) next to Barttorvik's ratings, and each metric's national rank.

        Barttorvik's list decides who is Division I. Box score metrics are raw: unlike AdjO and AdjD they don't adjust for opponent."""
        by_id = team_metrics.pair_games([{**r, "team": r["team_id"]} for r in _read(d / "team_games.csv") + _read(d / "d1_games.csv")])      # abbreviations repeat, ids don't
        names = {str(t["id"]): {"abbr": ab, "name": t.get("name"), "loc": self.loc.get(ab)} for ab, t in self.teams.items() if t.get("id")}
        names = {**_json(d / "d1_teams.json", {}), **names}
        rows = torvik.latest(d)[1]
        key, used = torvik.index(rows), set()
        self.us: dict[str, dict] = {}                                     # team id -> row
        for tid, n in sorted(names.items(), key=lambda x: -len(by_id.get(x[0], []))):      # "Howard Payne" also finds Howard: the real one has far more games
            tv = torvik.match(n["name"], key) if n.get("name") else None
            if not tv or tv["team"] in used or tv.get("adjoe") is None or tv.get("adjde") is None:
                continue
            used.add(tv["team"])
            s = team_metrics.summarize(by_id.get(tid, [])) or {}
            self.us[tid] = {"id": tid, "abbr": n.get("abbr"), "name": n.get("loc") or n["name"], "conf": tv.get("conf"), "net": tv["adjoe"] - tv["adjde"],
                            **{k: tv.get(k) for k in ("adjoe", "adjde", "adjt", "barthag")}, **({k: s.get(k) for k in FACTORS} if s.get("g", 0) >= MIN_G else {})}
        self.rk: dict[str, dict[str, int]] = defaultdict(dict)
        self.of: dict[str, int] = {}
        ab_of = {str(t.get("id")): ab for ab, t in self.teams.items()}
        for k, hi in {**FACTORS, "net": True}.items():
            vals = [x[k] for x in self.us.values() if x.get(k) is not None]
            self.of[k] = len(vals)
            for tid, x in self.us.items():
                if x.get(k) is not None and tid in ab_of:
                    self.rk[ab_of[tid]][k] = 1 + sum((v < x[k]) if hi is False else (v > x[k]) for v in vals)

    def by_time(self) -> list[tuple[str, dict]]:
        return sorted(self.games.items(), key=lambda kv: (str(kv[1].get("start")), str(kv[1].get("home"))))

    def name(self, ab: str) -> str:
        return self.loc.get(ab) or ab

    # ---------- players ----------
    def roster(self, ab: str, before: str | None = None) -> dict[str, dict]:
        """Season averages per player over the team's finished games (only those tipping before `before`, if given)."""
        if (ab, before) not in self._avg:
            self._avg[ab, before] = self._roster(ab, before)
        return self._avg[ab, before]

    def _roster(self, ab: str, before: str | None) -> dict[str, dict]:
        gids = [g for g in self.sched.get(ab, []) if g in self.box and (before is None or str(self.games[g].get("start")) < before)]
        acc: dict[str, list[dict]] = defaultdict(list)
        for i, gid in enumerate(gids):
            for aid, x in self.box[gid].items():
                if x["team"] == ab:
                    acc[aid].append({**x, "i": i})
        out = {}
        for aid, xs in acc.items():
            pl = [x for x in xs if x["played"]]
            if not pl:
                continue
            avg = lambda k: (round(sum(v) / len(v), 1) if (v := [x[k] for x in pl if x[k] is not None]) and len(v) >= 0.6 * len(pl) else None)  # noqa: E731
            sh = [x for x in pl if x["fga"] is not None]
            tsa = sum(x["fga"] + 0.44 * (x["fta"] or 0) for x in sh)
            p3 = [x for x in pl if x["fg3a"] is not None]
            a3 = sum(x["fg3a"] for x in p3)
            p = {"id": aid, "name": pl[-1]["name"], "pos": pl[-1]["pos"], "g": len(pl), "gs": sum(x["st"] for x in pl),
                 "min": avg("min"), "pts": avg("pts"), "reb": avg("reb"), "ast": avg("ast"), "stl": avg("stl"), "blk": avg("blk"),
                 "fga": avg("fga"), "ts": round(50 * sum(x["pts"] for x in sh) / tsa, 1) if tsa else None,
                 "tp": round(100 * sum(x["fg3m"] for x in p3) / a3, 1) if a3 >= 10 and len(p3) >= 0.6 * len(pl) else None,
                 "last": pl[-1]["i"], "missed": len(gids) - 1 - pl[-1]["i"]}
            f = self.frm.get(aid)
            if f and f["team"] == ab:
                p["from"] = f["from"]
            if self.yr.get(aid):
                p["yr"] = self.yr[aid]
            out[aid] = p
        return out

    def absences(self, ab: str, before: str | None = None) -> list[dict]:
        """Regulars who sat out the team's latest game(s), with the team's record and the biggest beneficiary since."""
        ros, out = self.roster(ab, before), []
        gids = [g for g in self.sched.get(ab, []) if g in self.box and (before is None or str(self.games[g].get("start")) < before)]
        for p in ros.values():
            if not p["missed"] or p["min"] < REG_MIN or p["g"] < REG_G:
                continue
            a = {k: p[k] for k in ("id", "name", "pos", "yr", "pts", "min", "missed") if p.get(k) is not None}
            wo = gids[-p["missed"]:]
            w = sum(self.won(g, ab) for g in wo)
            a["rec"] = [w, len(wo) - w]
            if p["missed"] >= 3:
                best = None
                for q in ros.values():
                    now_ = [self.box[g][q["id"]]["pts"] for g in wo if q["id"] in self.box[g] and self.box[g][q["id"]]["played"]]
                    was = [self.box[g][q["id"]]["pts"] for g in gids[:-p["missed"]] if p["id"] in self.box[g] and self.box[g][p["id"]]["played"]
                           and q["id"] in self.box[g] and self.box[g][q["id"]]["played"]]
                    if len(now_) >= 3 and len(was) >= 3 and (d := sum(now_) / len(now_) - sum(was) / len(was)) >= 2 and (not best or d > best[0]):
                        best = (d, {"id": q["id"], "name": q["name"], "was": round(sum(was) / len(was), 1), "now": round(sum(now_) / len(now_), 1)})
                if best:
                    a["up"] = best[1]
            out.append(a)
        return sorted(out, key=lambda a: -a["pts"])

    def won(self, gid: str, ab: str) -> bool:
        g = self.games[gid]
        return (g["hs"] > g["as"]) == (g["home"] == ab)

    # ---------- team profiles ----------
    def stat(self, ab: str, k: str) -> dict | None:
        """One team metric with its rank: national for every metric."""
        t = self.teams.get(ab) or {}
        tv, s = t.get("tv") or {}, self.us.get(str(t.get("id"))) or {}
        if k in ("adjoe", "adjde", "adjt"):
            return {"m": k, "v": tv[k], "r": int(tv[k + "_rk"]), "of": self.nat} if tv.get(k) is not None and tv.get(k + "_rk") else None
        return {"m": k, "v": s[k], "r": self.rk[ab][k], "of": self.of[k]} if k in self.rk.get(ab, {}) else None

    def traits(self, ab: str) -> tuple[list[dict], list[dict]]:
        """What a team does well and badly, most extreme first."""
        good, bad, p4 = [], [], (self.teams.get(ab) or {}).get("conf") in P4
        for k in ("adjoe", "adjde"):
            x = self.stat(ab, k)
            if x and x["r"] <= 25:
                good.append((x["r"] / 40, x))
            elif x and x["r"] >= 100 and p4:
                bad.append((0.1, x))
        for k in TRAITS:
            x = self.stat(ab, k)
            if x and x["r"] <= STRONG:
                good.append((x["r"] / STRONG, x))
            elif x and x["r"] >= WEAK:
                bad.append(((x["of"] - x["r"] + 1) / (x["of"] - WEAK + 1), x))
        key = lambda y: y[0]                                              # noqa: E731
        return [x for _, x in sorted(good, key=key)], [x for _, x in sorted(bad, key=key)]

    def identity(self, ab: str) -> list[dict]:
        """Who a team is in up to four metrics: its two best, its tempo if unusual, and its worst. g: 1 good, -1 bad, 0 style."""
        good, bad = self.traits(ab)
        t = self.stat(ab, "adjt")
        out = [{**x, "g": 1} for x in good[:2]]
        if t and (t["r"] <= 40 or t["r"] > t["of"] - 40):
            out.append({**t, "g": 0})
        out += [{**x, "g": -1} for x in bad[:1]]
        return out or [{**x, "g": 0} for k in ("adjoe", "adjde") if (x := self.stat(ab, k))]

    def profile(self, ab: str) -> dict:
        t, gids = self.teams[ab], self.sched.get(ab, [])
        ros = self.roster(ab)
        boxed = [g for g in gids if g in self.box]
        # Starters: whoever started the last game; a regular who is out is listed separately.
        last = [x["id"] for x in (self.box[boxed[-1]].values() if boxed else []) if x["team"] == ab and x["st"]]
        order = lambda ids: sorted((ros[i] for i in ids if i in ros), key=lambda p: -p["min"])      # noqa: E731
        out = self.absences(ab)
        gone = {a["id"] for a in out}
        bench = [p for p in order(set(ros) - set(last) - gone) if p["min"] >= 8 and p["missed"] < 5][:5]
        w = sum(self.won(g, ab) for g in gids)
        p4 = t.get("conf") in P4                                          # other teams: Dime only tracks their games against the Power 4
        cw = [g for g in gids if self.games[g].get("hc") and self.games[g].get("hc") == self.games[g].get("ac") and t.get("conf") in P4]
        good, bad = self.traits(ab)
        nxt = next((gid for gid, g in sorted(self.games.items(), key=lambda kv: str(kv[1].get("start")))
                    if not g.get("final") and ab in (g.get("home"), g.get("away")) and str(g.get("date")) >= self.today), None)
        p = {"abbr": ab, "name": self.name(ab), "conf": t.get("conf"), "ap": self.ap.get(ab) if self.fresh(ab) else None, "was": None if self.fresh(ab) else self.ap.get(ab), "rec": self.rec.get(ab) or (f"{w}-{len(gids) - w}" if p4 else None), "part": None if p4 else len(gids),
             "crec": f"{sum(self.won(g, ab) for g in cw)}-{sum(not self.won(g, ab) for g in cw)}" if cw else None,
             "tv": {k: (t.get("tv") or {}).get(k) for k in ("rank", "barthag")}, "core": [x for k in ("adjoe", "adjde", "adjt") if (x := self.stat(ab, k))], "week": self.week.get(ab),
             "id": self.identity(ab), "good": good[:5], "bad": bad[:4],
             "style": [x for k in ("ppg", "opp_ppg", *TRAITS, "tpar", "adjt") if (x := self.stat(ab, k))],
             "starters": order(last), "bench": bench, "out": out, "recent": gids[-5:][::-1], "next": nxt, "edge": self.wins_out(ab), "ats": t.get("ats"), "ou": t.get("ou")}
        left = []
        for x in (self.moves.get("left") or {}).get(ab, []):
            left.append({**x, **({"now": self.roster_by_id(x["id"])} if x.get("id") else {})})
        if left:
            p["left"] = left
        return p

    def wins_out(self, ab: str) -> dict:
        """This season's record when the team won each area of the box score, and when it lost it: [wins, losses] each (ties left out)."""
        out = {k: {"won": [0, 0], "lost": [0, 0]} for k in ("efg", "d_tov", "orb", "ftr")}
        for gid in self.sched.get(ab, []):
            e = self.edges(gid)
            for k, v in (e[4].items() if e else ()):
                won = e[0] == ab
                if abs(v) > 1e-9:
                    out[k]["won" if (v > 0) == won else "lost"][0 if won else 1] += 1
        return out

    def roster_by_id(self, aid: str) -> float | None:
        xs = [g[aid]["pts"] for g in self.box.values() if aid in g and g[aid]["played"]]
        return round(sum(xs) / len(xs), 1) if xs else None

    # ---------- last night ----------
    def line(self, x: dict, gid: str) -> dict:
        """A player's night, next to that player's average going into the game (None before a third game)."""
        p = {k: x[k] for k in ("id", "name", "team", "pos", "min", "pts", "fgm", "fga", "reb", "ast") if x.get(k) is not None}
        was = self.roster(x["team"], str(self.games[gid].get("start"))).get(x["id"])
        if was and was["g"] >= 3:
            p["avg"], p["mavg"] = was["pts"], was["min"]
        f = self.frm.get(x["id"])
        if f and f["team"] == x["team"]:
            p["from"] = f["from"]
        if self.yr.get(x["id"]):
            p["yr"] = self.yr[x["id"]]
        return p

    @staticmethod
    def impact(p: dict) -> float:
        """Order for Difference Makers: points, plus points above the player's own average."""
        return p["pts"] + (p["pts"] - p["avg"] if "avg" in p else 0)

    def usual(self, ab: str, f) -> float | None:
        """A team's season average of f(own box score, opponent's box score)."""
        xs = []
        for gid in self.sched.get(ab, []):
            g = self.games[gid]
            a, b = self.tg.get((gid, ab)), self.tg.get((gid, g["away"] if g["home"] == ab else g["home"]))
            if a and b and a["fga"] and b["fga"]:
                xs.append(f(a, b))
        return sum(xs) / len(xs) if len(xs) >= MIN_G else None

    def edges(self, gid: str) -> tuple[str, str, dict, dict, dict] | None:
        """Winner, loser, their box scores, and the winner's edge in each area: points for shooting and free throws, extra possessions for the rest."""
        g = self.games[gid]
        win, lose = (g["home"], g["away"]) if g["hs"] > g["as"] else (g["away"], g["home"])
        a, b = self.tg.get((gid, win)), self.tg.get((gid, lose))
        if not a or not b or not a["fga"] or not b["fga"]:
            return None
        efg = lambda t: (t["fgm"] + 0.5 * t["fg3m"]) / t["fga"]           # noqa: E731
        return win, lose, a, b, {"efg": 2 * (efg(a) - efg(b)) * (a["fga"] + b["fga"]) / 2, "d_tov": b["tov"] - a["tov"],
                                 "orb": a["oreb"] - b["oreb"], "ftr": ftm(a) - ftm(b)}

    def why(self, gid: str) -> dict | None:
        """What decided a game: t is the difference maker, more is up to three other notable things.

        The difference maker is the winner's biggest edge. If the winner is strong there all season, its rank is shown (a strength that
        held up); either way the season average sits beside it, so an unusually good night stands out."""
        e = self.edges(gid)
        if not e:
            return None
        win, lose, a, b, edges = e
        W, L = self.short(win), self.short(lose)
        fg = lambda t: 100 * t["fgm"] / t["fga"]                          # noqa: E731
        order = sorted(edges, key=lambda x: -edges[x])
        k = order[0]
        # Was it the winner's offense or its defense? Its season strength decides, then the bigger gap from its own average.
        own, other = {"efg": ("efg", "d_efg"), "d_tov": ("tov", "d_tov"), "orb": ("orb", "drb"), "ftr": ("ftr", "d_ftr")}[k]
        # metric: (number from own and opponent's box score, higher is better?, tonight's number in words, the season average in words)
        FACT = {"efg": (lambda x, y: fg(x), 1, f"{W} shot {{}}% FG", "{}% season average"), "d_efg": (lambda x, y: fg(y), -1, f"{L} shot {{}}% FG", f"{W} allows {{}}%"),
                "tov": (lambda x, y: x["tov"], -1, f"{{}} TO to {L}'s {_n(b['tov'])}", "{} season average"), "d_tov": (lambda x, y: y["tov"], 1, "{} TO forced", "{} season average"),
                "orb": (lambda x, y: x["oreb"], 1, f"{{}} OREB to {L}'s {_n(b['oreb'])}", "{} season average"), "drb": (lambda x, y: y["oreb"], -1, f"{L} held to {{}} OREB", f"{W} allows {{}}"),
                "ftr": (lambda x, y: ftm(x), 1, f"{{}} FTM to {L}'s {_n(ftm(b))}", "{} season average"), "d_ftr": (lambda x, y: ftm(y), -1, f"{L} held to {{}} FTM", f"{W} allows {{}}")}
        rw = self.rk.get(win) or {}

        def gap(m):                                                       # how far above its own average the winner was, as a share of it
            f, sign, *_ = FACT[m]
            u = self.usual(win, f)
            return sign * (f(a, b) - u) / u if u else 0.0
        strong = [m for m in (own, other) if rw.get(m, 999) <= STRONG and gap(m) > -0.1]
        m = max(strong or (own, other), key=gap)
        compare = {"efg": f"{fg(a):.0f}% FG v {fg(b):.0f}%", "d_tov": f"{_n(a['tov'])} TO v {_n(b['tov'])}",
                   "orb": f"{_n(a['oreb'])} OREB v {_n(b['oreb'])}", "ftr": f"{_n(ftm(a))} FTM v {_n(ftm(b))}"}
        if edges[k] < 2:
            t = "No stat separated them."
        else:
            f, _, now, avg = FACT[m]
            u = self.usual(win, f)
            rank = f" (#{rw[m]} US [[{m}]])" if rw.get(m, 999) <= STRONG else ""
            lead = f"{W}'s {EDGE[m]}{rank} was the difference maker." if rank or gap(m) >= 0.05 else f"{W}'s biggest edge was {EDGE[m]}."
            t = f"{lead} {now.format(whole(f(a, b)))}"
            if m == "efg" and a["fg3m"] - b["fg3m"] >= 4:
                t += f" with {_n(a['fg3m'])} 3PM to {_n(b['fg3m'])}"
            t += f" ({avg.format(whole(u))})." if u is not None else "."
        more = []
        if edges[order[1]] >= 5:
            more.append(f"Also: {compare[order[1]]}.")
        ps = [self.line(x, gid) for x in self.box.get(gid, {}).values() if x["played"]]
        hot = max((p for p in ps if p["team"] == win and "avg" in p), key=lambda p: p["pts"] - p["avg"], default=None)
        if hot and hot["pts"] - hot["avg"] >= 8:
            more.append(f"{hot['name']}: {_n(hot['pts'])} PTS, {whole(hot['avg'])} PPG before.")
        dd = max((p for p in ps if p["team"] == win and p["pts"] >= 10 and max(p.get("reb", 0), p.get("ast", 0)) >= 10 and p is not hot), key=lambda p: p["pts"], default=None)
        if dd:
            more.append(f"{dd['name']}: {_n(dd['pts'])} PTS, " + (f"{_n(dd['reb'])} REB." if dd.get("reb", 0) >= 10 else f"{_n(dd['ast'])} AST."))
        up = max((p for p in ps if p["team"] == win and "mavg" in p and p is not hot), key=lambda p: p["min"] - p["mavg"], default=None)
        if up and up["min"] - up["mavg"] >= 10 and up["pts"] >= 8:
            more.append(f"{up['name']}: {_n(up['min'])} MIN, up from {whole(up['mavg'])}, and {_n(up['pts'])} PTS.")
        return {"k": k, "t": t, "more": more[:3]}

    def recap(self, gid: str) -> dict:
        g, m = self.games[gid], self.lines.get(gid) or {}
        margin, home = abs(g["hs"] - g["as"]), g["hs"] > g["as"]
        win, lose = (g["home"], g["away"]) if home else (g["away"], g["home"])
        wr, lr = (g.get("hr"), g.get("ar")) if home else (g.get("ar"), g.get("hr"))
        flags = []
        dog = m["sp"] if m.get("sp") is not None and home else -m["sp"] if m.get("sp") is not None else None      # the winner's spread
        if (lr and (not wr)) or (dog is not None and dog >= 6.5):
            flags.append("Upset")
        mins = (self.tg.get((gid, win)) or {}).get("min") or 0
        if mins >= 222:
            flags.append("Overtime")
        elif margin <= 4:
            flags.append("Close")
        pl = sorted((self.line(x, gid) for x in self.box.get(gid, {}).values() if x["played"]), key=self.impact, reverse=True)
        best = lambda ab, n: [p for p in pl if p["team"] == ab][:n]                       # noqa: E731
        r = {"gid": gid, "win": win, "lose": lose, "flags": flags, "why": self.why(gid), "top": {win: best(win, 3), lose: best(lose, 2)}}
        if dog is not None and dog >= 1:
            r["dog"] = dog
        return r

    def availability(self, gids: list[str]) -> list[dict]:
        """Regulars who missed their first game, or came back after two or more."""
        out = []
        for gid in gids:
            g = self.games[gid]
            for ab in (g["home"], g["away"]):
                if ab not in self.covered:
                    continue
                before, here = self.roster(ab, str(g.get("start"))), self.box.get(gid, {})
                if not here:
                    continue
                for p in before.values():
                    played = (here.get(p["id"]) or {}).get("played")
                    if p["min"] >= REG_MIN and p["g"] >= REG_G and p["pts"] >= 8:
                        if not played and p["missed"] == 0:
                            out.append({"t": "out", "id": p["id"], "name": p["name"], "pos": p["pos"], "team": ab, "pts": p["pts"], "gid": gid, "won": self.won(gid, ab)})
                        elif played and p["missed"] >= 2:
                            out.append({"t": "back", "id": p["id"], "name": p["name"], "pos": p["pos"], "team": ab, "pts": p["pts"], "n": p["missed"], "had": here[p["id"]]["pts"], "gid": gid})
                # A starter-level debut once the season is well under way (5+ games in): someone back from a preseason injury.
                n = sum(1 for x in self.sched[ab] if str(self.games[x].get("start")) < str(g.get("start")))
                for x in here.values():
                    if x["team"] == ab and x["played"] and x["id"] not in before and n >= 5 and self.conf.get(ab) in P4 and x["min"] >= REG_MIN:
                        out.append({"t": "debut", "id": x["id"], "name": x["name"], "pos": x["pos"], "team": ab, "had": x["pts"], "n": n, "gid": gid})
        return sorted(out, key=lambda a: (a["team"] not in MINE, -(a.get("pts") or a.get("had") or 0)))

    def night(self, day: str) -> dict:
        gids = [gid for gid, g in self.by_time() if g.get("date") == day and g.get("final") and g.get("hs") is not None and g.get("as") is not None
                and (g.get("home") in self.covered or g.get("away") in self.covered)]
        recs = [self.recap(g) for g in gids]
        lines = [(self.line(x, gid), gid) for gid in gids for x in self.box.get(gid, {}).values() if x["played"] and x["team"] in self.covered]
        stars = []
        for p, gid in sorted(lines, key=lambda y: -self.impact(y[0]))[:8]:
            g = self.games[gid]
            stars.append({**p, "gid": gid, "opp": g["away"] if g["home"] == p["team"] else g["home"], "won": self.won(gid, p["team"])})
        ex = []                                                         # players who left one of Michael's teams
        for ab in MINE:
            for aid, f in self.frm.items():
                if f["from"] != self.name(ab):
                    continue
                for gid in gids:
                    x = self.box.get(gid, {}).get(aid)
                    if x and x["played"]:
                        ex.append({**self.line(x, gid), "ex": ab, "gid": gid})
        return {"date": day, "games": recs, "stars": stars, "avail": self.availability(gids), "ex": ex}

    # ---------- look ahead ----------
    def clashes(self, a: str, h: str) -> list[dict]:
        """Up to two places the styles meet, as pairs of metrics: strength on strength first, then the widest mismatch, then tempo."""
        out = []
        for o, d in ((a, h), (h, a)):
            x, y = self.stat(o, "adjoe"), self.stat(d, "adjde")
            if x and y and x["r"] <= 25 and y["r"] <= 25:
                out.append((x["r"] + y["r"], "Strength v strength", o, x, d, y))
            for k, dk in CLASH:
                x, y = self.stat(o, k), self.stat(d, dk)
                if not x or not y:
                    continue
                if x["r"] <= STRONG and y["r"] <= STRONG:
                    out.append((20 + (x["r"] + y["r"]) / 5, "Strength v strength", o, x, d, y))
                elif x["r"] <= STRONG and y["r"] >= 200:
                    out.append((40 + (x["r"] + x["of"] - y["r"]) / 5, f"Edge {o}", o, x, d, y))
                elif y["r"] <= STRONG and x["r"] >= 200:
                    out.append((40 + (y["r"] + x["of"] - x["r"]) / 5, f"Edge {d}", d, y, o, x))
        x, y = self.stat(a, "adjt"), self.stat(h, "adjt")
        if x and y and abs(x["r"] - y["r"]) >= 200:
            out.append((35, "Tempo gap", *((a, x, h, y) if x["r"] < y["r"] else (h, y, a, x))))
        return [{"t": t, "a": {"ab": p, **u}, "b": {"ab": q, **v}} for _, t, p, u, q, v in sorted(out, key=lambda z: z[0])[:2]]

    def preview(self, gid: str) -> dict:
        g = self.games[gid]
        a, h = g["away"], g["home"]
        watch, out = {}, {}
        for ab in (a, h):
            ros = sorted((p for p in self.roster(ab).values() if p["missed"] == 0 and p["g"] >= 3), key=lambda p: -p["pts"])
            watch[ab] = [{k: p[k] for k in ("id", "name", "pos", "yr", "pts", "reb", "ast", "from") if p.get(k) is not None} for p in ros[:3]]
            out[ab] = self.absences(ab) if ab in self.covered else []
        return {"gid": gid, "clash": self.clashes(a, h), "watch": watch, "out": out, "id": {ab: self.identity(ab) for ab in (a, h) if ab in self.covered}}

    def ahead(self, day: str) -> dict | None:
        gids = [gid for gid, g in self.by_time() if g.get("date") == day and not g.get("final") and g.get("home")
                and (g["home"] in self.covered or g["away"] in self.covered)]
        return {"date": day, "games": [self.preview(g) for g in gids]} if gids else None

    def meet(self) -> list[str]:
        """Two teams a day to get to know, in a fixed shuffled order, so every Big Ten, Big 12 and ranked team comes round."""
        pool = [ab for ab in self.covered if ab not in MINE and (self.teams[ab].get("conf") in ("Big 12", "Big Ten") or self.ap.get(ab))]
        pool.sort(key=lambda ab: (sum(ord(c) * 31 ** i for i, c in enumerate(ab)) % 997, ab))
        i = 2 * (date.fromisoformat(self.today) - date(2027, 1, 2)).days
        return [pool[(i + j) % len(pool)] for j in range(min(2, len(pool)))] if pool else []

    def build(self) -> dict:
        days = sorted({g["date"] for g in self.games.values() if g.get("final") and g.get("date") and g["date"] <= self.today}, reverse=True)[:DAYS_KEPT]
        nxt = sorted({g["date"] for g in self.games.values() if not g.get("final") and g.get("date") and g["date"] >= self.today})[:2]
        mv = sorted(((v, ab) for ab, v in self.week.items() if ab in self.covered and abs(v) >= 5
                     and min(self.teams[ab]["tv"]["rank"], self.teams[ab]["tv"]["rank"] + v) <= 75), reverse=True)
        moved = lambda xs: [{"t": ab, "by": v, "rank": int(self.teams[ab]["tv"]["rank"])} for v, ab in xs]       # noqa: E731
        nights, ahead = [self.night(d) for d in days], [x for d in nxt if (x := self.ahead(d))]
        teams = {ab: self.profile(ab) for ab in sorted(self.covered)}
        used = {r["gid"] for n in nights + ahead for r in n["games"]} | {g for t in teams.values() for g in (*t["recent"], t["next"]) if g}
        keep = ("date", "start", "home", "away", "hs", "as", "hr", "ar", "hc", "ac", "final", "neu", "tv")
        ids = {ab for g in used for ab in (self.games[g]["home"], self.games[g]["away"])}
        why = {g: w for t in teams.values() for g in t["recent"] if (w := self.why(g))}
        return {
            "games": {g: {k: self.games[g][k] for k in keep if self.games[g].get(k) is not None} for g in sorted(used)},
            "names": {ab: self.name(ab) for ab in sorted(ids)}, "why": why, "poll": self.poll,
            "generated_utc": self.now.isoformat(timespec="seconds"), "mine": MINE, "nat": self.nat, "d1": {"k": D1_KEYS, "t": [[x["id"], x["abbr"], x["name"], x["conf"], *(None if x.get(k) is None else round(x[k], 3 if k == "barthag" else 1) for k in D1_KEYS)] for x in sorted(self.us.values(), key=lambda x: -x["net"])]},
            "nights": nights, "ahead": ahead, "meet": self.meet(),
            "up": moved([x for x in mv if x[0] > 0][:4]), "down": moved([x for x in reversed(mv) if x[0] < 0][:4]),
            "teams": teams,
        }


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    data_dir, out_dir = Path(argv[0] if argv else "data/cbb"), Path(argv[1] if len(argv) > 1 else "site/data")
    d = Scout(data_dir, _json(out_dir / "cbb.json", {}), _json(out_dir / "cbb_teams.json", {}), datetime.now(timezone.utc)).build()
    out_dir.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
    (out_dir / "cbb_scout.json").write_text(txt, encoding="utf-8")
    print(f"cbb_scout.json: {len(d['teams'])} teams, {len(d['nights'])} nights, {sum(len(a['games']) for a in d['ahead'])} games ahead, {len(txt) // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
