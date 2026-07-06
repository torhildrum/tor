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


def _guardrail_series(index: pd.DatetimeIndex, results: dict[str, KpiResult],
                      yields: dict[str, pd.Series] | None,
                      external: dict[str, pd.Series] | None) -> pd.Series:
    """Policy/inflation guardrail for long-duration risk.

    Guardrail is active when front-end rates and policy are still rising while
    inflation/breakeven momentum is not cooling. In that state, long duration is
    capped even if the macro Iceberg has fired.
    """
    dgs2_mom = _monthly_momentum((yields or {}).get("DGS2"), periods=3).reindex(index).ffill()
    fed_mom = _monthly_momentum((external or {}).get("DFEDTARU"), periods=3).reindex(index).ffill()
    sofr_mom = _monthly_momentum((external or {}).get("SOFR"), periods=3).reindex(index).ffill()

    core = results.get("PCEPILFE") or results.get("CPILFESL")
    core_lvl = _monthly_level(core.transformed if core is not None else None).reindex(index).ffill()
    core_mom = _monthly_momentum(core.transformed if core is not None else None, periods=3).reindex(index).ffill()
    be = results.get("T10YIE")
    be_mom = _monthly_momentum(be.transformed if be is not None else None, periods=3).reindex(index).ffill()

    front_end_rising = dgs2_mom > 0
    policy_rising = (fed_mom > 0) | (sofr_mom > 0)
    # Level-sensitive inflation filter: hot if clearly above target OR still re-accelerating.
    inflation_hot = (core_lvl > 3.0) | (core_mom > 0) | (be_mom > 0)

    # Activation: hostile policy/front-end + hot inflation.
    hostile = (front_end_rising | policy_rising) & inflation_hot
    activate = hostile.astype(int).groupby((~hostile).cumsum()).cumsum() >= 2

    # Hysteresis: keep cap until front-end has clearly peaked for 3 months.
    frontend_peaked = (dgs2_mom <= 0).astype(int).groupby((dgs2_mom > 0).cumsum()).cumsum() >= 3
    policy_cooled = (~policy_rising).astype(int).groupby(policy_rising.cumsum()).cumsum() >= 2
    inflation_cooled = (~inflation_hot).astype(int).groupby(inflation_hot.cumsum()).cumsum() >= 2
    release = frontend_peaked & (policy_cooled | inflation_cooled)

    state = []
    active = False
    for dt in index:
        if not active and bool(activate.reindex(index).fillna(False).loc[dt]):
            active = True
        elif active and bool(release.reindex(index).fillna(False).loc[dt]):
            active = False
        state.append(1.0 if active else 0.0)
    return pd.Series(state, index=index)


def _duration_target_from_tilt(tilt: pd.Series, base_dur: float = 6.5,
                               long_span: float = 6.0,
                               short_span: float = 1.0) -> pd.Series:
    """Map tilt [-1, +1] to always-invested target duration in years.

    Asymmetric mapping intentionally keeps RISK_ON risk lower unless conviction
    is strongly positive for duration extension.
    """
    t = tilt.clip(-1.0, 1.0)
    tgt = pd.Series(
        base_dur + np.where(t >= 0, t * long_span, t * short_span),
        index=t.index,
    )
    return tgt.clip(lower=0.25, upper=18.0)


def _macro_tilt_component(lead: pd.Series,
                          coin: pd.Series,
                          iceberg_threshold: float,
                          sinking_threshold: float,
                          confirm_periods: int,
                          confirm_sink: int,
                          reentry_level: float,
                          reentry_confirm: int) -> pd.Series:
    """Macro-cycle core component of tilt (slow-moving, recession-sequence aware)."""
    lslope = lead.diff().rolling(3, min_periods=1).mean().fillna(0.0)
    cslope = coin.diff().rolling(3, min_periods=1).mean().fillna(0.0)

    below_ice = (lead < iceberg_threshold).astype(int)
    below_sink = (coin < sinking_threshold).astype(int)
    above_re = (lead > reentry_level).astype(int)
    conf_ice = below_ice.groupby((below_ice == 0).cumsum()).cumsum() >= max(1, int(confirm_periods))
    conf_sink = below_sink.groupby((below_sink == 0).cumsum()).cumsum() >= max(1, int(confirm_sink))
    conf_re = above_re.groupby((above_re == 0).cumsum()).cumsum() >= max(1, int(reentry_confirm))

    macro = pd.Series(0.0, index=lead.index)
    macro += np.where(conf_ice, 0.45, 0.0)
    macro += np.where(conf_sink, 0.55, 0.0)
    macro += np.where(lslope < 0, 0.20, -0.10)
    macro += np.where(cslope < 0, 0.10, -0.05)
    macro += np.where(conf_re, -0.30, 0.0)
    macro += np.where((lead > -0.10) & (lslope > 0), -0.20, 0.0)
    macro += np.where((lead > 0.15) & (coin > 0.15), -0.25, 0.0)
    return macro.clip(-1.0, 1.0)


def _market_tilt_component(index: pd.DatetimeIndex,
                           yields: dict[str, pd.Series] | None) -> pd.Series:
    """Fast market sleeve from front-end and curve dynamics."""
    d2 = _monthly_level((yields or {}).get("DGS2")).reindex(index).ffill()
    d10 = _monthly_level((yields or {}).get("DGS10")).reindex(index).ffill()
    if d2.empty or d10.empty:
        return pd.Series(0.0, index=index)

    curve = (d10 - d2).reindex(index).ffill()
    d2_mom = d2.diff(3).reindex(index).fillna(0.0)
    curve_mom = curve.diff(3).reindex(index).fillna(0.0)

    market = pd.Series(0.0, index=index)
    # Bear-flattening with front-end hikes: suppress duration.
    market += np.where((d2_mom > 0.15) & (curve_mom <= 0.0), -0.45, 0.0)
    market += np.where((curve < -0.50) & (d2_mom > 0.0), -0.20, 0.0)
    # Front-end cooling + curve re-steepening: favor duration.
    market += np.where((d2_mom <= 0.0) & (curve_mom > 0.10), 0.35, 0.0)
    # Steady positive curve in expansion tends to penalize long-duration carry.
    market += np.where((curve > 1.00) & (d2_mom >= 0.0), -0.10, 0.0)
    return market.clip(-0.7, 0.7)


def _convexity_boost_component(index: pd.DatetimeIndex,
                               yields: dict[str, pd.Series] | None,
                               macro: pd.Series,
                               market: pd.Series) -> pd.Series:
    """Extra long-duration boost only in high-conviction recession transitions."""
    d2 = _monthly_level((yields or {}).get("DGS2")).reindex(index).ffill()
    d10 = _monthly_level((yields or {}).get("DGS10")).reindex(index).ffill()
    if d2.empty or d10.empty:
        return pd.Series(0.0, index=index)

    curve = (d10 - d2).reindex(index).ffill()
    d2_mom = d2.diff(3).reindex(index).fillna(0.0)
    curve_mom = curve.diff(3).reindex(index).fillna(0.0)

    boost = pd.Series(0.0, index=index)
    # Only when macro recession probability is already high and front-end is topping.
    trigger = (macro > 0.55) & (market > 0.10) & (d2_mom <= 0.0) & (curve_mom > 0.05)
    boost += np.where(trigger, 0.25, 0.0)
    # Remove boost quickly if front-end re-accelerates or curve reflattens.
    boost += np.where((d2_mom > 0.10) | (curve_mom < 0.0), -0.20, 0.0)
    # Avoid over-boost when curve is already very steep.
    boost += np.where(curve > 1.25, -0.08, 0.0)
    return boost.clip(-0.25, 0.30)


def _build_rotator_signal(leading: pd.Series, coincident: pd.Series,
                          guardrail: pd.Series,
                          yields: dict[str, pd.Series] | None,
                          iceberg_threshold: float,
                          sinking_threshold: float,
                          confirm_periods: int,
                          confirm_sink: int,
                          reentry_level: float,
                          reentry_confirm: int) -> tuple[pd.Series, pd.Series]:
    """Return continuous tilt and guardrail-capped flag across history."""
    idx = leading.index.intersection(coincident.index)
    if len(idx) < 3:
        return pd.Series(dtype=float), pd.Series(dtype=float)
    lead = leading.reindex(idx).ffill()
    coin = coincident.reindex(idx).ffill()
    g = guardrail.reindex(idx).fillna(0.0)

    macro = _macro_tilt_component(
        lead,
        coin,
        iceberg_threshold=iceberg_threshold,
        sinking_threshold=sinking_threshold,
        confirm_periods=confirm_periods,
        confirm_sink=confirm_sink,
        reentry_level=reentry_level,
        reentry_confirm=reentry_confirm,
    )
    market = _market_tilt_component(idx, yields)
    convexity_boost = _convexity_boost_component(idx, yields, macro, market)

    # State-dependent blend: market sleeve dominates more in RISK_ON, while
    # macro core dominates once contraction risk is established.
    risk_off_mode = (macro > 0.10)
    w_market = pd.Series(np.where(risk_off_mode, 0.35, 0.65), index=idx)
    combined = (1.0 - w_market) * macro + w_market * market + convexity_boost

    # Require persistent macro+market agreement before allowing positive ramps.
    agree = ((macro > 0.12) & (market > 0.05)).astype(int)
    agree_streak = agree.groupby((agree == 0).cumsum()).cumsum()
    gated = combined.copy()
    for i in range(1, len(gated)):
        prior = float(gated.iloc[i - 1])
        cur = float(gated.iloc[i])
        if cur > prior and cur > 0 and int(agree_streak.iloc[i]) < 2:
            gated.iloc[i] = prior

    raw = gated.clip(-1.0, 1.0)

    capped = ((raw > 0) & (g > 0)).astype(float)
    # Guardrail: do not allow long-duration tilt while policy/inflation are still hostile.
    guarded = pd.Series(np.where(capped > 0, np.minimum(raw, -0.05), raw), index=idx)
    # Light smoothing for continuity while keeping faster entry than prior setup.
    tilt = guarded.ewm(span=2, adjust=False).mean().clip(-1.0, 1.0)
    return tilt, capped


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
                   iceberg_threshold: float = ICEBERG_THRESHOLD,
                   sinking_threshold: float = SINKING_THRESHOLD,
                   confirm_periods: int = CONFIRM_PERIODS,
                   confirm_sink: int = CONFIRM_SINK,
                   reentry_level: float = REENTRY_LEVEL,
                   reentry_confirm: int = REENTRY_CONFIRM,
                   min_hold_months: int = MIN_HOLD_MONTHS,
                   ema_span: int = EMA_SPAN) -> ZebergResult | None:
    """Run the full Zeberg / Zeberg–Salomon analysis over the KPI results."""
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

    iceberg = lei < iceberg_threshold and lei_slope < 0
    sinking = coi < sinking_threshold

    phase = _track_phase(leading, coincident)
    meta = PHASE_META[phase]

    guardrail = _guardrail_series(common, results, yields, external)
    tilt_series, guardrail_capped = _build_rotator_signal(
        leading.reindex(common),
        coincident.reindex(common),
        guardrail,
        yields,
        iceberg_threshold=iceberg_threshold,
        sinking_threshold=sinking_threshold,
        confirm_periods=confirm_periods,
        confirm_sink=confirm_sink,
        reentry_level=reentry_level,
        reentry_confirm=reentry_confirm,
    )
    target_duration = _duration_target_from_tilt(tilt_series)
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
