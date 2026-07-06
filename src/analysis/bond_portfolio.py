"""US Treasury duration-bucket portfolio recommender.

Turns the cycle read (Zeberg phase, recession odds), the bond outlook and the
current yield curve into a concrete allocation across three duration buckets:

* **Short** 3–10y
* **Medium** 10–20y
* **Long** 20y+

The recommendation is driven by a transparent factor model — every input's
contribution to the duration tilt is exposed so the reasoning is auditable, and
the highest-weight KPIs surface directly in the UI.

All figures are heuristic/illustrative and not investment advice.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from src.analysis.business_cycle import CycleState
from src.analysis.bond_outlook import BondOutlook
from src.analysis.zeberg import ZebergState
from src.config.indicators import YIELD_CURVE


@dataclass(frozen=True)
class Bucket:
    key: str
    label: str
    maturity: str
    approx_duration: float      # years, rough effective duration
    rep_maturity: float         # representative point on the curve (years)
    proxy: str                  # example ETF proxies
    yield_ids: tuple[str, ...]  # FRED series to average for a representative yield


BUCKETS: list[Bucket] = [
    Bucket("short", "Short", "3–10y", 6.0, 7.0, "IEI / IEF", ("DGS5", "DGS7", "DGS10")),
    Bucket("medium", "Medium", "10–20y", 11.0, 15.0, "TLH", ("DGS10", "DGS20")),
    Bucket("long", "Long", "20y+", 18.0, 25.0, "TLT / EDV", ("DGS20", "DGS30")),
]


@dataclass
class Factor:
    name: str            # human label
    kpi: str             # underlying KPI/signal
    reading: str         # current value, formatted
    contribution: float  # signed tilt units (+ = favor long duration)
    note: str            # one-line interpretation


@dataclass
class BucketRec:
    bucket: Bucket
    weight: float               # 0-1
    rep_yield: float            # % representative yield
    carry: float                # % annual carry (yield income)
    rolldown: float             # % annual roll-down return
    est_return_12m: float       # % illustrative 12m total return
    amount: float               # currency allocation
    rationale: list[str] = field(default_factory=list)


@dataclass
class PortfolioRecommendation:
    buckets: list[BucketRec]
    duration_tilt: float        # -1 (defensive/short) .. +1 (max long)
    curve_expectation: str
    curve_note: str
    factors: list[Factor]       # sorted by |contribution|, descending
    summary: str
    risk_posture: str


@dataclass
class PortfolioRisk:
    duration: float                 # portfolio modified duration (years)
    convexity: float                # portfolio convexity (years^2)
    dv01: float                     # $ change per 1bp parallel shift
    dv01_per_million: float         # $ DV01 per $1mm notional
    krd: dict[str, float]           # $ DV01 contribution per bucket key-rate
    var95_1y: float                 # $ 1-year 95% Value-at-Risk
    es95_1y: float                  # $ 1-year 95% Expected Shortfall
    yield_vol_pp: float             # annualised yield vol assumed (pp)
    capital: float


def compute_risk(recs: list[BucketRec], capital: float,
                 yield_vol_pp: float = 1.0) -> PortfolioRisk:
    """Duration/convexity/DV01/key-rate/VaR for the recommended allocation.

    ``yield_vol_pp`` is the annualised standard deviation of yield changes in
    percentage points (estimated from the 10Y history, default 1.0pp).
    """
    dur = sum(b.weight * b.bucket.approx_duration for b in recs)
    conv = sum(b.weight * (b.bucket.approx_duration ** 2) for b in recs)
    dv01 = capital * dur * 1e-4
    dv01_mm = 1_000_000 * dur * 1e-4
    krd = {b.bucket.key: b.amount * b.bucket.approx_duration * 1e-4 for b in recs}

    # 1-year VaR from a normal parallel-shift assumption.
    sigma_price = dur * (yield_vol_pp / 100.0)     # fractional 1y price std
    var95 = 1.645 * sigma_price * capital
    es95 = 2.063 * sigma_price * capital
    return PortfolioRisk(
        duration=dur, convexity=conv, dv01=dv01, dv01_per_million=dv01_mm,
        krd=krd, var95_1y=var95, es95_1y=es95,
        yield_vol_pp=yield_vol_pp, capital=capital,
    )


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _rep_yield(bucket: Bucket, yields_latest: dict[str, float]) -> float:
    vals = [yields_latest.get(sid) for sid in bucket.yield_ids]
    vals = [v for v in vals if v is not None and not (isinstance(v, float) and np.isnan(v))]
    return float(np.mean(vals)) if vals else float("nan")


def _clamp(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _interp_weights(tilt: float) -> dict[str, float]:
    """Map a duration tilt in [-1, 1] to bucket weights.

    Anchors: tilt −1 = defensive (short-heavy), 0 = balanced, +1 = long-heavy.
    """
    tilt = _clamp(tilt)
    if tilt >= 0:
        a = tilt
        short = 0.45 + (0.15 - 0.45) * a
        medium = 0.35 + (0.30 - 0.35) * a
        long = 0.20 + (0.55 - 0.20) * a
    else:
        a = -tilt
        short = 0.45 + (0.70 - 0.45) * a
        medium = 0.35 + (0.22 - 0.35) * a
        long = 0.20 + (0.08 - 0.20) * a
    total = short + medium + long
    return {"short": short / total, "medium": medium / total, "long": long / total}


_RISK_SCALE = {"Defensive": 0.6, "Neutral": 1.0, "Aggressive": 1.4}


def _build_factors(cycle: CycleState, z: ZebergState | None,
                   outlook: BondOutlook, yields_latest: dict[str, float]) -> list[Factor]:
    """Assemble the signed factor contributions to the duration tilt."""
    factors: list[Factor] = []

    # 1) Recession probability (dominant driver).
    rec = z.recession_prob if z is not None else cycle.recession_prob
    c = (rec / 100.0 - 0.5) * 0.9
    factors.append(Factor(
        "Recession probability", "Zeberg recession odds", f"{rec:.0f}%", c,
        "Higher odds → falling yields ahead → extend duration." if c > 0
        else "Low odds → limited duration upside; favor carry at the short end."))

    # 2) Cycle phase.
    phase = z.phase if z is not None else cycle.phase
    phase_map = {"Expansion": -0.30, "Slowdown": 0.20, "Contraction": 0.45,
                 "Recovery": -0.25}
    c = phase_map.get(phase, 0.0)
    factors.append(Factor(
        "Cycle phase", "Zeberg business-cycle phase", phase, c,
        {"Expansion": "Growth above trend — duration vulnerable, favor short.",
         "Slowdown": "Leading indicators rolling over — begin extending duration.",
         "Contraction": "Recession underway — long duration is the core position.",
         "Recovery": "Cycle bottoming — trim duration, growth/inflation rebuild."}.get(phase, "")))

    if z is not None:
        # 3) Leading composite.
        c = _clamp(-z.leading * 0.20, -0.3, 0.3)
        factors.append(Factor(
            "Leading composite (LEI)", "Zeberg leading index", f"{z.leading:+.2f}σ", c,
            "Leading below equilibrium favors duration." if c > 0
            else "Leading above equilibrium argues against heavy duration."))
        # 4) Coincident composite.
        c = _clamp(-z.coincident * 0.15, -0.25, 0.25)
        factors.append(Factor(
            "Coincident composite (COI)", "Zeberg coincident index", f"{z.coincident:+.2f}σ", c,
            "Real activity below equilibrium supports long bonds." if c > 0
            else "Real activity holding up — less duration urgency."))

    # 5) Long-end yield outlook.
    c = -outlook.long.score * 0.30
    factors.append(Factor(
        "Long-end yield outlook", "Bond outlook (long end)",
        f"{outlook.long.bias}", c,
        "Model expects lower long yields → duration rewarded." if c > 0
        else "Model expects higher long yields → duration penalized."))

    # 6) Yield curve slope (10Y-3M).
    slope = yields_latest.get("_T10Y3M")
    if slope is not None and not np.isnan(slope):
        c = _clamp(-slope * 0.15, -0.25, 0.25)
        factors.append(Factor(
            "Yield curve 10Y-3M", "Curve slope", f"{slope:+.2f}pp", c,
            "Inverted curve → market prices cuts → lock in yield via duration." if slope < 0
            else "Positively-sloped curve → roll-down favors the belly, less need to extend."))

    # 7) Absolute 10Y yield level (value/carry).
    dgs10 = yields_latest.get("DGS10")
    if dgs10 is not None and not np.isnan(dgs10):
        c = _clamp((dgs10 - 3.75) / 3.0 * 0.18, -0.18, 0.18)
        factors.append(Factor(
            "10Y yield level", "10Y Treasury yield", f"{dgs10:.2f}%", c,
            "Elevated absolute yields make locking in duration attractive." if c > 0
            else "Low absolute yields offer little compensation for duration risk."))

    # 8) Inflation momentum (lagging, hits the long end).
    infl = cycle.inflation_score
    c = _clamp(-infl * 0.15, -0.2, 0.2)
    factors.append(Factor(
        "Inflation momentum", "Inflation composite (lagging)", f"{infl:+.2f}σ", c,
        "Cooling inflation supports the long end." if c > 0
        else "Hot/rising inflation is a headwind for long duration."))

    factors.sort(key=lambda f: abs(f.contribution), reverse=True)
    return factors


def _bucket_rationale(bucket: Bucket, tilt: float, phase: str,
                      rep_yield: float, is_top: bool) -> list[str]:
    r: list[str] = []
    if bucket.key == "short":
        if tilt < -0.1:
            r.append("Overweight: shorter duration limits price risk if yields back up, "
                     "while capturing high front-end carry.")
        elif tilt > 0.3:
            r.append("Underweight: the short bucket gives up most of the price upside if "
                     "yields fall in a downturn.")
        else:
            r.append("Core holding: dependable carry with moderate rate sensitivity.")
        r.append(f"Low effective duration (~{bucket.approx_duration:.0f}y) — the defensive anchor of the sleeve.")
    elif bucket.key == "medium":
        r.append("The belly balances carry and convexity; benefits from curve roll-down and "
                 "captures much of a bull move with less volatility than the long end.")
        if tilt > 0.2:
            r.append("Raised as the cycle turns down — a lower-volatility way to add duration.")
    else:  # long
        if tilt > 0.2:
            r.append(f"Overweight: highest duration (~{bucket.approx_duration:.0f}y) delivers the "
                     "largest price gains as yields fall in a growth scare / easing cycle.")
        elif tilt < -0.1:
            r.append("Underweight: the long end is most exposed to rising term premium, "
                     "inflation surprises and supply — avoid heavy exposure in expansion.")
        else:
            r.append("Tactical sleeve: powerful convexity, but size it to the cycle signal.")
    if not np.isnan(rep_yield):
        r.append(f"Representative yield ≈ {rep_yield:.2f}%. Proxies: {bucket.proxy}.")
    return r


def _curve_points(yields_latest: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for yp in YIELD_CURVE:
        v = yields_latest.get(yp.series_id)
        if v is not None and not (isinstance(v, float) and np.isnan(v)):
            xs.append(yp.maturity_years)
            ys.append(v)
    order = np.argsort(xs)
    return np.array(xs)[order], np.array(ys)[order]


def _return_components(bucket: Bucket, outlook: BondOutlook,
                       yields_latest: dict[str, float]) -> tuple[float, float, float]:
    """Return (carry, rolldown, total) 12m estimates from the live curve.

    * **Carry** = yield income at the representative tenor.
    * **Roll-down** = price gain from the bond ageing 1y down a sloped curve,
      ≈ duration × (y(m) − y(m−1)).
    * **Expected price move** = −duration × expected Δyield (from the outlook).
    """
    xs, ys = _curve_points(yields_latest)
    if len(xs) < 2:
        return float("nan"), float("nan"), float("nan")
    m = bucket.rep_maturity
    y_m = float(np.interp(m, xs, ys))
    y_m1 = float(np.interp(max(xs.min(), m - 1.0), xs, ys))
    carry = y_m
    rolldown = bucket.approx_duration * (y_m - y_m1)
    dy = (outlook.short.score * 0.30 if bucket.key == "short"
          else outlook.long.score * 0.35)
    price_move = -bucket.approx_duration * dy
    total = carry + rolldown + price_move
    return carry, rolldown, total


def build_recommendation(cycle: CycleState, zeberg: ZebergState | None,
                         outlook: BondOutlook, yields_latest: dict[str, float],
                         capital: float = 100_000.0,
                         risk_posture: str = "Neutral") -> PortfolioRecommendation:
    """Produce the full duration-bucket allocation and reasoning."""
    factors = _build_factors(cycle, zeberg, outlook, yields_latest)
    raw_tilt = sum(f.contribution for f in factors)
    tilt = _clamp(raw_tilt * _RISK_SCALE.get(risk_posture, 1.0))

    weights = _interp_weights(tilt)
    phase = zeberg.phase if zeberg is not None else cycle.phase

    recs: list[BucketRec] = []
    top_key = max(weights, key=weights.get)
    for bucket in BUCKETS:
        w = weights[bucket.key]
        ry = _rep_yield(bucket, yields_latest)
        carry, rolldown, total = _return_components(bucket, outlook, yields_latest)
        recs.append(BucketRec(
            bucket=bucket,
            weight=w,
            rep_yield=ry,
            carry=carry,
            rolldown=rolldown,
            est_return_12m=total,
            amount=capital * w,
            rationale=_bucket_rationale(bucket, tilt, phase, ry, bucket.key == top_key),
        ))

    stance = ("long-duration / risk-off" if tilt > 0.25 else
              "short-duration / defensive" if tilt < -0.25 else "balanced")
    summary = (
        f"With the cycle in **{phase}** and a duration tilt of **{tilt:+.2f}** "
        f"({stance}), the model recommends "
        f"**{weights['short']*100:.0f}% short / {weights['medium']*100:.0f}% medium / "
        f"{weights['long']*100:.0f}% long**. {outlook.summary}"
    )

    return PortfolioRecommendation(
        buckets=recs,
        duration_tilt=tilt,
        curve_expectation=outlook.curve_bias,
        curve_note=outlook.curve_note,
        factors=factors,
        summary=summary,
        risk_posture=risk_posture,
    )
