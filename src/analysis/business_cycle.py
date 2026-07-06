"""Business-cycle phase detection from the KPI signal scores.

Implements an Investment-Clock style classification on two axes:

* **Growth momentum** — composite of activity, labor and leading indicators.
* **Inflation momentum** — direction/level of the price gauges.

The (growth, inflation) pair maps to one of four regimes and a clock angle,
and a separate recession-probability read is derived from curve inversion and
labor/credit stress.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.config.indicators import Category
from src.analysis.quant import KpiResult


PHASES = {
    "Recovery": {
        "blurb": "Growth accelerating, inflation still subdued. Curve steepening, "
                 "risk assets and duration both perform; front-end anchored by easy policy.",
        "favored": "Long duration into the belly, position for bull-steepening.",
        "color": "#2ecc71",
    },
    "Expansion / Overheat": {
        "blurb": "Growth strong and inflation rising. Central banks hawkish; "
                 "bear-flattening pressure as the front-end reprices higher.",
        "favored": "Underweight duration, favor short maturities / floating rate.",
        "color": "#f1c40f",
    },
    "Slowdown / Stagflation": {
        "blurb": "Growth rolling over while inflation stays hot. Difficult regime: "
                 "curve flattens/inverts as policy stays tight into weakness.",
        "favored": "Belly flatteners; wait for peak rates before adding duration.",
        "color": "#e67e22",
    },
    "Contraction / Reflation": {
        "blurb": "Growth and inflation both falling. Classic bond bull market as "
                 "policy eases; flight-to-quality supports the long end.",
        "favored": "Overweight duration, bull-steepener as cuts arrive.",
        "color": "#3498db",
    },
}


@dataclass
class CycleState:
    phase: str
    growth_score: float          # standardized, + = above trend / accelerating
    inflation_score: float       # standardized, + = hot / rising
    clock_angle: float           # degrees, 0=east, growth axis
    recession_prob: float        # 0-100 heuristic
    confidence: float            # 0-1, dispersion of contributing signals
    drivers: list[str]           # top contributing indicators
    blurb: str
    favored: str
    color: str


def _weighted_mean(pairs: list[tuple[float, float]]) -> float:
    """Weighted mean of (value, weight) pairs ignoring NaNs."""
    num = den = 0.0
    for val, w in pairs:
        if val is None or (isinstance(val, float) and math.isnan(val)):
            continue
        num += val * w
        den += w
    return num / den if den else 0.0


def _role_weight(role: str) -> float:
    return {"leading": 1.4, "coincident": 1.0, "lagging": 0.6}.get(role, 1.0)


def _freshness_multiplier(res: KpiResult, stale_days: int = 14,
                         floor: float = 0.35) -> float:
    """Recency penalty for stale indicators.

    1.0 while fresh, linearly decays after ``stale_days``, floored to avoid
    fully discarding sparse but informative series.
    """
    s = res.transformed
    if s is None or s.dropna().empty:
        return floor
    last = pd.to_datetime(s.dropna().index[-1]).tz_localize(None)
    now = pd.Timestamp.utcnow().tz_localize(None)
    age = max(0.0, float((now - last).days))
    if age <= stale_days:
        return 1.0
    decay = min(1.0, (age - stale_days) / max(1.0, stale_days))
    return float(max(floor, 1.0 - decay))


def compute_growth_score(results: dict[str, KpiResult]) -> tuple[float, list[tuple[str, float]]]:
    """Composite growth momentum from non-inflation indicators."""
    growth_cats = {Category.GROWTH, Category.LABOR, Category.LEADING,
                   Category.FINANCIAL, Category.CREDIT, Category.HOUSING}
    contribs: list[tuple[str, float]] = []
    pairs: list[tuple[float, float]] = []
    for res in results.values():
        ind = res.indicator
        if ind.inflationary or ind.category not in growth_cats:
            continue
        w = (_role_weight(ind.cycle_role)
             * getattr(ind, "weight", 1.0)
             * _freshness_multiplier(res))
        pairs.append((res.signal_score, w))
        contribs.append((ind.name, res.signal_score * w))
    score = _weighted_mean(pairs)
    contribs.sort(key=lambda x: abs(x[1]), reverse=True)
    return score, contribs


def compute_inflation_score(results: dict[str, KpiResult]) -> float:
    """Inflation pressure as a gap to the Fed's 2% objective plus acceleration.

    Distance-from-history z-scores are dominated for years by the 2021-23 spike;
    for policy-path work the relevant signal is the **level vs the 2% target**
    combined with **trend/acceleration**, which is what this returns
    (standardised so ~+1.5pp over target ≈ +1.0).
    """
    pairs: list[tuple[float, float]] = []
    for res in results.values():
        ind = res.indicator
        if not ind.inflationary:
            continue
        gap = (res.latest - 2.0) / 1.5                      # level vs 2% target
        accel = res.chg_6m if not math.isnan(res.chg_6m) else 0.0
        accel = max(-2.0, min(2.0, accel))                  # 6m change in the rate (pp)
        blended = 0.7 * gap + 0.3 * accel
        w = (_role_weight(ind.cycle_role)
             * getattr(ind, "weight", 1.0)
             * _freshness_multiplier(res))
        pairs.append((blended, w))
    return _weighted_mean(pairs)


def _classify_phase(growth: float, inflation: float) -> str:
    g_up = growth >= 0
    i_up = inflation >= 0
    if g_up and not i_up:
        return "Recovery"
    if g_up and i_up:
        return "Expansion / Overheat"
    if not g_up and i_up:
        return "Slowdown / Stagflation"
    return "Contraction / Reflation"


def _recession_probability(results: dict[str, KpiResult], growth: float) -> float:
    """Heuristic recession odds from curve inversion, claims, credit, growth."""
    score = 0.0
    # Yield curve (T10Y3M) inversion — dominant signal.
    curve = results.get("T10Y3M")
    if curve is not None:
        val = curve.latest
        if val < 0:
            score += min(40.0, 40.0 * min(1.0, abs(val) / 1.0))
        elif val < 0.5:
            score += 12.0
    # Jobless claims rising.
    claims = results.get("ICSA")
    if claims is not None and claims.trend == "rising":
        score += 15.0
    # HY credit spreads elevated.
    hy = results.get("BAMLH0A0HYM2")
    if hy is not None and hy.zscore > 1.0:
        score += 12.0
    # Broad growth weakness.
    if growth < -0.5:
        score += 20.0
    elif growth < 0:
        score += 8.0
    return float(max(0.0, min(100.0, score)))


def detect_cycle(results: dict[str, KpiResult]) -> CycleState:
    """Produce the current :class:`CycleState` from analysed KPIs."""
    growth, contribs = compute_growth_score(results)
    inflation = compute_inflation_score(results)
    phase = _classify_phase(growth, inflation)

    angle = math.degrees(math.atan2(inflation, growth)) % 360
    recession = _recession_probability(results, growth)

    # Confidence: agreement of growth contributors (lower dispersion = higher).
    vals = [c for _, c in contribs]
    if len(vals) >= 3:
        disp = np.std(vals) / (abs(np.mean(vals)) + 1.0)
        confidence = float(max(0.1, min(1.0, 1.0 / (1.0 + disp))))
    else:
        confidence = 0.3

    drivers = [name for name, _ in contribs[:4]]
    meta = PHASES[phase]

    return CycleState(
        phase=phase,
        growth_score=float(growth),
        inflation_score=float(inflation),
        clock_angle=float(angle),
        recession_prob=recession,
        confidence=confidence,
        drivers=drivers,
        blurb=meta["blurb"],
        favored=meta["favored"],
        color=meta["color"],
    )
