"""Bond & yield outlook engine.

Translates the business-cycle state and KPI signals into directional views for
the **short end** (policy-anchored, ~2Y) and the **long end** (growth + inflation
+ term premium, ~10Y/30Y), plus an expected curve-shape shift. Every view ships
with a rationale so a trader can audit the logic.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.analysis.business_cycle import CycleState
from src.analysis.quant import KpiResult
from src.analysis.zeberg import ZebergState


@dataclass
class SegmentView:
    segment: str            # "Short end (≤2Y)" / "Long end (10Y+)"
    bias: str               # "Lower yields", "Higher yields", "Range-bound"
    conviction: str         # "Low" / "Moderate" / "High"
    score: float            # signed drift score, + = higher yields
    rationale: list[str]


@dataclass
class BondOutlook:
    short: SegmentView
    long: SegmentView
    curve_bias: str         # "Bull steepener" etc.
    curve_note: str
    summary: str


def _conviction(score: float) -> str:
    a = abs(score)
    if a >= 1.2:
        return "High"
    if a >= 0.5:
        return "Moderate"
    return "Low"


def _bias_label(score: float) -> str:
    if score >= 0.4:
        return "Higher yields"
    if score <= -0.4:
        return "Lower yields"
    return "Range-bound"


def _short_end_view(cycle: CycleState, results: dict[str, KpiResult]) -> SegmentView:
    """Front-end is dominated by the policy path: inflation + labor + policy."""
    rationale: list[str] = []
    score = 0.0

    # Inflation pressure pushes policy (and the front-end) higher.
    infl = cycle.inflation_score
    score += 0.6 * infl
    if infl > 0.3:
        rationale.append(f"Inflation composite hot ({infl:+.1f}σ) → policy stays restrictive, front-end pinned up.")
    elif infl < -0.3:
        rationale.append(f"Inflation cooling ({infl:+.1f}σ) → opens the door to cuts, front-end drifts lower.")

    # Fed funds level vs history: very high stance implies asymmetric cuts ahead.
    ff = results.get("FEDFUNDS")
    if ff is not None and not np.isnan(ff.zscore):
        if ff.zscore > 1.0:
            score -= 0.4
            rationale.append(f"Fed funds elevated ({ff.latest:.2f}%, {ff.zscore:+.1f}σ) → limited room to hike, cuts more likely.")
        elif ff.zscore < -0.5:
            score += 0.2
            rationale.append(f"Policy accommodative ({ff.latest:.2f}%) → normalisation risk skews front-end up.")

    # Labor: rising unemployment / claims argues for cuts.
    unrate = results.get("UNRATE")
    if unrate is not None and unrate.trend == "rising":
        score -= 0.4
        rationale.append("Unemployment rising → labor softening pulls the front-end lower.")
    claims = results.get("ICSA")
    if claims is not None and claims.trend == "rising":
        score -= 0.2
        rationale.append("Jobless claims trending up → reinforces easing bias.")

    # Recession odds cap the front-end.
    if cycle.recession_prob >= 45:
        score -= 0.5
        rationale.append(f"Recession probability elevated ({cycle.recession_prob:.0f}%) → market prices aggressive cuts.")

    if not rationale:
        rationale.append("Signals balanced; front-end likely range-bound around current policy.")

    return SegmentView("Short end (≤2Y)", _bias_label(score), _conviction(score), score, rationale)


def _long_end_view(cycle: CycleState, results: dict[str, KpiResult]) -> SegmentView:
    """Long end reflects growth, inflation expectations and term premium."""
    rationale: list[str] = []
    score = 0.0

    # Growth momentum lifts real yields.
    g = cycle.growth_score
    score += 0.5 * g
    if g > 0.3:
        rationale.append(f"Growth accelerating ({g:+.1f}σ) → real yields biased higher.")
    elif g < -0.3:
        rationale.append(f"Growth decelerating ({g:+.1f}σ) → duration bid, long yields lower.")

    # Inflation expectations via breakevens.
    be = results.get("T10YIE")
    if be is not None:
        if be.trend == "rising":
            score += 0.4
            rationale.append(f"10Y breakevens rising ({be.latest:.2f}%) → inflation premium lifts nominal yields.")
        elif be.trend == "falling":
            score -= 0.3
            rationale.append(f"10Y breakevens easing ({be.latest:.2f}%) → disinflation supports duration.")

    # Money/liquidity and Fed balance sheet affect term premium.
    m2 = results.get("M2SL")
    if m2 is not None and m2.trend == "falling":
        score -= 0.2
        rationale.append("M2 contracting → disinflationary, supportive for long bonds.")

    # Flight-to-quality in stress regimes.
    if cycle.recession_prob >= 45 or cycle.phase == "Contraction / Reflation":
        score -= 0.4
        rationale.append("Late/contraction regime → flight-to-quality anchors the long end.")

    # Credit stress widens then compresses long yields via risk-off.
    hy = results.get("BAMLH0A0HYM2")
    if hy is not None and hy.zscore > 1.0:
        score -= 0.2
        rationale.append("High-yield spreads stressed → risk-off bid for Treasuries.")

    if not rationale:
        rationale.append("Growth and inflation forces offsetting; long end likely range-bound.")

    return SegmentView("Long end (10Y+)", _bias_label(score), _conviction(score), score, rationale)


def _curve_shape(short: SegmentView, long: SegmentView,
                 results: dict[str, KpiResult]) -> tuple[str, str]:
    """Infer expected curve shape shift from the two segment drifts."""
    ds, dl = short.score, long.score
    # Steepening if long rises more than short (or short falls more than long).
    diff = dl - ds

    if diff > 0.4:
        shape = "Bear steepener" if (ds + dl) > 0 else "Bull steepener"
    elif diff < -0.4:
        shape = "Bear flattener" if (ds + dl) > 0 else "Bull flattener"
    else:
        shape = "Parallel / neutral"

    spread = results.get("T10Y3M")
    spread_txt = ""
    if spread is not None:
        state = "inverted" if spread.latest < 0 else "positive"
        spread_txt = (f" Observed 10Y-3M slope {spread.latest:+.2f}pp ({state})"
                      f", trend {spread.trend}.")

    notes = {
        "Bull steepener": "Front-end falls faster than the long end — the classic pre-easing / early-recovery move.",
        "Bear steepener": "Long end sells off faster than the front — reflation / rising term-premium dynamic.",
        "Bull flattener": "Long end rallies harder than the front — growth-fear, duration-grab dynamic.",
        "Bear flattener": "Front-end sells off faster — hawkish repricing into a resilient economy.",
        "Parallel / neutral": "No strong relative-value tilt between wings; trade the level, not the slope.",
    }
    return shape, notes[shape] + spread_txt


def _apply_zeberg(short: SegmentView, long: SegmentView,
                  z: ZebergState) -> None:
    """Overlay the Zeberg sequencing signals onto the segment views in place.

    The framework's core bond implication: as leading indicators roll over
    (Iceberg) duration becomes attractive; once coincident data confirm
    (Sinking / RISK_OFF) the long end is the core position.
    """
    if z.iceberg_event:
        long.score -= 0.4
        long.rationale.append(
            f"🧊 Iceberg event — leading composite {z.leading:+.2f} below equilibrium and "
            "falling: momentum has turned, start extending duration.")
        short.score -= 0.2
        short.rationale.append(
            "🧊 Iceberg event — market begins to look past the last hikes toward cuts, "
            "front-end capped.")
    if z.sinking_event:
        long.score -= 0.5
        long.rationale.append(
            f"🚢 Sinking event — coincident composite {z.coincident:+.2f} below equilibrium: "
            "contraction underway, flight-to-quality bid for the long end.")
        short.score -= 0.6
        short.rationale.append(
            "🚢 Sinking event — recession forces aggressive easing; front-end repriced sharply lower.")
    if z.market_state == "RISK_OFF" and not (z.iceberg_event or z.sinking_event):
        long.score -= 0.2
        long.rationale.append("Zeberg–Salomon rotator in RISK_OFF → structural bid for duration.")

    # Recompute labels/conviction after the overlay.
    short.bias = _bias_label(short.score)
    short.conviction = _conviction(short.score)
    long.bias = _bias_label(long.score)
    long.conviction = _conviction(long.score)


def build_outlook(cycle: CycleState, results: dict[str, KpiResult],
                  zeberg: ZebergState | None = None) -> BondOutlook:
    """Assemble the full :class:`BondOutlook`.

    When a :class:`ZebergState` is supplied, its Iceberg/Sinking sequencing
    signals are overlaid on the base cycle-driven views.
    """
    short = _short_end_view(cycle, results)
    long = _long_end_view(cycle, results)

    if zeberg is not None:
        _apply_zeberg(short, long, zeberg)

    curve_bias, curve_note = _curve_shape(short, long, results)

    phase_txt = cycle.phase
    prob = cycle.recession_prob
    state_txt = ""
    if zeberg is not None:
        phase_txt = f"{zeberg.phase} · {zeberg.market_state}"
        prob = max(prob, zeberg.recession_prob)
        if zeberg.sinking_event:
            state_txt = " 🚢 Sinking confirmed."
        elif zeberg.iceberg_event:
            state_txt = " 🧊 Iceberg warning active."

    summary = (
        f"Regime: **{phase_txt}** (recession prob ≈ {prob:.0f}%).{state_txt} "
        f"Front-end bias **{short.bias.lower()}** ({short.conviction.lower()} conviction); "
        f"long-end bias **{long.bias.lower()}** ({long.conviction.lower()} conviction). "
        f"Expected curve move: **{curve_bias}**."
    )

    return BondOutlook(short=short, long=long, curve_bias=curve_bias,
                       curve_note=curve_note, summary=summary)
