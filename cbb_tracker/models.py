"""CBB team model versions (spec: docs/CBB_TEAM_MODEL.md).

Rules that keep every version scoreable:
  - A version's function and parameters are FROZEN once it has logged a projection. Changing the formula, a parameter or an input
    means registering a NEW version here alongside the old one, never editing the old one (tests/test_cbb_projlog.py pins them).
    That covers team matching too: v1.0 keeps the name matcher it shipped with ("match": "prefix"), faults included.
  - Every registered version is logged for every game (cbb_tracker/projlog.py), so an old version keeps collecting results while
    a new one is tried. CURRENT is only the version the Teams tab and Board display.
  - A new version is logged from the day it ships. Nothing is back-filled, so each version is scored only on games it projected
    before they started.
"""

from __future__ import annotations

from typing import Callable


def _v1(h: dict, a: dict, avg_eff: float, hca: float) -> dict | None:
    """Barttorvik adjusted ratings, average tempo, fixed home-court swing. h and a hold adjoe, adjde, adjt."""
    need = [h.get("adjoe"), h.get("adjde"), a.get("adjoe"), a.get("adjde")]
    if any(v is None for v in need) or not avg_eff:
        return None
    tempos = [t for t in (h.get("adjt"), a.get("adjt")) if t is not None]
    if len(tempos) < 2:
        return None
    poss = sum(tempos) / 2
    ph = h["adjoe"] * a["adjde"] / avg_eff * poss / 100 + hca / 2
    pa = a["adjoe"] * h["adjde"] / avg_eff * poss / 100 - hca / 2
    return {"poss": round(poss, 1), "home": round(ph, 1), "away": round(pa, 1), "margin": round(ph - pa, 1), "total": round(ph + pa, 1)}


def v1_0(h: dict, a: dict, avg_eff: float) -> dict | None:
    return _v1(h, a, avg_eff, 3.5)


def v2_0(h: dict, a: dict, avg_eff: float, ctx: dict) -> dict | None:
    """v1.0 with four corrections (docs/CBB_TEAM_MODEL.md section 3b):
      1. teams matched to ratings by an explicit alias list (torvik.match), not by name prefix alone
      2. possessions = home tempo x away tempo / league tempo, so two fast teams play faster than their average
      3. the ratings margin is stretched by 1.2: v1.0 made every mismatch too close
      4. no home-court swing at a neutral site
    ctx: {"avg_adjt": league average tempo, "neutral": True at a neutral site}"""
    need = [h.get("adjoe"), h.get("adjde"), h.get("adjt"), a.get("adjoe"), a.get("adjde"), a.get("adjt"), ctx.get("avg_adjt")]
    if any(v is None for v in need) or not avg_eff or not ctx["avg_adjt"]:
        return None
    poss = h["adjt"] * a["adjt"] / ctx["avg_adjt"]
    rh = h["adjoe"] * a["adjde"] / avg_eff * poss / 100
    ra = a["adjoe"] * h["adjde"] / avg_eff * poss / 100
    total = rh + ra
    margin = 1.2 * (rh - ra) + (0.0 if ctx.get("neutral") else 3.5)
    return {"poss": round(poss, 1), "home": round((total + margin) / 2, 1), "away": round((total - margin) / 2, 1),
            "margin": round(margin, 1), "total": round(total, 1)}


# version -> {"fn": f(home_ratings, away_ratings, league_avg_adjoe[, ctx]) -> dict | None, "ctx": True when fn takes ctx,
#             "match": the team matcher it uses, "params": the numbers it bakes in, "since": ship date}
MODELS: dict[str, dict] = {
    "1.0": {"fn": v1_0, "params": {"hca": 3.5}, "since": "2026-12-08", "match": "prefix"},
    "2.0": {"fn": v2_0, "ctx": True, "params": {"hca": 3.5, "stretch": 1.2}, "since": "2026-12-24", "match": "alias"},
}
CURRENT = "2.0"


def versions() -> list[str]:
    return sorted(MODELS, key=lambda v: tuple(int(x) for x in v.split(".")))


def fn(version: str) -> Callable:
    return MODELS[version]["fn"]


def project(version: str, h: dict, a: dict, avg_eff: float, ctx: dict) -> dict | None:
    m = MODELS[version]
    return m["fn"](h, a, avg_eff, ctx) if m.get("ctx") else m["fn"](h, a, avg_eff)
