"""Read-only check of what PropLine actually returns, before Dime switches to it.

Writes data/propline_probe.json: which books and markets exist for NBA and college basketball, and whether
FanDuel / DraftKings carry the ids needed for bet-slip links. The key is sent as a header and never written.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE = "https://api.prop-line.com/v1"
MARKETS = "h2h,spreads,totals,player_points,player_rebounds,player_assists,player_threes"
SPORTS = {"basketball_nba": 4, "basketball_ncaab": 10}      # events sampled per sport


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

    report: dict = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sports": {}}
    for sport, sample in SPORTS.items():
        out = report["sports"][sport] = {}
        code, cov = get("/coverage/markets", sport=sport, days=7)
        out["coverage_http"], out["coverage"] = code, cov
        code, events = get(f"/sports/{sport}/events")
        out["events_http"] = code
        events = sorted(events, key=lambda e: e.get("commence_time") or "") if isinstance(events, list) else []
        out["events"] = [{k: e.get(k) for k in ("id", "commence_time", "home_team", "away_team")} for e in events]
        code, bulk = get(f"/sports/{sport}/odds", markets="h2h,spreads,totals")
        out["bulk_http"] = code
        out["bulk_books"] = dict(Counter(b.get("key") for e in (bulk if isinstance(bulk, list) else []) for b in e.get("bookmakers") or []))

        counts, line_types, ids, samples = Counter(), Counter(), {}, {}
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        upcoming = [e for e in events if (e.get("commence_time") or "") > now][:sample]
        out["sampled"] = len(upcoming)
        for ev in upcoming:
            code, body = get(f"/sports/{sport}/events/{ev['id']}/odds", markets=MARKETS, oddsFormat="american",
                             includeBookIds="true", includeLinks="true")
            if code != 200 or not isinstance(body, dict):
                out.setdefault("odds_errors", []).append({"id": ev["id"], "http": code})
                continue
            for bk in body.get("bookmakers") or []:
                name = bk.get("key")
                for m in bk.get("markets") or []:
                    counts[f"{name}|{m.get('key')}"] += 1
                    line_types[f"{name}|{m.get('key')}|{m.get('line_type')}"] += 1
                    if name in ("fanduel", "draftkings"):
                        k = f"{name}|{m.get('key')}"
                        outs = m.get("outcomes") or []
                        have = ids.setdefault(k, [0, 0])
                        have[0] += sum(bool(o.get("book_outcome_id")) for o in outs)
                        have[1] += len(outs)
                        samples.setdefault(k, {"market": {x: y for x, y in m.items() if x != "outcomes"}, "outcomes": outs[:2],
                                               "book_event_id": bk.get("book_event_id"), "link": bk.get("link")})
            if "best_line" not in out:
                code, bl = get(f"/sports/{sport}/events/{ev['id']}/best-line", markets="player_points",
                               bookmakers="fanduel,draftkings", includeLinks="true")
                out["best_line"] = {"http": code, "lines": (bl or {}).get("lines", [])[:2] if isinstance(bl, dict) else bl}
        out["market_events"], out["line_types"], out["ids"], out["samples"] = dict(counts), dict(line_types), ids, samples

    report["quota"] = quota
    Path("data").mkdir(exist_ok=True)
    Path("data/propline_probe.json").write_text(json.dumps(report, indent=1) + "\n")
    for sport, out in report["sports"].items():
        print(sport, "events:", len(out["events"]), "sampled:", out["sampled"], "books:", sorted({k.split("|")[0] for k in out["market_events"]}))
    print("quota:", quota)
    return 0


if __name__ == "__main__":
    sys.exit(main())
