"""Zeberg Macro Navigation Framework™ / Zeberg–Salomon Protocol™ engine.

An independent implementation of the publicly described concepts (not affiliated
with or endorsed by Henrik Zeberg / Swissblock). It builds three composite
indices from the KPI universe following the framework's construction —

    transform → direction-align → rolling z-score → EMA smooth → weighted mean

— and interprets them via the sequencing hierarchy:

* **Leading (LEI)** turns first. Crossing below the equilibrium line (0) is the
  "Iceberg" event — the ship has been holed; recession will follow, but not yet.
* **Coincident (COI)** confirms. Crossing below equilibrium is the "Sinking"
  event — contraction is underway.
* **Lagging (LAG)** — inflation, policy — responds last and only *confirms* the
  phase; it is deliberately excluded from phase identification.

The **Zeberg–Salomon two-state rotator** maps this to RISK_ON (equities) vs
RISK_OFF (long bonds) with confirmation and hysteresis.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.analysis.quant import KpiResult

# Protocol defaults (from the publicly described Zeberg–Salomon parameters),
# tuned to suppress whipsaws / false-positive regime switches.
ICEBERG_THRESHOLD = -0.3
SINKING_THRESHOLD = -0.5
CONFIRM_PERIODS = 2          # consecutive months LEI < iceberg to flip RISK_OFF
CONFIRM_SINK = 2             # consecutive months COI < sinking to flip RISK_OFF
REENTRY_LEVEL = -0.05        # earlier re-entry once leading slope turns up
REENTRY_CONFIRM = 2          # fewer confirmations to avoid late exits
MIN_HOLD_MONTHS = 3          # anti-whipsaw floor
HYSTERESIS = REENTRY_LEVEL - ICEBERG_THRESHOLD   # effective gap, kept for reference
EMA_SPAN = 3                 # faster entry response
# Rolling z-score window (months) — the protocol specifies a *rolling* z-score,
# not a full-sample one, so the composite measures deviation from the recent
# trend/"equilibrium" rather than from a mean distorted by past recessions.
Z_WINDOW = 120
Z_MIN_PERIODS = 36
# Neutral deadband around the equilibrium line for phase transitions.
EQUILIBRIUM_BAND = 0.15

# --------------------------------------------------------------------------- #
# Duration rotator — guardrail-defensive overlay
# --------------------------------------------------------------------------- #
# The rotator DEFAULTS to long duration to harvest the term premium / secular
# trend, and only steps aside when the Fed is tightening into above-target
# inflation (the 2022-style regime that wrecks long duration). Backtest
# evidence and design rationale live in ``riskonoff_requirements.md``.
BASE_DURATION = 8.5        # default long-duration anchor (~10Y)
NEUTRAL_DURATION = 5.0     # belly; tilt centre and RISK_ON/RISK_OFF boundary
MAX_DURATION = 12.0        # long-end cap (flight-to-quality)
FLOOR_DURATION = 1.9       # front-end defensive floor (~2Y)
INFLATION_TARGET = 2.0     # Fed core-PCE objective (%)
HOSTILITY_INFL_LO = 2.5    # core inflation (% YoY) where hostility begins
HOSTILITY_INFL_HI = 3.5    # core inflation (% YoY) where hostility is full
HOSTILITY_FE_SCALE = 0.3   # 2Y 3-month change (pp) mapping to full front-end pressure


PHASE_META = {
    "Expansion": {
        "color": "#2ecc71",
        "state": "RISK_ON",
        "blurb": "Leading and coincident indicators are above the equilibrium line. "
                 "The real economy is growing above trend; risk assets favored, duration underweight.",
        "bonds": "Underweight duration. Curve bias bear-steepening as growth/inflation premia build.",
    },
    "Slowdown": {
        "color": "#f1c40f",
        "state": "RISK_ON→RISK_OFF",
        "blurb": "Leading indicators have crossed below equilibrium (Iceberg) while coincident "
                 "data still hold up. Internal momentum has shifted; recession risk is building beneath the surface.",
        "bonds": "Begin extending duration into the belly. Front-end still anchored by lagging policy; "
                 "curve flattens as the market looks past the last hikes.",
    },
    "Contraction": {
        "color": "#e74c3c",
        "state": "RISK_OFF",
        "blurb": "Coincident indicators have crossed below equilibrium (Sinking). Contraction is "
                 "likely underway. Flight-to-quality dominates; long duration is the core position.",
        "bonds": "Overweight long duration (RISK_OFF). Bull-steepening as policy is forced to ease; "
                 "long end rallies on the growth scare.",
    },
    "Recovery": {
        "color": "#3498db",
        "state": "RISK_OFF→RISK_ON",
        "blurb": "Leading indicators have turned back up through equilibrium while coincident data "
                 "are still weak. The cycle is bottoming; the earliest, highest-reward phase for risk.",
        "bonds": "Take profit on duration into the rally; rotate toward risk. Bull-steepener matures "
                 "into bear-steepener as growth expectations rebuild.",
    },
}


@dataclass
class ZebergState:
    leading: float
    coincident: float
    lagging: float
    leading_slope: float          # 3-month average change in LEI
    coincident_slope: float
    phase: str
    market_state: str             # RISK_ON / RISK_OFF
    iceberg_event: bool
    sinking_event: bool
    recession_prob: float         # 0-100, sequencing-based
    color: str
    blurb: str
    bonds: str
    drivers_leading: list[str] = field(default_factory=list)
    drivers_coincident: list[str] = field(default_factory=list)


@dataclass
class ZebergResult:
    state: ZebergState
    leading_series: pd.Series
    coincident_series: pd.Series
    lagging_series: pd.Series
    tilt_series: pd.Series            # [-1, +1], + = extend duration / RISK_OFF bias
    target_duration: pd.Series        # years, always-invested target duration
    guardrail_capped: pd.Series       # 1 if duration was capped by policy/inflation guardrail
    switch_events: list[dict]     # {date, to_state, reason}


def _rolling_z(series: pd.Series, window: int = Z_WINDOW,
               min_periods: int = Z_MIN_PERIODS) -> pd.Series:
    """Rolling (trailing) z-score, as specified by the protocol.

    Measures how far each observation sits from its own recent-history mean —
    i.e. deviation from the moving equilibrium — instead of from a full-sample
    mean that gets dragged down by past recessions.
    """
    s = series.dropna().astype(float)
    if len(s) < min_periods:
        return pd.Series(dtype=float)
    mean = s.rolling(window, min_periods=min_periods).mean()
    std = s.rolling(window, min_periods=min_periods).std(ddof=0)
    z = (s - mean) / std.replace(0.0, np.nan)
    return z.dropna()


def _monthly_with_freshness(series: pd.Series, sign: float,
                            ffill_limit: int = 3) -> tuple[pd.Series, pd.Series]:
    """Return month-end aligned values plus a freshness multiplier series.

    Freshness is 1.0 on observed months and decays for forward-filled months,
    reaching 0.25 by ``ffill_limit``. This down-weights stale carry-forward
    observations in the composite blend.
    """
    raw = (series * sign).resample("ME").last()
    idx = pd.date_range(raw.index.min(), raw.index.max(), freq="ME")
    monthly = raw.reindex(idx)

    # Consecutive missing-month count since the last true observation.
    miss_run = monthly.isna().groupby(monthly.notna().cumsum()).cumsum()
    filled = monthly.ffill(limit=ffill_limit)

    # 0 miss -> 1.0, then linearly down to 0.25 at ffill_limit.
    freshness = 1.0 - (miss_run.clip(lower=0, upper=ffill_limit) / (ffill_limit + 1.0))
    freshness = freshness.where(filled.notna(), np.nan).clip(lower=0.25, upper=1.0)
    return filled, freshness


def build_composite(results: dict[str, KpiResult], role: str,
                    span: int = EMA_SPAN) -> tuple[pd.Series, list[str]]:
    """Build a rolling-standardized, direction-aligned, EMA-smoothed composite.

    Construction follows the Zeberg–Salomon recipe: transform → direction-align
    → **rolling** z-score → EMA smooth → weighted (equal) mean. Returns the
    monthly composite series and the list of contributing names.
    """
    cols: dict[str, pd.Series] = {}
    fresh_cols: dict[str, pd.Series] = {}
    weights: dict[str, float] = {}
    for res in results.values():
        ind = res.indicator
        if ind.cycle_role != role:
            continue
        # Resample the transformed series to month-end first, then rolling-z so
        # the window length is consistent across mixed source frequencies.
        s = res.transformed.dropna().astype(float)
        if s.empty:
            continue
        sign = 1.0 if ind.higher_is_expansion else -1.0
        monthly, freshness = _monthly_with_freshness(s, sign)
        z = _rolling_z(monthly)
        if z.empty:
            continue
        cols[ind.name] = z
        fresh_cols[ind.name] = freshness.reindex(z.index)
        weights[ind.name] = getattr(ind, "weight", 1.0)
    if not cols:
        return pd.Series(dtype=float), []

    df = pd.DataFrame(cols).sort_index()
    fresh_df = pd.DataFrame(fresh_cols).reindex(df.index).fillna(0.0)
    # Signal-quality / lead-time weighted mean with stale-data down-weighting.
    base_w = pd.Series(weights)
    eff_w = fresh_df.mul(base_w, axis=1)
    mask = df.notna().astype(float)
    weighted = (df.fillna(0.0) * eff_w).sum(axis=1)
    denom = (mask * eff_w).sum(axis=1).replace(0.0, np.nan)
    composite = (weighted / denom)
    composite = composite.ewm(span=span, adjust=False).mean()
    return composite.dropna(), list(cols.keys())


def _monthly_level(series: pd.Series | None) -> pd.Series:
    if series is None:
        return pd.Series(dtype=float)
    s = series.dropna()
    if s.empty:
        return pd.Series(dtype=float)
    return s.resample("ME").last().dropna().astype(float)


def _monthly_momentum(series: pd.Series | None, periods: int = 3) -> pd.Series:
    s = _monthly_level(series)
    if s.empty:
        return pd.Series(dtype=float)
    return s.diff(periods).dropna()


def _core_inflation_yoy(results: dict[str, KpiResult]) -> pd.Series:
    """Monthly core inflation (YoY %) — Core PCE preferred, Core CPI fallback."""
    core = results.get("PCEPILFE") or results.get("CPILFESL")
    if core is None:
        return pd.Series(dtype=float)
    return _monthly_level(core.transformed)


def _policy_hostility(index: pd.DatetimeIndex, results: dict[str, KpiResult],
                      yields: dict[str, pd.Series] | None,
                      infl_lo: float = HOSTILITY_INFL_LO,
                      infl_hi: float = HOSTILITY_INFL_HI,
                      fe_scale: float = HOSTILITY_FE_SCALE) -> pd.Series:
    """Continuous [0, 1] policy/inflation hostility toward long duration.

    This is the model's core edge. It is the **product** (AND-like) of two
    conditions, so it is ~0 unless BOTH hold simultaneously:

    * **Inflation clearly above target** — core inflation between ``infl_lo``
      (hostility begins) and ``infl_hi`` (hostility full). Using the *level*
      versus the 2% target — not just momentum — is what avoids the 2022
      failure, where inflation momentum flattened while the level was still ~5%.
    * **The front end is still rising** — the 2Y yield's trailing 3-month change
      is positive (the Fed is tightening / has not yet pivoted).

    When both are true the model cuts duration toward the front end; otherwise
    it stays long. Lightly EMA-smoothed to avoid single-print flicker.
    """
    infl = _core_inflation_yoy(results).reindex(index).ffill()
    infl_gap = ((infl - infl_lo) / max(1e-6, infl_hi - infl_lo)).clip(0.0, 1.0)

    d2 = _monthly_level((yields or {}).get("DGS2"))
    if d2.empty:
        fe = pd.Series(0.0, index=index)
    else:
        fe = (d2.diff(3) / fe_scale).reindex(index).ffill().clip(0.0, 1.0)

    hostility = (infl_gap.fillna(0.0) * fe.fillna(0.0)).clip(0.0, 1.0)
    return hostility.ewm(span=2, adjust=False).mean().clip(0.0, 1.0)


def _build_duration_signal(index: pd.DatetimeIndex, hostility: pd.Series,
                           base: float = BASE_DURATION,
                           neutral: float = NEUTRAL_DURATION,
                           maxd: float = MAX_DURATION,
                           floor: float = FLOOR_DURATION
                           ) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Guardrail-defensive target duration + tilt + capped flag.

    ``target = base − (base − floor) · hostility`` — long by default, cut toward
    the front end only when the policy/inflation guardrail is hostile. ``tilt``
    is a symmetric [-1, +1] read centred on the neutral (belly) duration, kept
    for display and RISK_ON/RISK_OFF attribution (positive = RISK_OFF / long
    duration bias, negative = RISK_ON / defensive).
    """
    if len(index) < 3:
        empty = pd.Series(dtype=float)
        return empty, empty, empty
    h = hostility.reindex(index).ffill().fillna(0.0).clip(0.0, 1.0)
    target = (base - (base - floor) * h).clip(floor, maxd)

    up = (target - neutral) / max(1e-6, maxd - neutral)
    dn = (target - neutral) / max(1e-6, neutral - floor)
    tilt = pd.Series(np.where(target >= neutral, up, dn), index=index).clip(-1.0, 1.0)
    capped = (h > 0.34).astype(float)
    return target, tilt, capped


def _events_from_tilt(tilt: pd.Series, min_hold_months: int = MIN_HOLD_MONTHS,
                      threshold: float = 0.05) -> tuple[str, list[dict]]:
    """Derive state switches from the continuous tilt sign (single source of truth)."""
    if tilt.empty:
        return "RISK_ON", []
    state = "RISK_OFF" if float(tilt.iloc[0]) > threshold else "RISK_ON"
    events: list[dict] = []
    last_switch_idx = 0
    for i in range(1, len(tilt)):
        can_switch = (i - last_switch_idx) >= min_hold_months
        cur = float(tilt.iloc[i])
        if state == "RISK_ON" and can_switch and cur > threshold:
            state = "RISK_OFF"
            events.append({
                "date": tilt.index[i],
                "to_state": "RISK_OFF",
                "reason": "Continuous tilt crossed above neutral (extend duration).",
            })
            last_switch_idx = i
        elif state == "RISK_OFF" and can_switch and cur <= threshold:
            state = "RISK_ON"
            events.append({
                "date": tilt.index[i],
                "to_state": "RISK_ON",
                "reason": "Continuous tilt reverted to neutral/negative (cut duration).",
            })
            last_switch_idx = i
    return ("RISK_OFF" if float(tilt.iloc[-1]) > threshold else "RISK_ON"), events


def _track_phase(leading: pd.Series, coincident: pd.Series,
                 band: float = EQUILIBRIUM_BAND) -> str:
    """Sequence-aware phase detection over the composite history.

    Zeberg's framework is about *sequencing*: the phase only advances in the
    canonical order and a neutral deadband around equilibrium prevents noise
    near zero from flipping the regime.

        Expansion → Slowdown (LEI crosses below −band)
                  → Contraction (COI crosses below −band)
                  → Recovery (LEI back above +band AND coincident trough formed)
                  → Expansion (COI crosses back above +band)

    Crucially, 'Recovery' is NOT declared while the coincident composite is
    still actively falling — leading turning up during an ongoing contraction is
    the *setup* for recovery, but the economy is still contracting until the
    coincident trough is in.
    """
    common = leading.index.intersection(coincident.index)
    if len(common) < 3:
        return "Expansion"
    lead = leading.reindex(common)
    coin = coincident.reindex(common)
    # Trailing coincident momentum: >= 0 means the trough has formed.
    coin_mom = coin.diff().rolling(3, min_periods=1).mean()

    first_l = lead.iloc[0]
    phase = "Expansion" if first_l >= -band else "Slowdown"

    for date in common:
        l = lead.loc[date]
        c = coin.loc[date]
        cm = coin_mom.loc[date]
        if np.isnan(l) or np.isnan(c):
            continue
        if phase == "Expansion":
            if l < -band:
                phase = "Slowdown"
        elif phase == "Slowdown":
            if c < -band:
                phase = "Contraction"
            elif l > band:            # leading recovered before COI broke → false alarm
                phase = "Expansion"
        elif phase == "Contraction":
            # Recovery only once leading is back up AND the coincident composite
            # has lifted out of Sinking territory and stopped falling. You cannot
            # be "recovering" while coincident is still deeply below equilibrium.
            if l > band and c > SINKING_THRESHOLD and cm >= 0:
                phase = "Recovery"
        elif phase == "Recovery":
            if c > band:              # coincident confirms → full expansion
                phase = "Expansion"
            elif l < -band or c < SINKING_THRESHOLD:   # relapse into contraction
                phase = "Contraction"
    return phase


def _recession_probability(lei: float, coi: float, lei_slope: float,
                           iceberg: bool, sinking: bool, phase: str) -> float:
    """Sequencing-based recession odds, floored by the tracked phase."""
    prob = 0.0
    if sinking:
        prob = 80.0
    elif iceberg:
        prob = 55.0
        if lei_slope < 0:
            prob += 10.0
    else:
        if lei < 0:
            prob = 30.0 + min(20.0, abs(lei) * 20.0)
        elif lei < 0.25:
            prob = 15.0
        else:
            prob = 5.0
    if coi < 0:
        prob += 10.0
    # Phase floors keep the read consistent with the sequence, even if the
    # latest composite value has bounced within a broader downturn.
    floor = {"Contraction": 70.0, "Slowdown": 40.0,
             "Recovery": 20.0, "Expansion": 0.0}.get(phase, 0.0)
    prob = max(prob, floor)
    return float(max(0.0, min(100.0, prob)))


def _slope(series: pd.Series, periods: int = 3) -> float:
    d = series.dropna().diff().tail(periods)
    return float(d.mean()) if not d.empty else 0.0


def analyze_zeberg(results: dict[str, KpiResult],
                   yields: dict[str, pd.Series] | None = None,
                   external: dict[str, pd.Series] | None = None,
                   *,
                   base_duration: float = BASE_DURATION,
                   floor_duration: float = FLOOR_DURATION,
                   hostility_infl_lo: float = HOSTILITY_INFL_LO,
                   hostility_infl_hi: float = HOSTILITY_INFL_HI,
                   hostility_fe_scale: float = HOSTILITY_FE_SCALE,
                   min_hold_months: int = MIN_HOLD_MONTHS,
                   ema_span: int = EMA_SPAN) -> ZebergResult | None:
    """Run the full Zeberg / Zeberg–Salomon analysis over the KPI results.

    The **cycle phase** and composites are informational context. The
    **tradeable duration signal** is the guardrail-defensive overlay: long
    duration by default, cut toward the front end only when the policy/inflation
    guardrail is hostile (Fed tightening into above-target inflation). See
    ``riskonoff_requirements.md``.
    """
    leading, lead_names = build_composite(results, "leading", span=ema_span)
    coincident, coin_names = build_composite(results, "coincident", span=ema_span)
    lagging, _ = build_composite(results, "lagging", span=ema_span)

    if leading.empty or coincident.empty:
        return None

    # Align the two headline composites on a common index for current reads.
    common = leading.index.intersection(coincident.index)
    if len(common) < 3:
        return None

    lei = float(leading.reindex(common).iloc[-1])
    coi = float(coincident.reindex(common).iloc[-1])
    lag = float(lagging.iloc[-1]) if not lagging.empty else float("nan")

    lei_slope = _slope(leading)
    coi_slope = _slope(coincident)

    iceberg = lei < ICEBERG_THRESHOLD and lei_slope < 0
    sinking = coi < SINKING_THRESHOLD

    phase = _track_phase(leading, coincident)
    meta = PHASE_META[phase]

    # ---- Tradeable duration signal: guardrail-defensive overlay -----------
    hostility = _policy_hostility(
        common, results, yields,
        infl_lo=hostility_infl_lo, infl_hi=hostility_infl_hi,
        fe_scale=hostility_fe_scale,
    )
    target_duration, tilt_series, guardrail_capped = _build_duration_signal(
        common, hostility, base=base_duration, floor=floor_duration,
    )
    market_state, events = _events_from_tilt(tilt_series, min_hold_months=min_hold_months)
    recession = _recession_probability(lei, coi, lei_slope, iceberg, sinking, phase)

    state = ZebergState(
        leading=lei,
        coincident=coi,
        lagging=lag,
        leading_slope=lei_slope,
        coincident_slope=coi_slope,
        phase=phase,
        market_state=market_state,
        iceberg_event=iceberg,
        sinking_event=sinking,
        recession_prob=recession,
        color=meta["color"],
        blurb=meta["blurb"],
        bonds=meta["bonds"],
        drivers_leading=lead_names,
        drivers_coincident=coin_names,
    )

    return ZebergResult(
        state=state,
        leading_series=leading,
        coincident_series=coincident,
        lagging_series=lagging,
        tilt_series=tilt_series,
        target_duration=target_duration,
        guardrail_capped=guardrail_capped,
        switch_events=events,
    )
