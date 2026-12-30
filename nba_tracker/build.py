"""Build site/data/props.json: captured prop lines joined to box scores and graded.

    python -m nba_tracker.build [data_dir] [out_dir]

Also writes "links": FanDuel bet-slip links from data/prop_links.csv for games that haven't tipped.

Grading (same rules as the NFL tracker):
  - Line: the last pre-game capture for the game. DraftKings is primary; FanDuel when
    DraftKings has no line for that player and market. Both books are kept.
  - over / under / push: actual stat vs. that line.
  - void: the player had a line but did not play (reason from the box score when given).
  - pending: game not final yet.
"""

from __future__ import annotations

from . import refresh
from .names import clean_player
from .props import read_captures

import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MARKETS = [
    {"id": "player_points", "short": "PTS", "label": "Points", "stat": "pts"},
    {"id": "player_rebounds", "short": "REB", "label": "Rebounds", "stat": "reb"},
    {"id": "player_assists", "short": "AST", "label": "Assists", "stat": "ast"},
    {"id": "player_threes", "short": "3PM", "label": "Threes made", "stat": "fg3m"},
    {"id": "player_points_rebounds_assists", "short": "PRA", "label": "Pts+Reb+Ast", "stat": "pra"},
    {"id": "player_points_rebounds", "short": "P+R", "label": "Pts+Reb", "stat": "pr"},
    {"id": "player_points_assists", "short": "P+A", "label": "Pts+Ast", "stat": "pa"},
    {"id": "player_rebounds_assists", "short": "R+A", "label": "Reb+Ast", "stat": "ra"},
    {"id": "player_steals", "short": "STL", "label": "Steals", "stat": "stl"},
    {"id": "player_blocks", "short": "BLK", "label": "Blocks", "stat": "blk"},
]
STAT = {m["id"]: m["stat"] for m in MARKETS}

# Combo lines estimated from component lines when the books' own combo line wasn't captured.
# Offsets fit to this repo's captures (Oct 2026, ~1,600 DK/FD snapshots): books most often post
# two-stat combos at the sum of the parts + 0.5, and PRA at the exact sum. Priced -110/-110.
COMBO_PARTS = {
    "player_points_rebounds_assists": ["player_points", "player_rebounds", "player_assists"],
    "player_points_rebounds": ["player_points", "player_rebounds"],
    "player_points_assists": ["player_points", "player_assists"],
    "player_rebounds_assists": ["player_rebounds", "player_assists"],
}
COMBO_OFFSET = {"player_points_rebounds_assists": 0.0, "player_points_rebounds": 0.5,
                "player_points_assists": 0.5, "player_rebounds_assists": 0.5}
EST_PRICE = -110.0


def estimate_combo(mk: str, parts: dict) -> dict | None:
    """Estimated combo line from the component line objects, or None if any part is missing."""
    comps = [parts.get(c) for c in COMBO_PARTS[mk]]
    if any(c is None or c.get("line") is None for c in comps):
        return None
    line = sum(c["line"] for c in comps) + COMBO_OFFSET[mk]
    morning = any(c.get("pt") == "morning" for c in comps)
    return {"line": line, "op": EST_PRICE, "up": EST_PRICE, "est": True,
            "pt": "morning" if morning else "pregame",
            "book": comps[0].get("book"), "cap": max(c.get("cap") or "" for c in comps),
            "mb": min(int(c.get("mb") or 0) for c in comps),
            "from": {c: parts[c]["line"] for c in COMBO_PARTS[mk]}, "alt": {},
            **_est_am(mk, comps)}


def _est_am(mk: str, comps: list[dict]) -> dict:
    """8 AM version of a built combo line (for the movement arrow), when every part has one."""
    if any(c.get("pt") == "morning" for c in comps):
        return {}
    ams = [c.get("am") for c in comps]
    if any(not a or a.get("line") is None for a in ams):
        return {}
    return {"am": {"line": sum(a["line"] for a in ams) + COMBO_OFFSET[mk], "op": EST_PRICE, "up": EST_PRICE}}
BOOK_ORDER = ["draftkings", "fanduel"]


# Book spelling -> ESPN spelling, both already normalized.
NAME_ALIASES = {"cam johnson": "cameron johnson", "carlton carrington": "bub carrington",
                "herb jones": "herbert jones", "ron holland": "ronald holland", "kameron taylor": "kam taylor",
                "alexandre sarr": "alex sarr", "nicolas claxton": "nic claxton"}


def norm_name(n: str) -> str:
    s = unicodedata.normalize("NFKD", clean_player(n)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s.replace("-", " "))
    name = " ".join(w for w in s.split() if w not in {"jr", "sr", "ii", "iii", "iv", "v"})
    return NAME_ALIASES.get(name, name)


def norm_team(n: str) -> str:
    s = str(n or "").lower()
    s = re.sub(r"^la ", "los angeles ", s)
    return re.sub(r"[^a-z0-9]", "", s)


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r.get("player"):          # saved captures keep the name as sent; every reader gets it without the tag
            r["player"] = clean_player(r["player"])
    return rows


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


FD_SLIP = re.compile(r"^https://sportsbook\.fanduel\.com/addToBetslip\?")
# DraftKings slip link: one exact line per outcome id; several ids can share one link (?outcomes=<id>+<id>), as in Stix.
DK_SLIP = re.compile(r"^https://sportsbook\.draftkings\.com/\?outcomes=[^&#]+$")
SLIP_RE = {"fanduel": FD_SLIP, "draftkings": DK_SLIP}


def bet_links(rows: list[dict], resolve, now: datetime) -> dict:
    """Bet-slip links for games that haven't tipped: {aid: {market: {"fanduel" | "draftkings": {point, cap, gid, o, u}}}}.
    resolve(event_id, home, away, commence, player) -> (gid, aid) or None. Latest pull per game (data/prop_links.csv);
    one point per player/market/book (the one with both sides and prices closest to even money). FanDuel's link names the
    market and side, not a number; DraftKings' names one exact line, so it only works while DK still posts that line."""
    grouped: dict[tuple, dict] = defaultdict(lambda: defaultdict(dict))   # (gid, aid, mk, book) -> point -> side -> row
    for r in rows:
        side = (r.get("side") or "").lower()
        rx = SLIP_RE.get(r.get("book"))
        if not rx or side not in ("over", "under") or not rx.match(r.get("outcome_link") or ""):
            continue
        try:
            if datetime.fromisoformat(r["commence_utc"].replace("Z", "+00:00")) <= now:
                continue
        except (KeyError, ValueError, AttributeError):
            continue
        hit = resolve(r["event_id"], r["commence_utc"], r.get("player"))
        if not hit:
            continue
        gid, aid = hit
        grouped[(gid, aid, r["market"], r["book"])][r.get("point", "")][side] = r
    out: dict = {}
    for (gid, aid, mk, book), points in grouped.items():
        both = {pt: v for pt, v in points.items() if "over" in v and "under" in v}

        def balance(item):
            v = item[1]
            o, u = _f(v.get("over", {}).get("price")), _f(v.get("under", {}).get("price"))
            if o is None or u is None:
                return 1.0
            pr = lambda a: 100 / (a + 100) if a > 0 else -a / (-a + 100)
            return abs(pr(o) / (pr(o) + pr(u)) - 0.5)

        pt, sides = sorted((both or points).items(), key=balance)[0]
        any_row = sides.get("over") or sides.get("under")
        entry = {"point": _f(pt), "cap": any_row["captured_at"], "gid": gid}
        for side, key in (("over", "o"), ("under", "u")):
            if side in sides:
                entry[key] = {"url": sides[side]["outcome_link"], "price": _f(sides[side].get("price"))}
        out.setdefault(aid, {}).setdefault(mk, {})[book] = entry
    return out


def line_history(by_time: dict) -> list[list]:
    """[[captured at, line], ...] for one player, market and book: the first capture, then each change."""
    hist: list[list] = []
    for t, sides in sorted(by_time.items()):
        v = _f(next(iter(sides.values()))["point"])
        if v is not None and (not hist or hist[-1][1] != v):
            hist.append([t, v])
    return hist


def build(data_dir: Path, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    caps = read_captures(data_dir) + refresh.upcoming_rows(data_dir / "refresh" / "moves", now)
    box = _read(data_dir / "player_games.csv")
    games = _json(data_dir / "games.json", {})
    # Yesterday's, today's and tomorrow's scoreboards add upcoming/live games (and live scores).
    for name in ("results_yesterday", "games_today", "games_tomorrow"):
        for g in (_json(data_dir / "latest" / f"{name}.json", {}) or {}).get("rows", []):
            gid = g.get("game_id")
            if not gid:
                continue
            start = g.get("start_utc")
            try:
                d = (datetime.fromisoformat(start.replace("Z", "+00:00")) - timedelta(hours=5)).date().isoformat()
            except Exception:
                d = None
            cur = games.get(gid, {})
            games[gid] = {**cur, "date": cur.get("date") or d, "start": start,
                          "home": g["home"]["abbr"], "away": g["away"]["abbr"],
                          "home_name": g["home"]["name"], "away_name": g["away"]["name"],
                          "home_id": g["home"]["team_id"], "away_id": g["away"]["team_id"],
                          "hs": g["home"]["score"], "as": g["away"]["score"],
                          "final": bool(g.get("completed")) or cur.get("final", False),
                          "state": g.get("state"), "status": g.get("status")}

    # ---- players and game logs from box scores
    players: dict[str, dict] = {}
    logs: dict[str, list] = defaultdict(list)
    by_game_name: dict[tuple[str, str], str] = {}     # (game_id, norm name) -> athlete id
    name_idx: dict[str, set] = defaultdict(set)        # norm name -> athlete ids
    from . import tracking        # rebound chances (rc) and potential assists (pot); blank until published
    track = tracking.load(data_dir)
    seen = set()
    for r in sorted(box, key=lambda r: r.get("start_utc") or ""):
        aid = r.get("athlete_id")
        if not aid or (r["game_id"], aid) in seen:
            continue
        seen.add((r["game_id"], aid))
        played = r.get("played") == "True"
        players[aid] = {"name": r["player"], "team": r["team"], "pos": r.get("position") or ""}
        logs[aid].append({"g": r["game_id"], "d": r.get("game_date"), "opp": r.get("opp"), "ha": r.get("home_away"),
                          "st": r.get("starter") == "True", "p": played,
                          "why": r.get("dnp_reason") if not played else "",
                          "min": _f(r.get("min")), "pts": _f(r.get("pts")), "reb": _f(r.get("reb")),
                          "ast": _f(r.get("ast")), "fg3m": _f(r.get("fg3m")),
                          "stl": _f(r.get("stl")), "blk": _f(r.get("blk")),
                          "fga": _f(r.get("fga")), "fta": _f(r.get("fta")), "fg3a": _f(r.get("fg3a")),
                          **track.get((r["game_id"], aid), {})})
        e = logs[aid][-1]
        add = lambda *k: None if any(e[x] is None for x in k) else sum(e[x] for x in k)
        e["pra"], e["pr"], e["pa"], e["ra"] = add("pts", "reb", "ast"), add("pts", "reb"), add("pts", "ast"), add("reb", "ast")
        nn = norm_name(r["player"])
        by_game_name[(r["game_id"], nn)] = aid
        name_idx[nn].add(aid)

    # Rosters cover players with no box score yet.
    for abbr, r in _json(data_dir / "rosters.json", {}).items():
        for a in r.get("players", []):
            aid = a.get("id")
            if not aid or not a.get("name"):
                continue
            if aid not in players:
                players[aid] = {"name": a["name"], "team": abbr, "pos": a.get("pos") or ""}
            else:
                players[aid]["team"] = abbr          # roster is newer than old box scores (trades)
            name_idx[norm_name(a["name"])].add(aid)

    # ---- match odds events to ESPN games (same teams, start within 12 h)
    def game_for(ev_home, ev_away, commence):
        try:
            t = datetime.fromisoformat(commence.replace("Z", "+00:00"))
        except Exception:
            return None
        for gid, g in games.items():
            if norm_team(g.get("home_name")) == norm_team(ev_home) and norm_team(g.get("away_name")) == norm_team(ev_away):
                try:
                    gt = datetime.fromisoformat(str(g.get("start")).replace("Z", "+00:00"))
                except Exception:
                    continue
                if abs((gt - t).total_seconds()) <= 12 * 3600:
                    return gid
        return None

    # ---- lines: for each (event, book, market, player) keep every pre-tip capture, by time.
    # The latest capture is the current line (the ~1 h pre-game pull once it exists, which is
    # what gets graded); the morning (8 AM) capture is kept to show how the line moved.
    snaps: dict[tuple, dict] = defaultdict(lambda: defaultdict(dict))
    for c in caps:
        if (_f(c.get("minutes_before")) or 0) <= 0:
            continue
        snaps[(c["event_id"], c["book"], c["market"], c["player"])][c["captured_at"]][c["side"]] = c
    grouped: dict[tuple, dict] = defaultdict(dict)    # (event, market, player) -> {book: (current sides, morning sides)}
    for (ev, book, mk, pl), by_time in snaps.items():
        times = sorted(by_time)
        cur = by_time[times[-1]]
        am = next((by_time[t] for t in times if (next(iter(by_time[t].values())).get("pull_type") == "morning")), None)
        grouped[(ev, mk, pl)][book] = (cur, am)

    def grade(obj: dict, aid: str, gid: str, mk: str) -> None:
        g = games.get(gid, {})
        log = next((x for x in logs.get(aid, []) if x["g"] == gid), None)
        if g.get("final") and log is not None:
            if not log["p"]:
                obj["res"], obj["why"] = "void", log.get("why") or "did not play"
            else:
                act = log.get(STAT[mk])
                obj["act"] = act
                obj["res"] = None if act is None else ("over" if act > obj["line"] else "under" if act < obj["line"] else "push")
        elif g.get("final"):
            obj["res"], obj["why"] = "void", "no box score entry (likely inactive)"
        else:
            obj["res"] = "pending"

    lines: dict[str, dict] = defaultdict(dict)        # aid -> game_id -> market -> line obj
    unmatched_games, unmatched_players = set(), set()
    ev_game: dict[str, str | None] = {}
    for (ev, mk, pl), books in grouped.items():
        any_row = next(iter(next(iter(books.values()))[0].values()))
        if ev not in ev_game:
            ev_game[ev] = game_for(any_row["home_team"], any_row["away_team"], any_row["commence_utc"])
        gid = ev_game[ev]
        if not gid:
            unmatched_games.add(f'{any_row["away_team"]} @ {any_row["home_team"]}')
            continue
        nn = norm_name(pl)
        aid = by_game_name.get((gid, nn))
        if not aid:
            g = games.get(gid, {})
            cands = [a for a in name_idx.get(nn, ()) if players[a]["team"] in (g.get("home"), g.get("away"))]
            cands = cands or list(name_idx.get(nn, ()))
            aid = cands[0] if len(cands) == 1 else None
        if not aid:
            aid = "n:" + nn                            # no box score yet (e.g. first game of the season)
            g = games.get(gid, {})
            players.setdefault(aid, {"name": pl, "team": "", "pos": "", "nolog": True})
            unmatched_players.add(pl)
        per_book = {}
        for book, (sides, am) in books.items():
            o, u = sides.get("Over"), sides.get("Under")
            base = o or u
            per_book[book] = {"line": _f(base["point"]), "op": _f(o["price"]) if o else None,
                              "up": _f(u["price"]) if u else None, "cap": base["captured_at"],
                              "mb": int(_f(base["minutes_before"]) or 0), "pt": base.get("pull_type") or "pregame"}
            if am and am is not sides:
                ao, au = am.get("Over"), am.get("Under")
                ab = ao or au
                per_book[book]["am"] = {"line": _f(ab["point"]), "op": _f(ao["price"]) if ao else None,
                                        "up": _f(au["price"]) if au else None, "cap": ab["captured_at"]}
        prim = next((b for b in BOOK_ORDER if b in per_book and per_book[b]["line"] is not None), None)
        if prim is None:
            continue
        obj = {**per_book[prim], "book": prim, "alt": {b: v for b, v in per_book.items() if b != prim}}
        grade(obj, aid, gid, mk)
        if obj["res"] == "pending":      # every change since the first capture, for the Board's "since open" graph
            obj["hist"] = line_history(snaps[(ev, prim, mk, pl)])
        lines[aid][gid] = {**lines[aid].get(gid, {}), mk: obj}

    # ---- estimated combo lines where the real one is missing
    for aid, by_game in lines.items():
        for gid, ms in by_game.items():
            for mk in COMBO_PARTS:
                if mk in ms:
                    continue
                est = estimate_combo(mk, ms)
                if est:
                    grade(est, aid, gid, mk)
                    ms[mk] = est

    # ---- FanDuel bet-slip links (optional: a problem here must never stop the build)
    try:
        def resolve(ev, commence, pl):
            if ev not in ev_game:
                ca = next((c for c in caps if c["event_id"] == ev), None)
                ev_game[ev] = game_for(ca["home_team"], ca["away_team"], commence) if ca else None
            gid = ev_game[ev]
            if not gid:
                return None
            nn = norm_name(pl)
            aid = by_game_name.get((gid, nn))
            if not aid:
                g = games.get(gid, {})
                cands = [a for a in name_idx.get(nn, ()) if players[a]["team"] in (g.get("home"), g.get("away"))]
                cands = cands or list(name_idx.get(nn, ()))
                aid = cands[0] if len(cands) == 1 else "n:" + nn if "n:" + nn in players else None
            return (gid, aid) if aid else None
        links = bet_links(_read(data_dir / "prop_links.csv"), resolve, now)
    except Exception:
        links = {}

    # ---- latest pre-game spread per upcoming game (home team's number), DraftKings then FanDuel
    spreads: dict[str, tuple] = {}
    for f in sorted((data_dir / "odds_log").glob("*.csv"))[-2:]:
        for r in _read(f):
            if r["market"] != "spreads" or r["book"] not in BOOK_ORDER or r["in_play"] == "True" or r["outcome"] != r["home_team"]:
                continue
            if r["commence_utc"] <= now.strftime("%Y-%m-%dT%H:%M:%SZ"):
                continue
            key = (-BOOK_ORDER.index(r["book"]), r["fetched_at"])
            if r["event_id"] not in spreads or key >= spreads[r["event_id"]][0]:
                spreads[r["event_id"]] = (key, r)
    for _, r in spreads.values():
        gid = game_for(r["home_team"], r["away_team"], r["commence_utc"])
        if gid:
            games[gid]["sp"] = _f(r["point"])

    pull_log = _read(data_dir / "pull_log.csv")
    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "markets": MARKETS,
        "games": games,
        "players": players,
        "logs": logs,
        "lines": lines,
        "links": links,
        "pulls": pull_log[-60:],
        "unmatched": {"games": sorted(unmatched_games), "players": sorted(unmatched_players)},
    }


def trim_past(d: dict, now: datetime | None = None) -> dict:
    """For the site file only: games before today (US Eastern) keep just the graded line, not the morning line or
    the other book, so the app stays fast. Every capture stays in data/."""
    today = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/New_York")).date().isoformat()
    past = {gid for gid, g in d["games"].items() if (g.get("date") or today) < today}
    drop = ("am", "alt", "cap", "mb")
    for by_game in d["lines"].values():
        for gid, markets in by_game.items():
            if gid in past:
                for line in markets.values():
                    for k in drop:
                        line.pop(k, None)
    for gid, line in (d.get("game_lines") or {}).items():
        if gid in past:
            for k in drop:
                line.pop(k, None)
    return d


BOARD_GAMES = 5
BOARD_MARKETS = ("player_points", "player_rebounds", "player_assists", "player_threes")


def board_lines(d: dict, recent: dict) -> dict:
    """{aid: {market: {game id: line}}}: each listed player's lines in his last few played games before each game on the
    board, so the Board can draw them without loading the older-results file."""
    out: dict = {}
    for aid, by_game in recent.items():
        played = sorted((r for r in d["logs"].get(aid, []) if r["p"]), key=lambda r: r["d"] or "")
        want = set()
        for gid in by_game:
            day = (d["games"].get(gid) or {}).get("date") or "9999"
            want |= {r["g"] for r in [r for r in played if (r["d"] or "") < day][-BOARD_GAMES:]}
        for gid in want:
            for mk, line in (d["lines"].get(aid, {}).get(gid) or {}).items():
                if mk in BOARD_MARKETS and line.get("line") is not None:
                    out.setdefault(aid, {}).setdefault(mk, {})[gid] = line["line"]
    return out


def split_history(d: dict, now: datetime | None = None) -> tuple[dict, dict]:
    """(what the app loads up front, what it loads only when older results are opened).

    Up front: lines from yesterday (US Eastern) on, and the box-score logs of the players in them (the board's
    averages). Older lines, everyone else's logs and the frozen defense ranks go in the history file."""
    local = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/New_York")).date()
    cutoff = (local - timedelta(days=1)).isoformat()
    recent, older = {}, {}
    for aid, by_game in d["lines"].items():
        for gid, markets in by_game.items():
            old = ((d["games"].get(gid) or {}).get("date") or cutoff) < cutoff
            (older if old else recent).setdefault(aid, {})[gid] = markets
    history = {"lines": older, "logs": {a: v for a, v in d["logs"].items() if a not in recent}}
    if "defense" in d:
        history["defense"] = d["defense"]
    core = {k: v for k, v in d.items() if k != "defense"}
    core["lines"] = recent
    core["last"] = board_lines(d, recent)
    core["logs"] = {a: v for a, v in d["logs"].items() if a in recent}
    core["history_v"] = hashlib.sha1(json.dumps(history, sort_keys=True).encode()).hexdigest()[:10]
    return core, history


def write_site(d: dict, out_dir: Path, name: str, now: datetime | None = None) -> None:
    core, history = split_history(trim_past(d, now), now)
    for file, payload in ((f"{name}.json", core), (f"{name}_history.json", history)):
        (out_dir / file).write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    data_dir = Path(argv[0] if argv else "data")
    out_dir = Path(argv[1] if len(argv) > 1 else "site/data")
    out_dir.mkdir(parents=True, exist_ok=True)
    d = build(data_dir)
    from . import defense          # frozen opponent-defense ranks (data/defense/), written by the collection run
    d["defense"] = defense.load(data_dir)
    d["def_board"] = defense.board(d, datetime.now(timezone.utc))
    write_site(d, out_dir, "props")
    print(f"props.json: {len(d['players'])} players, {sum(len(v) for v in d['lines'].values())} player-games with lines, "
          f"unmatched games {len(d['unmatched']['games'])}, players {len(d['unmatched']['players'])}")
    try:                           # Signals page (frozen NBA-TH-010..015); a failure here must not block props.json
        from . import signals
        signals.main([str(data_dir), str(out_dir)])
    except Exception as e:         # noqa: BLE001
        print(f"signals.json failed: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
