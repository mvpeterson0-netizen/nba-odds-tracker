"""One-time pull: 2025-26 NBA regular-season player points lines (The Odds API historical).

One snapshot per game, 60 minutes before tip. 10 credits per game (10 books = 1 region),
1 credit per game day for the event list. Resumable: games already in games.csv are skipped.
Stdlib only. The key is never printed.
"""
import csv, json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta, timezone

KEY = os.environ.get("ODDS_API_KEY_20K", "").strip()
API = "https://api.the-odds-api.com/v4"
SPORT = "basketball_nba"
BOOKS = "draftkings,fanduel,betmgm,williamhill_us,betrivers,fanatics,espnbet,hardrockbet,bovada,betonlineag"
FIRST, LAST = date(2025, 10, 21), date(2026, 4, 12)
CAP = 13000          # never spend more than this, across resumed runs
OUT = "data/history/nba_points_2025-26"
LINES, GAMES = f"{OUT}/lines.csv", f"{OUT}/games.csv"
LINE_F = ["event_id", "commence_utc", "home", "away", "snapshot_utc", "book", "player", "line",
          "over_price", "under_price", "book_updated_utc"]
GAME_F = ["event_id", "commence_utc", "home", "away", "snapshot_utc", "status", "rows", "credits"]


def get(path, **params):
    url = f"{API}{path}?" + urllib.parse.urlencode({"apiKey": KEY, **params})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=45) as r:
                return r.status, json.loads(r.read()), r.headers
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(3 * (attempt + 1)); continue
            return e.code, None, e.headers
        except Exception:
            time.sleep(3 * (attempt + 1))
    return 0, None, {}


def add(path, fields, rows):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fields)
        if new:
            w.writeheader()
        w.writerows(rows)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def save(msg):
    subprocess.run(["git", "add", OUT], check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode:
        subprocess.run(["git", "commit", "-qm", f"backfill: {msg}"], check=True)
        subprocess.run(["git", "push", "-q", "origin", "HEAD"], check=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    notes = []
    def note(s):
        print(s, flush=True); notes.append(f"{iso(datetime.now(timezone.utc))} {s}")
        with open(f"{OUT}/run.log", "a") as f:
            f.write(notes[-1] + "\n")

    if not KEY:
        note("STOP: secret ODDS_API_KEY_20K is not set"); save("no key"); return 1
    status, _, h = get("/sports")  # free call, returns the balance
    left = int(float(h.get("x-requests-remaining", -1))) if status == 200 else -1
    done = {}
    if os.path.exists(GAMES):
        with open(GAMES) as f:
            done = {r["event_id"]: r for r in csv.DictReader(f)}
    spent = sum(int(r["credits"] or 0) for r in done.values())
    note(f"balance check HTTP {status}, remaining {left}; {len(done)} games already saved, {spent} credits on them")
    if status != 200 or left < min(12500, CAP - spent):
        note("STOP: balance too low for the full pull, nothing bought"); save("stopped before buying"); return 1

    day, n, fails = FIRST, 0, 0
    while day <= LAST:
        start = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
        status, js, h = get(f"/historical/sports/{SPORT}/events", date=iso(start))
        spent += int(h.get("x-requests-last", 0) or 0)
        if status != 200:
            note(f"{day}: event list HTTP {status}"); fails += 1
            if status == 401 or fails >= 5:
                break
            day += timedelta(1); continue
        for e in js["data"]:
            tip = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
            if not start <= tip < start + timedelta(1) or e["id"] in done:
                continue
            if spent + 10 > CAP:
                note(f"STOP: {CAP} credit cap reached"); save("cap"); return 1
            status, js2, h = get(f"/historical/sports/{SPORT}/events/{e['id']}/odds",
                                 date=iso(tip - timedelta(minutes=60)), markets="player_points",
                                 bookmakers=BOOKS, oddsFormat="american", dateFormat="iso")
            cost = int(h.get("x-requests-last", 0) or 0)
            spent += cost
            base = {"event_id": e["id"], "commence_utc": e["commence_time"], "home": e["home_team"], "away": e["away_team"]}
            if status != 200:
                note(f"{day} {e['id']}: odds HTTP {status}"); fails += 1
                if status == 401 or fails >= 20:
                    save("errors"); return 1
                continue
            snap = js2.get("timestamp", "")
            rows = {}
            for b in (js2.get("data") or {}).get("bookmakers", []):
                for m in b.get("markets", []):
                    for o in m.get("outcomes", []):
                        k = (b["key"], o.get("description"), o.get("point"))
                        r = rows.setdefault(k, {**base, "snapshot_utc": snap, "book": k[0], "player": k[1], "line": k[2],
                                                "book_updated_utc": m.get("last_update", "")})
                        r["over_price" if o.get("name") == "Over" else "under_price"] = o.get("price")
            add(LINES, LINE_F, rows.values())
            add(GAMES, GAME_F, [{**base, "snapshot_utc": snap, "status": "ok" if rows else "empty",
                                 "rows": len(rows), "credits": cost}])
            done[e["id"]] = base
            n += 1
            if n % 100 == 0:
                note(f"{n} games this run, {spent} credits, {h.get('x-requests-remaining')} left, at {day}")
                save(f"{n} games")
            time.sleep(0.1)
        day += timedelta(1)
    note(f"FINISHED: {len(done)} games saved, {spent} credits counted, {fails} failed calls")
    save("finished")
    return 0


if __name__ == "__main__":
    sys.exit(main())
