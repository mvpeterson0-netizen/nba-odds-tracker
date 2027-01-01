"""Send today's and tomorrow's tip times to the accounts database, which uses them to lock picks at tip.

Run: `python -m nba_tracker.accounts` (after both data pulls). Needs DIME_SYNC_KEY, a key that can only write Dime's game times
(supabase/001_dime_accounts.sql); without it this does nothing. Only game ids, the sport and start times are sent.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import requests

URL = "https://hewbbugkbycdkazlwspq.supabase.co/rest/v1/rpc/dime_sync_games"
PUBLIC_KEY = "sb_publishable_a_CTgL6PKT4kcUCc6CyJwg_AihMMe3G"     # public by design (also in site/account.js)
SOURCES = [("nba", "latest"), ("cbb", "cbb/latest")]
FILES = ["games_today.json", "games_tomorrow.json"]


def game_rows(data: Path) -> list[dict]:
    out: dict[str, dict] = {}
    for sport, folder in SOURCES:
        for name in FILES:
            try:
                rows = json.loads((data / folder / name).read_text(encoding="utf-8"))["rows"]
            except (OSError, ValueError, KeyError):
                continue
            for g in rows:
                if g.get("game_id") and g.get("start_utc"):
                    out[str(g["game_id"])] = {"game_id": str(g["game_id"]), "sport": sport, "start_at": g["start_utc"]}
    return list(out.values())


def main(data: Path = Path("data")) -> int:
    key = os.environ.get("DIME_SYNC_KEY", "").strip()
    if not key:
        print("tip times: skipped (no DIME_SYNC_KEY)")
        return 0
    rows = game_rows(data)
    if not rows:
        print("tip times: no games")
        return 0
    for attempt in (1, 2):
        try:
            r = requests.post(URL, headers={"apikey": PUBLIC_KEY}, json={"p_key": key, "p_rows": rows}, timeout=30)
        except requests.RequestException as e:
            problem = type(e).__name__
        else:
            if r.ok:
                print(f"tip times: {len(rows)} games sent, {r.text.strip()} new or changed")
                return 0
            problem = f"HTTP {r.status_code}"           # the body is left out: it could repeat the request
            if r.status_code < 500:
                break
    print(f"::warning::Tip times were not sent ({problem}); new games can't take picks until this works.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
