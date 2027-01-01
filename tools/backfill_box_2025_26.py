"""2025-26 regular-season box scores from ESPN (free), using the app's own parser."""
import csv, json, subprocess, sys, time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nba_tracker.boxscores import FIELDS, parse_summary
from nba_tracker.espn import SITE, parse_scoreboard
from nba_tracker.http import get_json

OUT = Path("data/history/nba_box_2025-26")
OUT.mkdir(parents=True, exist_ok=True)
games, rows, errors = {}, [], []
day = date(2025, 10, 21)
while day <= date(2026, 4, 1):
    try:
        data, _ = get_json(f"{SITE}/scoreboard", {"dates": f"{day:%Y%m%d}"})
        for g in parse_scoreboard(data):
            if not g.get("completed"):
                continue
            g["game_date"], g["start_utc"] = day.isoformat(), g["start_utc"]
            s, _ = get_json(f"{SITE}/summary", {"event": g["game_id"]})
            r = parse_summary(s, g)
            rows.extend(r)
            games[g["game_id"]] = {"date": day.isoformat(), "start": g["start_utc"], "home": g["home"]["abbr"],
                                   "away": g["away"]["abbr"], "home_name": g["home"]["name"], "away_name": g["away"]["name"],
                                   "hs": g["home"]["score"], "as": g["away"]["score"], "final": True,
                                   "periods": g.get("period"), "rows": len(r)}
            time.sleep(0.05)
    except Exception as e:
        errors.append(f"{day}: {type(e).__name__}")
    day += timedelta(1)
(OUT / "games.json").write_text(json.dumps(games, indent=0))
with (OUT / "player_games.csv").open("w", newline="") as f:
    w = csv.DictWriter(f, FIELDS, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
(OUT / "run.log").write_text(f"{len(games)} games, {len(rows)} rows, errors: {errors}\n")
subprocess.run(["git", "add", str(OUT)], check=True)
subprocess.run(["git", "commit", "-qm", "backfill: 2025-26 box scores"], check=True)
subprocess.run(["git", "push", "-q", "origin", "HEAD"], check=True)
