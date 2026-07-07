"""Scenario stress-testing and relative-value trade ideas for the rates book.

* :func:`run_scenarios` reprices each duration bucket and the whole portfolio
  under rate shocks using a duration + convexity approximation.
* :func:`rv_ideas` scans the curve for standard relative-value structures
  (2s10s / 5s30s steepeners, 2s5s10s butterfly, 10Y breakeven) and scores each
  against its own history.

All figures are heuristic/illustrative and not investment advice.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.analysis.bond_portfolio import BucketRec


# --------------------------------------------------------------------------- #
# Scenario stress test
# --------------------------------------------------------------------------- #
# Per-bucket yield shocks in basis points (short / medium / long).
SCENARIO_PRESETS: dict[str, dict[str, float]] = {
    "Fed cuts 100bp (bull steepener)": {"short": -100, "medium": -60, "long": -35},
    "Fed cuts 50bp (front-led)": {"short": -50, "medium": -30, "long": -15},
    "Fed cuts 25bp": {"short": -25, "medium": -15, "long": -8},
    "Hard landing (deep easing)": {"short": -200, "medium": -140, "long": -90},
    "Soft landing": {"short": -75, "medium": -50, "long": -30},
    "Inflation re-accelerates (bear flattener)": {"short": 100, "medium": 70, "long": 50},
    "Term premium +50bp (bear steepener)": {"short": 5, "medium": 30, "long": 55},
    "Parallel +100bp": {"short": 100, "medium": 100, "long": 100},
    "Parallel -100bp": {"short": -100, "medium": -100, "long": -100},
}


@dataclass
class ScenarioResult:
    name: str
    shock_bp: dict[str, float]         # short/medium/long shock in bp
    bucket_pnl_pct: dict[str, float]   # % price P&L per bucket
    bucket_pnl_usd: dict[str, float]   # $ P&L contribution per bucket
    portfolio_pnl_pct: float           # weighted % P&L
    portfolio_pnl_usd: float           # $ P&L


def _reprice(recs: list[BucketRec], capital: float,
             shock_bp: dict[str, float]
             ) -> tuple[dict[str, float], dict[str, float], float, float]:
    bucket_pnl: dict[str, float] = {}
    bucket_usd: dict[str, float] = {}
    port = 0.0
    for b in recs:
        dy = shock_bp.get(b.bucket.key, 0.0) / 10_000.0     # bp → decimal
        d = b.bucket.approx_duration
        conv = d * d                                        # approx convexity
        pnl = -d * dy + 0.5 * conv * dy * dy                # fractional price change
        bucket_pnl[b.bucket.key] = pnl * 100.0
        bucket_usd[b.bucket.key] = b.weight * pnl * capital
        port += b.weight * pnl
    return bucket_pnl, bucket_usd, port * 100.0, port * capital


def run_scenarios(recs: list[BucketRec], capital: float,
                  presets: dict[str, dict[str, float]] | None = None) -> list[ScenarioResult]:
    presets = presets or SCENARIO_PRESETS
    out: list[ScenarioResult] = []
    for name, shock in presets.items():
        bp, busd, ppct, pusd = _reprice(recs, capital, shock)
        out.append(ScenarioResult(name, shock, bp, busd, ppct, pusd))
    return out


def run_custom_scenario(recs: list[BucketRec], capital: float,
                        name: str, short_bp: float,
                        medium_bp: float, long_bp: float) -> ScenarioResult:
    """Reprice a single custom scenario defined by bucket shocks (bp)."""
    shock = {"short": float(short_bp), "medium": float(medium_bp), "long": float(long_bp)}
    bp, busd, ppct, pusd = _reprice(recs, capital, shock)
    return ScenarioResult(name=name, shock_bp=shock, bucket_pnl_pct=bp,
                          bucket_pnl_usd=busd, portfolio_pnl_pct=ppct,
                          portfolio_pnl_usd=pusd)


def reprice_parallel(recs: list[BucketRec], capital: float, shock_bp: float) -> tuple[float, float]:
    """Convenience: portfolio (% , $) P&L for a single parallel shock."""
    _, _, ppct, pusd = _reprice(recs, capital,
                                {"short": shock_bp, "medium": shock_bp, "long": shock_bp})
    return ppct, pusd


# --------------------------------------------------------------------------- #
# Relative-value trade ideas
# --------------------------------------------------------------------------- #
@dataclass
class RvIdea:
    name: str
    level: float
    unit: str
    zscore: float
    percentile: float
    idea: str


def _align(*series: pd.Series | None) -> pd.DataFrame | None:
    cols = [s for s in series if s is not None and not s.empty]
    if len(cols) != len(series) or not cols:
        return None
    return pd.concat(series, axis=1).dropna()


def _spread_stats(spread: pd.Series, window: int = 1260) -> tuple[float, float, float]:
    s = spread.dropna()
    if len(s) < 30:
        return float("nan"), float("nan"), float("nan")
    tail = s.iloc[-window:] if len(s) > window else s
    mu, sd = tail.mean(), tail.std(ddof=0)
    z = float((s.iloc[-1] - mu) / sd) if sd else 0.0
    pct = float((tail < s.iloc[-1]).mean() * 100)
    return float(s.iloc[-1]), z, pct


def rv_ideas(yields: dict[str, pd.Series], market_state: str = "RISK_ON") -> list[RvIdea]:
    """Score standard curve structures and suggest a directional lean."""
    ideas: list[RvIdea] = []
    easing = market_state.endswith("RISK_OFF")

    d2, d5, d10, d30 = (yields.get("DGS2"), yields.get("DGS5"),
                        yields.get("DGS10"), yields.get("DGS30"))
    be = yields.get("T10YIE")

    # 2s10s
    df = _align(d2, d10)
    if df is not None:
        spread = (df.iloc[:, 1] - df.iloc[:, 0]) * 100     # pp → bp
        lvl, z, pct = _spread_stats(spread)
        lean = ("Steepener favored — easing cycle re-steepens the curve; "
                "an inverted/low 2s10s is set to normalise." if easing or z < -1
                else "Flattener/neutral — no strong steepening catalyst yet.")
        ideas.append(RvIdea("2s10s slope", lvl, "bp", z, pct, lean))

    # 5s30s
    df = _align(d5, d30)
    if df is not None:
        spread = (df.iloc[:, 1] - df.iloc[:, 0]) * 100
        lvl, z, pct = _spread_stats(spread)
        lean = ("Long-end steepener — supply/term-premium and eventual easing "
                "steepen 5s30s." if easing or z < -1
                else "Range — carry the belly vs wings.")
        ideas.append(RvIdea("5s30s slope", lvl, "bp", z, pct, lean))

    # 2s5s10s butterfly (belly rich/cheap): 2*5Y - 2Y - 10Y
    df = _align(d2, d5, d10)
    if df is not None:
        fly = (2 * df.iloc[:, 1] - df.iloc[:, 0] - df.iloc[:, 2]) * 100
        lvl, z, pct = _spread_stats(fly)
        if z > 1:
            lean = "Belly cheap vs wings → buy the belly (receive 5s, pay 2s/10s)."
        elif z < -1:
            lean = "Belly rich vs wings → sell the belly (pay 5s, receive 2s/10s)."
        else:
            lean = "Butterfly near fair value — no strong RV signal."
        ideas.append(RvIdea("2s5s10s butterfly", lvl, "bp", z, pct, lean))

    # 10Y breakeven
    if be is not None and not be.empty:
        lvl, z, pct = _spread_stats(be * 1.0)
        if z > 1:
            lean = "Breakevens rich — inflation priced high; favor nominals over TIPS."
        elif z < -1:
            lean = "Breakevens cheap — favor TIPS / long breakevens if reflation risk."
        else:
            lean = "Breakevens near fair value."
        ideas.append(RvIdea("10Y breakeven", lvl, "%", z, pct, lean))

    return ideas
