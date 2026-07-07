"""Model diagnostics — historical skill of the leading signal vs NBER recessions.

Pure functions (no Streamlit) so they can be unit-tested. The headline metric is
how well the leading-composite "Iceberg" crossing (leading < threshold) has
historically preceded actual recessions (FRED ``USREC``).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class HitRate:
    n_crossings: int          # number of fresh Iceberg crossings
    n_recessions: int         # number of recession onsets in the sample
    precision: float          # % of crossings followed by a recession within `horizon`
    recall: float             # % of recessions preceded by a crossing within `lookback`
    avg_lead_months: float    # avg months from crossing to the recession it flagged
    median_lead_months: float
    ok: bool = True


def _monthly(s: pd.Series | None, how: str = "last") -> pd.Series:
    if s is None or s.dropna().empty:
        return pd.Series(dtype=float)
    r = s.dropna().astype(float).resample("ME")
    return (r.max() if how == "max" else r.last()).dropna()


def signal_hit_rate(signal: pd.Series, usrec: pd.Series,
                    threshold: float = -0.3, horizon: int = 12,
                    lookback: int = 18) -> HitRate:
    """Precision / recall / lead-time of the leading signal vs recessions.

    * A **fresh crossing** is a month where ``signal`` drops below ``threshold``
      having been at/above it the prior month.
    * **Precision** = share of crossings followed by ``USREC == 1`` within
      ``horizon`` months.
    * **Recall** = share of recession onsets (USREC 0→1) that had a crossing in
      the preceding ``lookback`` months.
    """
    sig = _monthly(signal)
    rec = _monthly(usrec, how="max")
    if sig.empty or rec.empty:
        return HitRate(0, 0, float("nan"), float("nan"), float("nan"), float("nan"), ok=False)

    idx = sig.index.union(rec.index)
    sig = sig.reindex(idx).ffill()
    rec = rec.reindex(idx).ffill().fillna(0.0)

    below = sig < threshold
    crossings = list(sig.index[below & ~below.shift(1, fill_value=False)])

    onsets = list(rec.index[(rec == 1) & (rec.shift(1, fill_value=0) == 0)])

    # Precision
    hits = 0
    for d in crossings:
        window = rec[(rec.index > d) & (rec.index <= d + pd.DateOffset(months=horizon))]
        if (window == 1).any():
            hits += 1
    precision = (hits / len(crossings) * 100.0) if crossings else float("nan")

    # Recall + lead times
    leads: list[float] = []
    covered = 0
    for r in onsets:
        prior = [c for c in crossings if r - pd.DateOffset(months=lookback) <= c < r]
        if prior:
            covered += 1
            lead_m = (r.to_period("M") - max(prior).to_period("M")).n
            leads.append(float(lead_m))
    recall = (covered / len(onsets) * 100.0) if onsets else float("nan")

    return HitRate(
        n_crossings=len(crossings),
        n_recessions=len(onsets),
        precision=precision,
        recall=recall,
        avg_lead_months=float(np.mean(leads)) if leads else float("nan"),
        median_lead_months=float(np.median(leads)) if leads else float("nan"),
    )
