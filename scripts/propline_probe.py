"""Read-only check of what PropLine actually returns, before Dime switches to it.

Writes data/propline_probe.json: which books and markets exist for NBA and college basketball, and whether
FanDuel / DraftKings carry the ids needed for bet-slip links. The key is sent as a header and never written.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE = "https://api.prop-line.com/v1"


def main() -> int:
    key = os.environ.get("PROPLINE_API_KEY", "").strip()
    if not key:
        print("PROPLINE_API_KEY is not set. Add it under Settings > Secrets and variables > Actions.")
        return 1
    s = requests.Session()
    s.headers.update({"X-API-Key": key, "Accept-Encoding": "gzip"})
    quota: dict = {}

    def get(path, **params):
        try:
            r = s.get(BASE + path, params=params, timeout=40)
        except requests.RequestException as e:
            return 0, {"error": type(e).__name__}
        quota.update({k: v for k, v in r.headers.items() if k.lower().startswith("x-daily")})
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None

    report: dict = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    cost = report["cost"] = []

    def timed(label, path, **params):
        before = int(quota.get("x-daily-used") or 0)
        code, body = get(path, **params)
        cost.append([label, code, int(quota.get("x-daily-used") or 0) - before])
        return code, body

    timed("events_1", "/sports/basketball_nba/events")
    code, events = timed("events_2", "/sports/basketball_nba/events")
    ev = min(events, key=lambda e: e["commence_time"])
    base = f"/sports/basketball_nba/events/{ev['id']}"
    core = "player_points,player_rebounds,player_assists,player_threes"
    code, body = timed("event_odds_props", base + "/odds", markets=core, bookmakers="draftkings,fanduel",
                       includeBookIds="true", includeLinks="true")
    ids, fix = {}, {k: v for k, v in body.items() if k != "bookmakers"}
    fix["bookmakers"] = []
    for bk in body.get("bookmakers") or []:
        mains = [m for m in bk.get("markets") or [] if m.get("line_type") == "main"]
        fix["bookmakers"].append({**{k: v for k, v in bk.items() if k != "markets"}, "markets": mains[:3]})
        ids[bk["key"]] = [o["outcome_id"] for m in mains[:2] for o in m["outcomes"][:1]]
    report["sample_event_odds"] = fix
    report["parlay"] = {}
    for book, two in ids.items():
        report["parlay"][book] = timed("parlay_" + book, "/bet-links/parlay", outcome_ids=",".join(map(str, two)))
    code, bl = timed("best_line", base + "/best-line", markets="player_points", bookmakers="fanduel,draftkings", includeLinks="true")
    report["best_line_main"] = [l for l in (bl or {}).get("lines", []) if l.get("point") is not None][:1]
    timed("bulk_odds", "/sports/basketball_nba/odds", markets="h2h,spreads,totals", bookmakers="draftkings,fanduel")
    code, hist = timed("history_ncaab", "/coverage/history", sport="basketball_ncaab")
    report["ncaab_history"] = [b for b in (hist or {}).get("bookmakers", []) if b.get("key") in ("draftkings", "fanduel")]
    code, evs = timed("events_ncaab", "/sports/basketball_ncaab/events")
    report["ncaab_events"] = len(evs) if isinstance(evs, list) else evs
    report["quota"] = quota
    Path("data").mkdir(exist_ok=True)
    Path("data/propline_probe.json").write_text(json.dumps(report, indent=1) + "\n")
    print("quota:", quota)
    return 0


if __name__ == "__main__":
    sys.exit(main())
