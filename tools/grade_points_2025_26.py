"""Grade the frozen points signals on 2025-26 by running nba_tracker.signals.build() unchanged.

Pass bar, written before the first run: HOLDS = ROI above 0 and at least 2 points better than betting that side on every
line in the same group; STRONG = also a 95% interval (bootstrap by game date) entirely above 0.
"""
import csv, json, random, shutil, sys, tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nba_tracker import signals, defense
from nba_tracker.build import norm_name, norm_team, _f

H = ROOT / "data/history"
box = list(csv.DictReader((H / "nba_box_2025-26/player_games.csv").open()))
games = json.loads((H / "nba_box_2025-26/games.json").read_text())
teams30 = {t for t, n in __import__("collections").Counter(g["home"] for g in games.values()).items() if n > 20}
games = {k: g for k, g in games.items() if g["home"] in teams30 and g["away"] in teams30 and g["date"] != "2025-12-16"}  # no All-Star, no Cup final
box = [r for r in box if r["game_id"] in games]
lines = list(csv.DictReader((H / "nba_points_2025-26/lines.csv").open()))

by_home = defaultdict(list)
for gid, g in games.items():
    by_home[norm_team(g["home_name"])].append((signals._dt(g["start"]), gid))
def gid_for(home, commence):
    t = signals._dt(commence)
    return next((gid for s, gid in by_home[norm_team(home)] if abs((s - t).total_seconds()) <= 6 * 3600), None)

d = Path(tempfile.mkdtemp())
(d / "games.json").write_text(json.dumps(games))
shutil.copy(H / "nba_box_2025-26/player_games.csv", d / "player_games.csv")
if len(box) != sum(1 for _ in (d / "player_games.csv").open()) - 1:
    with (d / "player_games.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, box[0].keys()); w.writeheader(); w.writerows(box)
(d / "prop_captures").mkdir()
fields = "captured_at,event_id,commence_utc,minutes_before,home_team,away_team,book,market,player,side,point,price,market_updated,pull_type".split(",")
with (d / "prop_captures/all.csv").open("w", newline="") as f:
    w = csv.DictWriter(f, fields); w.writeheader()
    for r in lines:
        if r["book"] not in ("draftkings", "fanduel"):
            continue
        for side, k in (("Over", "over_price"), ("Under", "under_price")):
            if r[k]:
                w.writerow({"captured_at": r["snapshot_utc"], "event_id": r["event_id"], "commence_utc": r["commence_utc"],
                            "home_team": r["home"], "away_team": r["away"], "book": r["book"], "market": "player_points",
                            "player": r["player"], "side": side, "point": r["line"], "price": r[k], "pull_type": "pregame"})

# one graded line per player-game: DraftKings, else FanDuel
row_by = {(r["game_id"], norm_name(r["player"])): r for r in box}
best = {}
for r in lines:
    if r["book"] not in ("draftkings", "fanduel") or not (r["over_price"] and r["under_price"]):
        continue
    gid = gid_for(r["home"], r["commence_utc"])
    b = gid and row_by.get((gid, norm_name(r["player"])))
    if not b:
        continue
    k = (gid, b["athlete_id"])
    if k not in best or r["book"] == "draftkings":
        best[k] = (r, b)
graded = [(r, b) for r, b in best.values() if b["played"] == "True" and _f(b["pts"]) is not None]
unmatched = sorted({r["player"] for r in lines if (g := gid_for(r["home"], r["commence_utc"])) and (g, norm_name(r["player"])) not in row_by})

# frozen points-vs-C ranks by date, earlier games only, same table() as live
ent = []
for r, b in graded:
    if b["position"] == "C":
        g = games[b["game_id"]]
        ent.append({"d": g["date"], "opp": g["away"] if b["team"] == g["home"] else g["home"], "diff": _f(b["pts"]) - _f(r["line"])})
(d / "defense").mkdir()
teams = sorted(teams30)
for day in sorted({g["date"] for g in games.values()}):
    (d / "defense" / f"{day}.json").write_text(json.dumps({"ranks": {"player_points|C": defense.table(ent, teams, day)}}))

out = signals.build(d)

def am(p):
    p = _f(p); return p / 100 if p > 0 else 100 / -p

def summary(bets, name):
    n = len(bets)
    if not n:
        return f"{name}: no bets"
    w = sum(b["res"] == "W" for b in bets); l = sum(b["res"] == "L" for b in bets)
    u = sum(b["u"] for b in bets)
    days = defaultdict(list)
    for b in bets:
        days[b["date"]].append(b["u"])
    days = list(days.values()); rng = random.Random(1); sims = []
    for _ in range(4000):
        s = [x for day in rng.choices(days, k=len(days)) for x in day]
        sims.append(sum(s) / len(s))
    sims.sort()
    return f"{name}: {w}-{l}-{n-w-l}  win {100*w/max(w+l,1):.1f}%  ROI {100*u/n:+.1f}%  95% [{100*sims[100]:+.1f}, {100*sims[3899]:+.1f}]"

def blind(side, pos=None):
    out_ = []
    for r, b in graded:
        if pos and b["position"] != pos:
            continue
        m = (_f(b["pts"]) - _f(r["line"])) * (1 if side == "Over" else -1)
        out_.append({"res": "W" if m > 0 else "L" if m < 0 else "P", "date": games[b["game_id"]]["date"],
                     "u": am(r["over_price" if side == "Over" else "under_price"]) if m > 0 else -1.0 if m < 0 else 0.0})
    return out_

print("games", len(games), "graded player-games", len(graded), "unmatched names", len(unmatched), unmatched[:25])
for side in ("Under", "Over"):
    print(summary(blind(side), f"ALL {side}"))
    print(summary(blind(side, "C"), f"ALL centers {side}"))
for s in out["signals"]:
    if s["kind"] == "player":
        bets = [b for b in s["bets"] if b["mk"] == "pts"]
        print(summary(bets, f"{s['id']} {s['title']}"))
        for label, lo, hi in (("  Oct-Dec", "2025-10", "2026-01"), ("  Jan-Mar", "2026-01", "2026-05")):
            print(summary([b for b in bets if lo <= b["date"] < hi], label))
