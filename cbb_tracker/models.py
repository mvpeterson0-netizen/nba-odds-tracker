"""CBB team model versions (spec: docs/CBB_TEAM_MODEL.md).

Rules that keep every version scoreable:
  - A version's function and parameters are FROZEN once it has logged a projection. Changing the formula, a parameter or an input
    means registering a NEW version here alongside the old one, never editing the old one (tests/test_cbb_projlog.py pins v1.0).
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


# version -> {"fn": f(home_ratings, away_ratings, league_avg_adjoe) -> dict | None, "params": the numbers it bakes in, "since": ship date}
MODELS: dict[str, dict] = {
    "1.0": {"fn": v1_0, "params": {"hca": 3.5}, "since": "2026-12-08"},
}
CURRENT = "1.0"


def versions() -> list[str]:
    return sorted(MODELS, key=lambda v: tuple(int(x) for x in v.split(".")))


def fn(version: str) -> Callable:
    return MODELS[version]["fn"]
