"""One odds request per sport, and Dime's own daily request cap.

PropLine's /sports/{sport}/odds returns every game in one request, player props included, for the price of one game.
Checked 2027-01-02 against the per-game endpoint: same lines and prices (400/400, 318/318 NBA; 8/8 college), 0.6 MB
compressed per sport against a 5 GB daily allowance. Games with nothing posted are simply left out of the answer, so
the (separate) /events list is still what says which games exist.

Bulk   one sport's answer, fetched at most once per pass. With DIME_BULK_CACHE set (the workflow's data steps) it is also
       kept in that folder for a few minutes, so the scheduled pull and the line refresh of the same run share one request.
usage  requests Dime made today (UTC, like PropLine's reset), in data/refresh/usage.json. The key is shared with Stix, so
       Dime stops its optional pulls at DAILY_CAP. The NBA's graded pre-game pull is never stopped by the cap.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

DAILY_CAP = 300                        # a normal day is about 120
MAX_AGE = timedelta(minutes=5)         # a shared answer older than this is never used
USAGE = Path("data/refresh/usage.json")


# ---------- daily cap

def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def used() -> int:
    try:
        d = json.loads(USAGE.read_text(encoding="utf-8"))
        return int(d["requests"]) if d["day"] == _today() else 0
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def count(n: int = 1) -> None:
    """Record requests sent. Never raises: a full disk must not cost a line."""
    try:
        total = used() + n
        USAGE.parent.mkdir(parents=True, exist_ok=True)
        USAGE.write_text(json.dumps({"day": _today(), "requests": total, "cap": DAILY_CAP}) + "\n", encoding="utf-8")
    except OSError as e:
        log.warning("usage count failed: %s", type(e).__name__)


def allowed(remaining: int | None) -> int:
    """Requests Dime may still make today: what the key has left, or what is left of Dime's cap if that is less."""
    left = max(0, DAILY_CAP - used())
    return left if remaining is None else min(remaining, left)


# ---------- one request per sport

class Bulk:
    """`get` is props._get (or a stand-in with the same signature and answer)."""

    def __init__(self, base: str, markets: list[str], books: list[str], get: Callable):
        self.base, self.markets, self.books, self.get = base, markets, books, get
        self.events: list[dict] | None = None
        self.failed: dict[str, tuple[int, dict]] = {}        # key -> its error, so a pass asks once, not once per game
        folder = os.environ.get("DIME_BULK_CACHE")
        self.file = Path(folder) / f"{base.rsplit('/', 1)[-1]}.json" if folder else None
        self._load()

    def _load(self) -> None:
        if not self.file:
            return
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            age = datetime.now(timezone.utc) - datetime.fromisoformat(d["at"])
            if timedelta(0) <= age <= MAX_AGE and d["markets"] == self.markets and d["books"] == self.books:
                self.events = d["events"]
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _save(self) -> None:
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "markets": self.markets,
                                             "books": self.books, "events": self.events}), encoding="utf-8")
        except OSError as e:
            log.warning("shared odds not saved: %s", type(e).__name__)

    def all(self, key: str, markets: list[str]) -> tuple[int, Any, dict]:
        """(status, every game with only `markets`, headers). Headers say x-dime-shared when no request was made."""
        headers = {"x-dime-shared": "1"}
        if self.events is None:
            if key in self.failed:
                return self.failed[key][0], None, headers
            params = {"apiKey": key, "bookmakers": ",".join(self.books), "markets": ",".join(self.markets),
                      "oddsFormat": "american"}
            code, body, headers = self.get(f"{self.base}/odds", {**params, "includeBookIds": "true"})
            if code not in (200, 401, 429):       # the ids only feed the bet buttons: never lose the lines over them
                code, body, headers = self.get(f"{self.base}/odds", params)
            if code != 200 or not isinstance(body, list):
                code = code if code != 200 else 502
                self.failed[key] = (code, headers)
                return code, None, headers
            self.events = body
            self._save()
        keep = set(markets)
        return 200, [{**ev, "bookmakers": [{**bk, "markets": [m for m in bk.get("markets") or [] if m.get("key") in keep]}
                                           for bk in ev.get("bookmakers") or []]} for ev in self.events], headers

    def game(self, key: str, event_id: str, markets: list[str]) -> tuple[int, Any, dict]:
        """One game, in the per-game endpoint's shape. If the one-request call fails, the game is asked for on its own."""
        code, events, headers = self.all(key, markets)
        if code == 200:
            hit = next((e for e in events if str(e.get("id")) == str(event_id)), {"bookmakers": []})
            return 200, {**hit, "id": event_id}, headers
        if code in (401, 429):
            return code, None, headers
        return self.get(f"{self.base}/events/{event_id}/odds", {
            "apiKey": key, "bookmakers": ",".join(self.books), "markets": ",".join(markets), "oddsFormat": "american",
            "includeBookIds": "true"})
