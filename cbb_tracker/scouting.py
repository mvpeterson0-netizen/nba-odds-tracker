"""Build site/data/cbb_scout.json: a profile for every Power 4 and ranked team, and the Rundown (last night + look ahead).

    python -m cbb_tracker.scouting [data_dir] [site_data_dir]      (run after cbb_tracker.team_metrics)

Everything here is computed from files the scheduled runs already save, and every sentence is filled in from a template.
It makes no network calls: no odds requests, no AI.

Inputs
  site/data/cbb.json, cbb_teams.json   games, lines, four factors and ratings (build.py, team_metrics.py)
  data/cbb/player_games.csv, shots.csv, player_stats.csv, team_games.csv   box scores
  data/cbb/torvik/*.csv                rating movement over the past week
  data/cbb/roster_moves.json           offseason transfers, entered once by hand

"Points added" = points minus what an average Power 4 shooter scores on the same shots. Scoring only: no defense or passing.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import torvik

ET = ZoneInfo("America/New_York")
MINE = ["ISU", "IOWA"]                       # always covered first
P4 = ("ACC", "Big 12", "Big Ten", "SEC")
DAYS_KEPT = 7                                # past days the Rundown can page back through
MIN_G = 5                                    # fewer tracked games than this: no Power 4 ranks
REG_MIN, REG_G = 20, 4                       # a "regular": 20+ minutes a game over 4+ games
STRONG, WEAK = 12, 12                        # top or bottom 12 of the Power 4 (about 68 teams)

# key: (label, higher is better (None = just style), phrase when high/good, phrase when low/bad)
FACTORS = {
    "efg": ("Shooting", True, "shoots it well", "struggles to shoot"),
    "tov": ("Ball security", False, "takes care of the ball", "turns it over"),
    "orb": ("Offensive rebounding", True, "crashes the offensive glass", "gets few second chances"),
    "ftr": ("Getting to the line", True, "lives at the free-throw line", "rarely gets to the line"),
    "d_efg": ("Shot defense", False, "makes opponents miss", "gives up good shots"),
    "d_tov": ("Forcing turnovers", True, "forces turnovers", "doesn't force turnovers"),
    "drb": ("Defensive rebounding", True, "cleans up the defensive glass", "gives up second chances"),
    "d_ftr": ("Defending without fouling", False, "defends without fouling", "fouls a lot"),
    "tpar": ("Three-point volume", None, "lives behind the three-point line", "rarely shoots threes"),
}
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
        pts = tsa = 0.0
        for g in self.box.values():
            for x in g.values():
                if x["played"] and x["fga"] is not None:
                    pts, tsa = pts + x["pts"], tsa + x["fga"] + 0.44 * (x["fta"] or 0)
        self.pps = pts / tsa if tsa else 1.0                              # average points per shooting attempt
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
        self.p4 = [t for t in self.teams.values() if t.get("conf") in P4 and (t.get("season") or {}).get("g", 0) >= MIN_G]
        self.rk: dict[str, dict[str, int]] = defaultdict(dict)
        for k, (_, hi, *_r) in FACTORS.items():
            vals = [t for t in self.p4 if t["season"].get(k) is not None]
            for t in vals:
                v = t["season"][k]
                self.rk[t["abbr"]][k] = 1 + sum((x["season"][k] < v) if hi is False else (x["season"][k] > v) for x in vals)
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

    def fresh(self, ab: str) -> bool:
        """Is the poll rank current? Teams outside the Power 4 can go weeks between tracked games, and the poll changes weekly."""
        return self.seen.get(ab, "") >= (date.fromisoformat(self.today) - timedelta(days=7)).isoformat()

    def name(self, ab: str) -> str:
        return self.loc.get(ab) or ab

    # ---------- players ----------
    def roster(self, ab: str, before: str | None = None) -> dict[str, dict]:
        """Season averages per player over the team's finished games (only those tipping before `before`, if given)."""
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
            out[aid] = p
        return out

    def absences(self, ab: str, before: str | None = None) -> list[dict]:
        """Regulars who sat out the team's latest game(s), with the team's record and the biggest beneficiary since."""
        ros, out = self.roster(ab, before), []
        gids = [g for g in self.sched.get(ab, []) if g in self.box and (before is None or str(self.games[g].get("start")) < before)]
        for p in ros.values():
            if not p["missed"] or p["min"] < REG_MIN or p["g"] < REG_G:
                continue
            a = {k: p[k] for k in ("id", "name", "pts", "min", "missed")}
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
    def traits(self, ab: str) -> tuple[list[str], list[str]]:
        """What a team does well and badly, strongest first, as short phrases with the rank behind each."""
        t = self.teams.get(ab) or {}
        tv, rk, n = t.get("tv") or {}, self.rk.get(ab) or {}, len(self.p4)
        good, bad = [], []
        for k, what in (("adjoe_rk", "offense"), ("adjde_rk", "defense")):
            if tv.get(k) and tv[k] <= 25:
                good.append((tv[k] / 40, f"No. {tv[k]} {what} in the country"))
            elif tv.get(k) and tv[k] >= 100 and t.get("conf") in P4:
                bad.append((0.1, f"{ordinal(tv[k])}-ranked {what}"))
        for k, (_, hi, up, dn) in FACTORS.items():
            if hi is None or k not in rk:
                continue
            if rk[k] <= STRONG:
                good.append((rk[k] / STRONG, f"{up} ({ordinal(rk[k])})"))
            elif rk[k] > n - WEAK:
                bad.append(((n - rk[k] + 1) / WEAK, f"{dn} ({ordinal(rk[k])})"))
        return [x for _, x in sorted(good)], [x for _, x in sorted(bad)]

    def pace(self, ab: str) -> str:
        r = ((self.teams.get(ab) or {}).get("tv") or {}).get("adjt_rk")
        if not r:
            return ""
        back = self.nat - r + 1
        if r <= 40:
            return f"plays fast ({ordinal(r)} in the country)"
        if back <= 40:
            return "plays slower than anyone in the country" if back == 1 else f"plays slow ({ordinal(back)}-slowest in the country)"
        return ""

    def identity(self, ab: str) -> str:
        """One line on who a team is: its two best traits, its tempo if unusual, and its worst one."""
        good, bad = self.traits(ab)
        bits = [x for x in (*good[:2], self.pace(ab)) if x]
        s = ", ".join(bits)
        if bad:
            s = f"{s}. Weak spot: {bad[0]}" if s else f"Weak spot: {bad[0]}"
        return s[:1].upper() + s[1:] + "." if s else "Middle of the pack in most areas so far."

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
             "tv": {k: (t.get("tv") or {}).get(k) for k in ("rank", "adjoe_rk", "adjde_rk", "adjt_rk")}, "week": self.week.get(ab),
             "id": self.identity(ab), "good": good[:5], "bad": bad[:4], "pace": self.pace(ab),
             "style": [{"k": k, "l": FACTORS[k][0], "v": t["season"][k], "r": self.rk[ab][k]} for k in FACTORS if k in self.rk.get(ab, {})],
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
    def added(self, x: dict) -> float | None:
        return None if x["fga"] is None else round(x["pts"] - self.pps * (x["fga"] + 0.44 * (x["fta"] or 0)), 1)

    def line(self, x: dict) -> dict:
        p = {k: x[k] for k in ("id", "name", "team", "min", "pts", "fga", "fta", "reb", "ast") if x.get(k) is not None}
        p["add"] = self.added(x)
        return p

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
        """The biggest edge in the box score, and whether it fits what the winner (or loser) usually does."""
        e = self.edges(gid)
        if not e:
            return None
        win, lose, a, b, edges = e
        k = max(edges, key=lambda x: edges[x])
        if edges[k] < 2:
            return {"k": None, "t": "No single edge stood out in the box score."}
        W, pct = self.name(win), lambda t: round(100 * t["fgm"] / t["fga"])    # noqa: E731
        if k == "efg":
            threes = 3 * (a["fg3m"] - b["fg3m"])
            t = (f"{W} made {_n(a['fg3m'])} threes to {_n(b['fg3m'])}." if threes >= 12 and threes >= edges[k] * 0.6
                 else f"{W} shot {pct(a)}% to {pct(b)}%." if pct(a) - pct(b) >= 4 or (pct(a) > pct(b) and threes <= 0) else f"{W} got more out of its shots, with {_n(a['fg3m'])} threes to {_n(b['fg3m'])}.")
        elif k == "d_tov":
            t = f"{W} committed {_n(a['tov'])} turnovers to {_n(b['tov'])}."
        elif k == "orb":
            t = f"{W} grabbed {_n(a['oreb'])} offensive rebounds to {_n(b['oreb'])}."
        else:
            t = f"{W} made {_n(ftm(a))} free throws to {_n(ftm(b))}."
        # Did a season strength win out, or did one give way?
        rw, rl, n = self.rk.get(win) or {}, self.rk.get(lose) or {}, len(self.p4)
        mine = {"efg": ("efg", "d_efg"), "d_tov": ("d_tov", "tov"), "orb": ("orb", "drb"), "ftr": ("ftr", "d_ftr")}[k]
        opp = {"efg": "d_efg", "d_tov": "tov", "orb": "drb", "ftr": "d_ftr"}[k]
        fit = next((m for m in mine if rw.get(m, 99) <= STRONG), None)
        if rl.get(opp, 99) <= STRONG and lose in self.rk:
            t += f" {self.name(lose)} is usually {ordinal(rl[opp])} in the Power 4 in {FACTORS[opp][0].lower()}."
        elif fit:
            t += f" That's a season strength: {ordinal(rw[fit])} in the Power 4 in {FACTORS[fit][0].lower()}."
        elif rw.get(mine[0], 0) > n - WEAK:
            t += f" That's not its norm: {ordinal(rw[mine[0]])} in the Power 4 in {FACTORS[mine[0]][0].lower()}."
        return {"k": k, "t": t}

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
        pl = sorted((x for x in self.box.get(gid, {}).values() if x["played"]), key=lambda x: -(x["pts"] + (self.added(x) or 0)))
        best = lambda ab, n: [self.line(x) for x in pl if x["team"] == ab][:n]            # noqa: E731
        r = {"gid": gid, "win": win, "lose": lose, "flags": flags, "why": self.why(gid), "top": {win: best(win, 3), lose: best(lose, 2)}}
        if dog is not None and dog >= 1:
            r["dog"] = dog
        # Ranks as of the game: weight for ordering
        r["w"] = round((26 - (wr or 26)) + (26 - (lr or 26)) + 14 * ("Upset" in flags) + 6 * (margin <= 4) + 4 * bool(g.get("hc") and g.get("hc") == g.get("ac")), 1)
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
                            out.append({"t": "out", "id": p["id"], "name": p["name"], "team": ab, "pts": p["pts"], "gid": gid, "won": self.won(gid, ab)})
                        elif played and p["missed"] >= 2:
                            out.append({"t": "back", "id": p["id"], "name": p["name"], "team": ab, "pts": p["pts"], "n": p["missed"], "had": here[p["id"]]["pts"], "gid": gid})
                # A starter-level debut once the season is well under way (5+ games in): someone back from a preseason injury.
                n = sum(1 for x in self.sched[ab] if str(self.games[x].get("start")) < str(g.get("start")))
                for x in here.values():
                    if x["team"] == ab and x["played"] and x["id"] not in before and n >= 5 and self.conf.get(ab) in P4 and x["min"] >= REG_MIN:
                        out.append({"t": "debut", "id": x["id"], "name": x["name"], "team": ab, "had": x["pts"], "n": n, "gid": gid})
        return sorted(out, key=lambda a: (a["team"] not in MINE, -(a.get("pts") or a.get("had") or 0)))

    def night(self, day: str) -> dict:
        gids = [gid for gid, g in self.games.items() if g.get("date") == day and g.get("final") and g.get("hs") is not None and g.get("as") is not None
                and (g.get("home") in self.covered or g.get("away") in self.covered)]
        recs = sorted((self.recap(g) for g in gids), key=lambda r: -r["w"])
        lines = [x for gid in gids for x in self.box.get(gid, {}).values() if x["played"] and x["team"] in self.covered and self.added(x) is not None]
        stars = []
        for x in sorted(lines, key=lambda x: -(x["pts"] + self.added(x)))[:8]:
            gid = next(g for g in gids if self.box[g].get(x["id"]) is x)
            g = self.games[gid]
            p = self.roster(x["team"]).get(x["id"], {})
            stars.append({**self.line(x), "gid": gid, "opp": g["away"] if g["home"] == x["team"] else g["home"], "won": self.won(gid, x["team"]),
                          "avg": p.get("pts"), "g": p.get("g"), "pos": p.get("pos"), "from": p.get("from")})
        ex = []                                                         # players who left one of Michael's teams
        for ab in MINE:
            for aid, f in self.frm.items():
                if f["from"] != self.name(ab):
                    continue
                for gid in gids:
                    x = self.box.get(gid, {}).get(aid)
                    if x and x["played"]:
                        ex.append({**self.line(x), "ex": ab, "gid": gid, "avg": self.roster_by_id(aid)})
        return {"date": day, "games": recs, "stars": stars, "avail": self.availability(gids), "ex": ex}

    # ---------- look ahead ----------
    def clashes(self, a: str, h: str) -> list[str]:
        """Up to two lines on where the styles meet: strength on strength first, then the widest mismatch, then tempo."""
        th = (self.teams.get(h) or {}).get("tv") or {}
        ta = (self.teams.get(a) or {}).get("tv") or {}
        out, n = [], len(self.p4)
        for o, d, x, y in ((a, h, ta, th), (h, a, th, ta)):
            if x.get("adjoe_rk") and y.get("adjde_rk") and x["adjoe_rk"] <= 25 and y["adjde_rk"] <= 25:
                out.append((x["adjoe_rk"] + y["adjde_rk"], f"{self.name(o)}'s No. {x['adjoe_rk']} offense meets {self.name(d)}'s No. {y['adjde_rk']} defense."))
        for o, d in ((a, h), (h, a)):
            ro, rd = self.rk.get(o) or {}, self.rk.get(d) or {}
            for k, dk in CLASH:
                if k not in ro or dk not in rd:
                    continue
                if ro[k] <= STRONG and rd[dk] <= STRONG:
                    out.append((20 + ro[k] + rd[dk], f"{self.name(o)} {FACTORS[k][2]} ({ordinal(ro[k])}), and {self.name(d)} {FACTORS[dk][2]} ({ordinal(rd[dk])})."))
                elif ro[k] <= STRONG and rd[dk] > n - 20:
                    out.append((40 + ro[k] + n - rd[dk], f"Edge {self.name(o)}: it {FACTORS[k][2]} ({ordinal(ro[k])}), and {self.name(d)} {FACTORS[dk][3]} ({ordinal(rd[dk])})."))
                elif rd[dk] <= STRONG and ro[k] > n - 20:
                    out.append((40 + rd[dk] + n - ro[k], f"Edge {self.name(d)}: it {FACTORS[dk][2]} ({ordinal(rd[dk])}), and {self.name(o)} {FACTORS[k][3]} ({ordinal(ro[k])})."))
        if ta.get("adjt_rk") and th.get("adjt_rk") and abs(ta["adjt_rk"] - th["adjt_rk"]) >= 200:
            f, s = (a, h) if ta["adjt_rk"] < th["adjt_rk"] else (h, a)
            rf, rs = sorted((ta["adjt_rk"], th["adjt_rk"]))
            out.append((35, f"Tempo fight: {self.name(f)} is {ordinal(rf)} in the country in pace, and {self.name(s)} is {ordinal(rs)}."))
        seen, best = set(), []
        for _, t in sorted(out):
            if t not in seen and len(best) < 2:
                seen.add(t)
                best.append(t)
        return best

    def preview(self, gid: str) -> dict:
        g = self.games[gid]
        a, h = g["away"], g["home"]
        watch, out = {}, {}
        for ab in (a, h):
            ros = sorted((p for p in self.roster(ab).values() if p["missed"] == 0 and p["g"] >= 3), key=lambda p: -p["pts"])
            watch[ab] = [{k: p[k] for k in ("id", "name", "pos", "pts", "reb", "ast", "from") if p.get(k) is not None} for p in ros[:3]]
            out[ab] = self.absences(ab) if ab in self.covered else []
        sp = (self.lines.get(gid) or {}).get("sp")
        sp = sp if sp is not None else (g.get("early") or {}).get("sp")
        ra, rh = g.get("ar") or 26, g.get("hr") or 26
        w = (26 - ra) + (26 - rh) + (8 if g.get("hc") and g.get("hc") == g.get("ac") else 0) + (6 if sp is not None and abs(sp) <= 4.5 else 0)
        return {"gid": gid, "clash": self.clashes(a, h), "watch": watch, "out": out, "id": {ab: self.identity(ab) for ab in (a, h) if ab in self.covered}, "w": w}

    def ahead(self, day: str) -> dict | None:
        gids = [gid for gid, g in self.games.items() if g.get("date") == day and not g.get("final") and g.get("home")
                and (g["home"] in self.covered or g["away"] in self.covered)]
        return {"date": day, "games": sorted((self.preview(g) for g in gids), key=lambda r: -r["w"])} if gids else None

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
            "names": {ab: self.name(ab) for ab in sorted(ids)}, "why": {g: w["t"] for g, w in why.items()}, "pps": round(self.pps, 3),
            "generated_utc": self.now.isoformat(timespec="seconds"), "mine": MINE, "p4n": len(self.p4), "nat": self.nat,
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
