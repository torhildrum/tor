"""Overall regime & conviction score.

Blends the tool's independent signals — cycle phase composites, both recession
probabilities (macro-sequencing and yield-curve), and the high-frequency
nowcasts (real-time Sahm rule, Weekly Economic Index) — into a single regime
read with an explicit **conviction** that falls when the signals disagree or the
underlying data is stale.

Design goals:
* One number a desk can glance at, WITHOUT hiding the disagreement between
  engines (low agreement -> low conviction, not a false-precise point).
* Fully transparent: every component sub-score is returned for display.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class RegimeRead:
    score: float                     # [-1, +1]  + = expansion/risk-on, - = contraction/risk-off
    conviction: float                # [0, 1]
    label: str                       # e.g. "Contraction"
    conviction_label: str            # "low" / "moderate" / "high"
    components: list[tuple[str, float]] = field(default_factory=list)  # (name, sub-score [-1,1])
    note: str = ""


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return float(max(lo, min(hi, x)))


def _prob_to_score(prob_pct: float) -> float:
    """Map a recession probability (0-100%) to [-1, +1] (0% -> +1, 100% -> -1)."""
    return _clip(1.0 - (prob_pct / 100.0) * 2.0)


def compute_regime(leading: float | None,
                   coincident: float | None,
                   recession_prob_seq: float | None,
                   recession_prob_curve: float | None = None,
                   sahm: float | None = None,
                   wei: float | None = None,
                   reliability: float = 1.0) -> RegimeRead:
    """Combine the available signals into a regime score + conviction.

    All component sub-scores are oriented so **positive = expansion / risk-on**.
    ``conviction`` is high when the components agree (low dispersion) and is
    scaled down by data ``reliability``.
    """
    comps: list[tuple[str, float]] = []
    weights: list[float] = []

    if leading is not None and not np.isnan(leading):
        comps.append(("Leading composite", _clip(leading / 1.5)))
        weights.append(1.2)
    if coincident is not None and not np.isnan(coincident):
        comps.append(("Coincident composite", _clip(coincident / 1.5)))
        weights.append(1.0)
    if recession_prob_seq is not None and not np.isnan(recession_prob_seq):
        comps.append(("Recession odds (macro)", _prob_to_score(recession_prob_seq)))
        weights.append(1.0)
    if recession_prob_curve is not None and not np.isnan(recession_prob_curve):
        comps.append(("Recession odds (curve)", _prob_to_score(recession_prob_curve)))
        weights.append(0.8)
    if sahm is not None and not np.isnan(sahm):
        # Sahm rule: 0 -> benign (+1), 0.5 -> trigger (0), >=1.0 -> deep (-1).
        comps.append(("Sahm (realtime)", _clip(1.0 - sahm / 0.5)))
        weights.append(0.9)
    if wei is not None and not np.isnan(wei):
        # WEI ~2 is trend growth; 0 weak; negative recessionary.
        comps.append(("Weekly Econ Index", _clip((wei - 0.5) / 3.0)))
        weights.append(0.6)

    if not comps:
        return RegimeRead(0.0, 0.0, "Unknown", "low", [], "No signals available.")

    vals = np.array([c[1] for c in comps], dtype=float)
    w = np.array(weights, dtype=float)
    score = float(np.average(vals, weights=w))

    # Agreement: dispersion of component sub-scores (0 = perfect agreement).
    dispersion = float(np.std(vals))
    agreement = _clip(1.0 - dispersion, 0.0, 1.0)  # 1 = all agree
    reliability_factor = 0.4 + 0.6 * float(max(0.0, min(1.0, reliability)))
    conviction = float(max(0.0, min(1.0, agreement * reliability_factor)))

    label = _regime_label(score)
    conv_label = "high" if conviction >= 0.66 else ("moderate" if conviction >= 0.33 else "low")

    disagree = ""
    if dispersion >= 0.6:
        disagree = " Signals diverge materially — treat the point read with caution."
    note = (f"Blend of {len(comps)} signals; agreement {agreement*100:.0f}%, "
            f"data reliability {reliability*100:.0f}%.{disagree}")

    return RegimeRead(score=score, conviction=conviction, label=label,
                      conviction_label=conv_label, components=comps, note=note)


def _regime_label(score: float) -> str:
    if score >= 0.4:
        return "Expansion"
    if score >= 0.1:
        return "Late-cycle / mild expansion"
    if score > -0.1:
        return "Transition / mixed"
    if score > -0.4:
        return "Slowdown"
    return "Contraction"
