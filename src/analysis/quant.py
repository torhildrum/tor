"""Quantitative analysis of macro KPIs.

For each :class:`~src.config.indicators.Indicator` this module produces a
transformed time series plus a battery of statistics (level, z-score,
percentile, momentum, trend) and a human-readable evaluation. The results feed
both the KPI table and the business-cycle / bond-outlook engines.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.config.indicators import Indicator


# --------------------------------------------------------------------------- #
# Transforms
# --------------------------------------------------------------------------- #
def _infer_periods_per_year(series: pd.Series) -> int:
    """Estimate observations per year from the median spacing of the index."""
    if len(series) < 3:
        return 12
    deltas = series.index.to_series().diff().dropna().dt.days
    med = float(deltas.median()) if not deltas.empty else 30.0
    if med <= 2:
        return 252  # daily/business
    if med <= 9:
        return 52  # weekly
    if med <= 45:
        return 12  # monthly
    if med <= 100:
        return 4  # quarterly
    return 1


def apply_transform(series: pd.Series, transform: str) -> pd.Series:
    """Return the analytical transform of a raw FRED level series."""
    s = series.dropna().astype(float)
    if s.empty:
        return s

    ppy = _infer_periods_per_year(s)

    if transform == "level":
        return s
    if transform == "yoy":
        return (s.pct_change(periods=ppy) * 100).dropna()
    if transform == "yoy_pct_pts":
        return (s.diff(periods=ppy)).dropna()
    if transform == "mom_ann":
        return ((s.pct_change() + 1) ** ppy - 1).mul(100).dropna()
    if transform == "mom3_ann":
        # 3-month/3-month annualised growth — a fast, low-lag momentum read for
        # leading indicators (catches inflections far earlier than 12m YoY).
        step = max(1, ppy // 4)
        ratio = s / s.shift(step)
        return ((ratio ** (ppy / step) - 1) * 100).dropna()
    if transform == "3m_change":
        step = max(1, ppy // 4)
        return s.diff(periods=step).dropna()
    return s


# Point-in-time standardisation window: ~10y of trailing history, min ~3y. Using
# a trailing window (ending at each observation) avoids the look-ahead bias of
# full-sample z-scores, whose mean/std are contaminated by future regimes.
def _pit_window(series: pd.Series) -> tuple[int, int]:
    ppy = _infer_periods_per_year(series)
    return 10 * ppy, max(8, 3 * ppy)


# --------------------------------------------------------------------------- #
# Result container
# --------------------------------------------------------------------------- #
@dataclass
class KpiResult:
    indicator: Indicator
    raw: pd.Series
    transformed: pd.Series
    latest: float
    latest_date: pd.Timestamp
    prev: float
    zscore: float
    percentile: float          # 0-100, rank of latest within history
    chg_3m: float
    chg_6m: float
    chg_12m: float
    trend: str                 # "rising" / "falling" / "flat"
    signal_score: float        # +/- economy-normalised z (positive = expansionary)
    assessment: str            # short label
    evaluation: str            # rich sentence

    @property
    def direction_arrow(self) -> str:
        return {"rising": "▲", "falling": "▼", "flat": "▬"}[self.trend]


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #
def _zscore(series: pd.Series, lookback: int | None = None) -> float:
    """Point-in-time z-score of the latest value over a trailing window.

    Standardises against only the data available up to the latest observation
    (a trailing window), not the full sample — so the number matches what a
    trader would have seen in real time.
    """
    s = series.dropna()
    if len(s) < 8:
        return float("nan")
    window, min_p = _pit_window(s)
    if lookback:
        window = lookback
    tail = s.iloc[-window:] if len(s) > window else s
    if len(tail) < min(min_p, 8):
        tail = s
    mu, sigma = tail.mean(), tail.std(ddof=0)
    if sigma == 0 or np.isnan(sigma):
        return 0.0
    return float((s.iloc[-1] - mu) / sigma)


def _percentile(series: pd.Series) -> float:
    """Percentile rank of the latest value within its trailing window."""
    s = series.dropna()
    if len(s) < 8:
        return float("nan")
    window, _ = _pit_window(s)
    tail = s.iloc[-window:] if len(s) > window else s
    return float((tail < s.iloc[-1]).mean() * 100)


def _change_over(series: pd.Series, periods: int) -> float:
    s = series.dropna()
    if len(s) <= periods:
        return float("nan")
    return float(s.iloc[-1] - s.iloc[-1 - periods])


def _classify_trend(series: pd.Series, ppy: int) -> str:
    s = series.dropna()
    if len(s) < 4:
        return "flat"
    window = max(3, ppy // 4)
    recent = s.iloc[-1]
    baseline = s.iloc[-1 - window] if len(s) > window else s.iloc[0]
    scale = s.std(ddof=0) or 1.0
    delta = (recent - baseline) / scale
    if delta > 0.15:
        return "rising"
    if delta < -0.15:
        return "falling"
    return "flat"


def _assessment_label(zscore: float, invert: bool) -> str:
    z = -zscore if invert else zscore
    if np.isnan(z):
        return "n/a"
    if z >= 1.0:
        return "Strong / Expansionary"
    if z >= 0.25:
        return "Above trend"
    if z > -0.25:
        return "Neutral"
    if z > -1.0:
        return "Below trend"
    return "Weak / Contractionary"


def _build_evaluation(ind: Indicator, res_bits: dict) -> str:
    z = res_bits["zscore"]
    pct = res_bits["percentile"]
    trend = res_bits["trend"]
    latest = res_bits["latest"]
    label = res_bits["assessment"]

    trend_txt = {"rising": "rising", "falling": "falling", "flat": "broadly flat"}[trend]
    pct_txt = "n/a" if np.isnan(pct) else f"{pct:.0f}th pctile"
    z_txt = "n/a" if np.isnan(z) else f"{z:+.1f}σ"

    # Cycle-aware interpretation
    econ_good = (trend == "rising") if ind.higher_is_expansion else (trend == "falling")
    if ind.inflationary:
        bond_note = (
            "hotter prints lift breakevens and pressure long yields up"
            if trend == "rising"
            else "cooling inflation is supportive for duration"
        )
    else:
        bond_note = (
            "supports higher yields / steeper curve" if econ_good
            else "weakness biases yields lower / flight-to-quality"
        )

    return (
        f"{ind.name} is {label.lower()} at {latest:,.2f} {ind.units} "
        f"({z_txt} vs history, {pct_txt}), currently {trend_txt}. "
        f"As a {ind.cycle_role} {'price' if ind.inflationary else 'activity'} gauge, {bond_note}."
    )


def analyze_indicator(ind: Indicator, raw: pd.Series) -> KpiResult | None:
    """Compute the full statistics bundle for one indicator."""
    raw = raw.dropna().astype(float)
    if raw.empty:
        return None

    transformed = apply_transform(raw, ind.transform)
    if transformed.dropna().empty:
        return None

    ppy = _infer_periods_per_year(transformed)
    latest = float(transformed.iloc[-1])
    prev = float(transformed.iloc[-2]) if len(transformed) > 1 else float("nan")
    z = _zscore(transformed)
    pct = _percentile(transformed)
    trend = _classify_trend(transformed, ppy)

    q = max(1, ppy // 4)
    h = max(1, ppy // 2)
    y = max(1, ppy)

    signal_score = (-z if ind.invert_for_score else z)
    assessment = _assessment_label(z, ind.invert_for_score)

    bits = {
        "zscore": z,
        "percentile": pct,
        "trend": trend,
        "latest": latest,
        "assessment": assessment,
    }
    evaluation = _build_evaluation(ind, bits)

    return KpiResult(
        indicator=ind,
        raw=raw,
        transformed=transformed,
        latest=latest,
        latest_date=transformed.index[-1],
        prev=prev,
        zscore=z,
        percentile=pct,
        chg_3m=_change_over(transformed, q),
        chg_6m=_change_over(transformed, h),
        chg_12m=_change_over(transformed, y),
        trend=trend,
        signal_score=float(signal_score) if not np.isnan(signal_score) else 0.0,
        assessment=assessment,
        evaluation=evaluation,
    )


def analyze_all(
    indicators: list[Indicator],
    raw_by_id: dict[str, pd.Series],
) -> dict[str, KpiResult]:
    """Run :func:`analyze_indicator` across a set of indicators."""
    results: dict[str, KpiResult] = {}
    for ind in indicators:
        raw = raw_by_id.get(ind.series_id)
        if raw is None or not isinstance(raw, pd.Series):
            continue
        res = analyze_indicator(ind, raw)
        if res is not None:
            results[ind.series_id] = res
    return results


def results_to_frame(results: dict[str, KpiResult]) -> pd.DataFrame:
    """Flatten results into a display DataFrame."""
    rows = []
    for res in results.values():
        rows.append(
            {
                "Category": res.indicator.category,
                "Indicator": res.indicator.name,
                "Series": res.indicator.series_id,
                "Latest": res.latest,
                "Units": res.indicator.units,
                "As of": res.latest_date.date().isoformat(),
                "Z-score": res.zscore,
                "Pctile": res.percentile,
                "3m Δ": res.chg_3m,
                "12m Δ": res.chg_12m,
                "Trend": f"{res.direction_arrow} {res.trend}",
                "Role": res.indicator.cycle_role,
                "Assessment": res.assessment,
            }
        )
    df = pd.DataFrame(rows)
    return df
