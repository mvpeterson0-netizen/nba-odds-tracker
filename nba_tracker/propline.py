"""Turns PropLine odds responses into the shape the rest of Dime reads.

PropLine follows The Odds API's response format with two differences that matter here:
  - A player or game can carry extra rows (alternate ladders, "20+" milestones, team totals, period markets).
    Only full-game main lines are kept.
  - There are no per-outcome bet-slip links. They are built from the book ids (includeBookIds=true), in the same
    format PropLine's own paid best-line endpoint returns (checked 2026-12-24).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from .names import clean_player

BASE = "https://api.prop-line.com/v1/sports"


def slip_link(book: str, outcome: dict) -> str | None:
    """Single-bet slip link for DraftKings or FanDuel, or None when the ids needed aren't there."""
    oid = str(outcome.get("book_outcome_id") or "")
    if book == "draftkings" and oid:
        return "https://sportsbook.draftkings.com/?outcomes=" + quote(oid, safe="")
    if book == "fanduel":
        market, selection = str(outcome.get("book_market_id") or ""), oid.rpartition(":")[2]
        if market and selection.isdigit():
            return f"https://sportsbook.fanduel.com/addToBetslip?marketId={market}&selectionId={selection}"
    return None


def _main_line(m: dict) -> bool:
    return (m.get("line_type") in (None, "main") and not m.get("team") and not m.get("period")
            and not m.get("suspended_at"))


def _event(ev: dict) -> dict:
    start = str(ev.get("commence_time") or "")
    if start.endswith("+00:00"):                      # start times are compared as text elsewhere
        ev = {**ev, "commence_time": start[:-6] + "Z"}
    if "bookmakers" not in ev:
        return ev
    books = []
    for bk in ev.get("bookmakers") or []:
        markets = []
        for m in bk.get("markets") or []:
            if not _main_line(m):
                continue
            outs = []
            for o in m.get("outcomes") or []:
                if o.get("price") is None:
                    continue
                if o.get("description"):          # the player's name on prop markets
                    o = {**o, "description": clean_player(o["description"])}
                link = o.get("link") or slip_link(bk.get("key"), o)
                outs.append({**o, "link": link} if link else o)
            if outs:
                markets.append({**m, "outcomes": outs})
        books.append({**bk, "markets": markets})
    return {**ev, "bookmakers": books}


def normalize(body: Any) -> Any:
    """One event, a list of events, or anything else (errors) passed through."""
    if isinstance(body, list):
        return [_event(e) if isinstance(e, dict) else e for e in body]
    return _event(body) if isinstance(body, dict) else body
