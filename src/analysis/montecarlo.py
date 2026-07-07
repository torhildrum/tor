"""Monte Carlo fan for a bond sleeve's total return.

Grounded in the portfolio's own risk model (duration + convexity + carry) and an
estimated annual yield-change volatility — NOT a naive random walk on price. The
output is a set of marginal percentile bands per horizon (a fan), plus the 12m
terminal distribution. Illustrative only.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class FanResult:
    horizons: list[int]                       # months
    p05: list[float] = field(default_factory=list)
    p25: list[float] = field(default_factory=list)
    p50: list[float] = field(default_factory=list)
    p75: list[float] = field(default_factory=list)
    p95: list[float] = field(default_factory=list)
    prob_loss_12m: float = float("nan")       # % of paths with negative 12m return
    terminal_12m: np.ndarray = field(default_factory=lambda: np.array([]))


def simulate_duration_fan(duration: float, convexity: float, carry_pct: float,
                          yield_vol_pp: float, drift_bp: float = 0.0,
                          horizons: list[int] | None = None,
                          n: int = 10000, seed: int = 0) -> FanResult:
    """Simulate total-return percentile bands for a duration sleeve.

    Parameters
    ----------
    duration, convexity:
        Effective duration (years) and convexity (years^2) of the sleeve.
    carry_pct:
        Annual carry (yield income) in percent.
    yield_vol_pp:
        Annualised standard deviation of yield *changes*, in percentage points.
    drift_bp:
        Assumed annual drift in the yield level, in basis points (+ = selloff).
    """
    horizons = horizons or list(range(1, 25))
    rng = np.random.default_rng(seed)
    vol_a = yield_vol_pp / 100.0            # decimal annual yield-change std
    drift_a = drift_bp / 10_000.0           # decimal annual drift

    res = FanResult(horizons=list(horizons))
    for h in horizons:
        t = h / 12.0
        dy = rng.normal(drift_a * t, vol_a * np.sqrt(t), n)      # yield change over t
        price = -duration * dy + 0.5 * convexity * dy * dy       # fractional price move
        total_pct = (carry_pct / 100.0 * t + price) * 100.0
        res.p05.append(float(np.percentile(total_pct, 5)))
        res.p25.append(float(np.percentile(total_pct, 25)))
        res.p50.append(float(np.percentile(total_pct, 50)))
        res.p75.append(float(np.percentile(total_pct, 75)))
        res.p95.append(float(np.percentile(total_pct, 95)))
        if h == 12:
            res.prob_loss_12m = float((total_pct < 0).mean() * 100.0)
            res.terminal_12m = total_pct
    return res
