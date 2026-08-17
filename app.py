"""Macro Business-Cycle Dashboard for Bond Traders.

Run with:
    streamlit run app.py

Requires a FRED API key (free): https://fredaccount.stlouisfed.org/apikeys
Provide it via .streamlit/secrets.toml (FRED_API_KEY = "...") or the sidebar.
"""

from __future__ import annotations

import math
import dataclasses
from datetime import datetime

import numpy as np
import pandas as pd
import streamlit as st

from src.config.indicators import (
    CATEGORY_ORDER,
    CURVE_SPREADS,
    INDICATORS,
    MARKET_TICKERS,
    YIELD_CURVE,
    YIELD_BY_ID,
)
from src.data import fred_client, store
from src.data import service, treasury_api
from src.analysis import quant
from src.analysis.business_cycle import detect_cycle, PHASES
from src.analysis.bond_outlook import build_outlook
from src.analysis.zeberg import (
    analyze_zeberg, ICEBERG_THRESHOLD, SINKING_THRESHOLD, PHASE_META,
    BASE_DURATION, FLOOR_DURATION, HOSTILITY_INFL_LO,
)
from src.analysis.bond_portfolio import build_recommendation, BUCKETS, compute_risk
from src.analysis.recession_model import fit_recession_model
from src.analysis.conviction import compute_regime
from src.analysis.diagnostics import signal_hit_rate
from src.analysis.montecarlo import simulate_duration_fan
from src.analysis.trades import SCENARIO_PRESETS, run_scenarios, run_custom_scenario, rv_ideas, reprice_parallel
from src.analysis.backtest import backtest_rotator
from src.notifications.emailer import send_email_alert
from src.ui import charts

st.set_page_config(
    page_title="Macro Cycle Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# --------------------------------------------------------------------------- #
# Data loading — persistent store first, network only when stale
# --------------------------------------------------------------------------- #
# A short in-session cache keeps reruns instant; the persistent store in
# ``service`` governs when the network is actually hit (via ``max_age_hours``).
@st.cache_data(ttl=60 * 5, show_spinner="Loading macro indicators…")
def load_kpis(api_key: str, start: str, max_age_hours: float,
              realtime_end: str | None = None
              ) -> tuple[dict[str, pd.Series], dict[str, str]]:
    ids = [ind.series_id for ind in INDICATORS]
    return service.get_fred_many(
        ids,
        api_key,
        start,
        max_age_hours,
        realtime_start=realtime_end,
        realtime_end=realtime_end,
    )


@st.cache_data(ttl=60 * 5, show_spinner="Loading treasury yields…")
def load_yields(api_key: str, start: str, max_age_hours: float,
                realtime_end: str | None = None
                ) -> dict[str, pd.Series]:
    ids = ([yp.series_id for yp in YIELD_CURVE] + [s["id"] for s in CURVE_SPREADS]
           + ["DFII10", "DFII5", "THREEFYTP10", "T10YIE"])
    data, _ = service.get_fred_many(
        ids,
        api_key,
        start,
        max_age_hours,
        realtime_start=realtime_end,
        realtime_end=realtime_end,
    )
    return data


@st.cache_data(ttl=60 * 5, show_spinner="Loading cross-asset market data…")
def load_market(max_age_hours: float) -> pd.DataFrame:
    return service.get_market(period="5y", max_age_hours=max_age_hours)


@st.cache_data(ttl=60 * 5, show_spinner="Loading rates ETF flow proxies…")
def load_flow_market(max_age_hours: float) -> pd.DataFrame:
    return service.get_market(
        tickers=["TLT", "IEF", "SHY", "BIL"],
        period="2y",
        max_age_hours=max_age_hours,
    )


@st.cache_data(ttl=60 * 5, show_spinner="Loading nowcast signals…")
def load_nowcast(api_key: str, start: str, max_age_hours: float,
                 realtime_end: str | None = None
                 ) -> tuple[dict[str, pd.Series], dict[str, str]]:
    ids = ["WEI", "SAHMREALTIME"]
    return service.get_fred_many(
        ids,
        api_key,
        start,
        max_age_hours,
        realtime_start=realtime_end,
        realtime_end=realtime_end,
    )


@st.cache_data(ttl=60 * 5, show_spinner="Loading policy/positioning/global datasets…")
def load_external_data(api_key: str, start: str, max_age_hours: float
                       ) -> tuple[dict[str, pd.Series], dict[str, str]]:
    ids = [
        # Policy path and front-end rates
        "SOFR", "SOFR30DAYAVG", "SOFR90DAYAVG", "DFEDTARU", "DFEDTARL",
        "DGS3MO", "DGS6MO", "DGS1", "DGS2",
        # Positioning and flow proxies
        "TREAST", "RRPONTSYD", "WALCL", "WTREGEN",
        # Global 10Y government yields (OECD harmonised)
        "IRLTLT01USM156N", "IRLTLT01DEM156N", "IRLTLT01JPM156N", "IRLTLT01GBM156N",
    ]
    return service.get_fred_many(ids, api_key, start, max_age_hours)


@st.cache_data(ttl=60 * 10, show_spinner="Loading Treasury auction analytics…")
def load_auction_data() -> pd.DataFrame:
    return treasury_api.fetch_recent_auctions(limit=60)


@st.cache_data(ttl=60 * 30, show_spinner="Loading vintage snapshot…")
def load_vintage_snapshot(api_key: str, start: str, as_of: str):
    """Fetch KPI/yield/external series as they were known on ``as_of`` (ALFRED vintage)."""
    kpi_ids = [i.series_id for i in INDICATORS]
    y_ids = ([yp.series_id for yp in YIELD_CURVE] + [s["id"] for s in CURVE_SPREADS] + ["T10YIE"])
    ext_ids = ["SOFR", "DFEDTARU", "DFEDTARL"]
    kpi_raw, _ = service.get_fred_many(kpi_ids, api_key, start, 24.0,
                                       realtime_start=as_of, realtime_end=as_of)
    y_raw, _ = service.get_fred_many(y_ids, api_key, start, 24.0,
                                     realtime_start=as_of, realtime_end=as_of)
    e_raw, _ = service.get_fred_many(ext_ids, api_key, start, 24.0,
                                     realtime_start=as_of, realtime_end=as_of)
    return kpi_raw, y_raw, e_raw


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _latest_value(series: pd.Series | None) -> float:
    if series is None or series.empty:
        return float("nan")
    return float(series.iloc[-1])


def _value_asof(series: pd.Series | None, days_ago: int) -> float:
    if series is None or series.empty:
        return float("nan")
    cutoff = series.index[-1] - pd.Timedelta(days=days_ago)
    sub = series[series.index <= cutoff]
    return float(sub.iloc[-1]) if not sub.empty else float("nan")


def _value_at(series: pd.Series | None, when: pd.Timestamp) -> float:
    """Last observation on or before ``when``.

    Returns NaN if there is no data at/before ``when`` **or** if ``when`` lies
    beyond the last available observation (i.e. the date is in the future and
    the value does not exist yet).
    """
    if series is None or series.empty:
        return float("nan")
    if when > series.index[-1]:
        return float("nan")
    sub = series[series.index <= when]
    return float(sub.iloc[-1]) if not sub.empty else float("nan")


def _fmt(x: float, dp: int = 2) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:,.{dp}f}"


def _rdylgn(val, vmin: float = -2.5, vmax: float = 2.5) -> str:
    """Red→yellow→green background CSS for a value (no matplotlib needed)."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    t = max(0.0, min(1.0, (float(val) - vmin) / (vmax - vmin)))
    if t < 0.5:
        f = t / 0.5
        r, g, b = 0.85 + 0.10 * f, 0.25 + 0.65 * f, 0.25 + 0.10 * f
    else:
        f = (t - 0.5) / 0.5
        r, g, b = 0.95 - 0.75 * f, 0.90 - 0.18 * f, 0.35
    return f"background-color: rgba({int(r*255)},{int(g*255)},{int(b*255)},0.55); color:#111;"


def _recency_reliability(results: dict, stale_days: int = 14) -> tuple[float, pd.DataFrame]:
    """Return reliability score (0-1) and per-series freshness table.

    Reliability is based on *source refresh recency* (cache last_fetched), not
    macro observation dates, because many series are inherently monthly or
    quarterly and would look stale even when freshly synced.
    """
    now = pd.Timestamp.utcnow().tz_localize(None)
    rows = []
    ages = []

    def _ts_to_utc_naive(ts_like) -> pd.Timestamp | pd.NaT:
        ts = pd.to_datetime(ts_like, errors="coerce", utc=True)
        if pd.isna(ts):
            return pd.NaT
        return ts.tz_localize(None)

    for res in results.values():
        sid = res.indicator.series_id
        meta = store.get_latest_meta(sid)
        fetched = _ts_to_utc_naive(meta.get("last_fetched") if meta else None)

        if not pd.isna(fetched):
            age = float(max(0.0, (now - fetched).total_seconds() / 86400.0))
            stamp = fetched
            basis = "Source refresh"
        else:
            # Fallback for edge cases where cache metadata is unavailable.
            s = res.transformed
            if s is None or s.dropna().empty:
                age = float(stale_days * 3)
                stamp = pd.NaT
                basis = "Missing data"
            else:
                stamp = _ts_to_utc_naive(s.dropna().index[-1])
                age = float(max(0.0, (now - stamp).total_seconds() / 86400.0))
                basis = "Observation date"

        ages.append(age)
        rows.append({
            "Series": res.indicator.name,
            "As-of": stamp.date() if not pd.isna(stamp) else pd.NaT,
            "Age (days)": age,
            "Basis": basis,
        })

    if not ages:
        return 0.0, pd.DataFrame(columns=["Series", "As-of", "Age (days)"])

    # Linear penalty after stale_days; >= 2*stale_days is treated as fully stale.
    penalties = [min(1.0, max(0.0, (a - stale_days) / max(1.0, stale_days))) for a in ages]
    reliability = float(max(0.0, min(1.0, 1.0 - float(np.mean(penalties)))))
    return reliability, pd.DataFrame(rows).sort_values("Age (days)")


def _download_csv(df: pd.DataFrame, filename: str, key: str,
                  label: str = "⬇ Download CSV") -> None:
    """Render a one-click CSV download button for a dataframe."""
    if df is None or getattr(df, "empty", True):
        return
    try:
        st.download_button(label, df.to_csv(index=False).encode("utf-8"),
                           file_name=filename, mime="text/csv", key=key)
    except Exception:
        pass


def _signal_divergence(z) -> tuple[bool, str]:
    """Detect leading vs coincident divergence and return an explanation."""
    lead, coin = z.leading, z.coincident
    lead_up = z.leading_slope > 0
    if lead > 0.1 and coin < -0.3:
        return True, (
            f"⚠️ **Signal conflict — leading vs coincident diverge.** Leading composite is "
            f"**above** equilibrium ({lead:+.2f}σ{', rising' if lead_up else ''}) while coincident "
            f"is still **deeply negative** ({coin:+.2f}σ) — a classic **late-contraction / "
            "early-recovery** setup. The high macro recession reading is *backward-looking* "
            "(driven by the lagging coincident trough); leading indicators — and usually the yield "
            "curve — point to improvement ahead. Weight duration-extension signals accordingly."
        )
    if lead < -0.3 and coin > 0.1:
        return True, (
            f"⚠️ **Signal conflict — leading vs coincident diverge.** Leading composite has rolled "
            f"**below** equilibrium ({lead:+.2f}σ) while coincident is still **positive** "
            f"({coin:+.2f}σ) — an **early-slowdown** setup. Current activity looks fine but forward "
            "momentum has turned; the coincident read lags the deterioration leading is flagging."
        )
    return False, ""


def _render_exec_summary(zeberg, cycle, outlook, curve_prob, rel) -> None:
    """Compact 4-bullet executive summary at the top of the Overview."""
    if zeberg is not None:
        z = zeberg.state
        phase, mstate, seq_prob = z.phase, z.market_state, z.recession_prob
        try:
            tgt = float(zeberg.target_duration.iloc[-1])
            tilt = float(zeberg.tilt_series.iloc[-1])
            capped = bool(zeberg.guardrail_capped.iloc[-1] > 0)
        except Exception:
            tgt, tilt, capped = float("nan"), 0.0, False
        if capped:
            dur_txt = f"**defensive ~{tgt:.1f}y** — policy/inflation guardrail active (long duration capped)"
        elif tilt > 0.1:
            dur_txt = f"**long-duration bias ~{tgt:.1f}y**"
        elif tilt < -0.1:
            dur_txt = f"**reduced duration ~{tgt:.1f}y**"
        else:
            dur_txt = f"**neutral ~{tgt:.1f}y**"
        rec_txt = f"{seq_prob:.0f}% macro-sequencing" + (
            f" vs {curve_prob:.0f}% curve model" if curve_prob is not None else "")
        regime_line = f"**Regime:** {phase} · market state {mstate}  ·  recession odds {rec_txt}"
    else:
        rec_txt = f"{cycle.recession_prob:.0f}%"
        dur_txt = "see Bond Outlook tab"
        regime_line = f"**Regime:** {cycle.phase}  ·  recession odds {rec_txt}"

    rel_flag = " — ⚠️ **stale, refresh before acting**" if rel < 0.6 else ""
    try:
        container = st.container(border=True)
    except TypeError:  # older streamlit
        container = st.container()
    with container:
        st.markdown("#### 📌 Executive summary")
        st.markdown(
            f"- {regime_line}\n"
            f"- **Duration stance:** {dur_txt}\n"
            f"- **Long end:** {outlook.long.bias.lower()} ({outlook.long.conviction.lower()} "
            f"conviction)  ·  **curve:** {outlook.curve_bias}\n"
            f"- **Data reliability:** {rel*100:.0f}%{rel_flag}"
        )


def _render_conviction(regime) -> None:
    """Render the overall regime score + conviction meter with a breakdown."""
    score = regime.score
    if score >= 0.1:
        color, arrow = "green", "▲"
    elif score <= -0.1:
        color, arrow = "red", "▼"
    else:
        color, arrow = "orange", "▬"
    st.markdown(
        f"**Overall regime:** :{color}[{regime.label}] {arrow}  ·  conviction "
        f"**{regime.conviction_label}** ({regime.conviction*100:.0f}%)"
    )
    cc1, cc2 = st.columns(2)
    with cc1:
        st.progress(min(1.0, max(0.0, (score + 1.0) / 2.0)),
                    text=f"Regime score {score:+.2f}  (−1 contraction … +1 expansion)")
    with cc2:
        st.progress(min(1.0, max(0.0, regime.conviction)),
                    text=f"Conviction {regime.conviction*100:.0f}%")
    st.caption(regime.note)
    if regime.components:
        with st.expander("Signal breakdown", expanded=False):
            cdf = pd.DataFrame(
                [{"Signal": n, "Sub-score": v} for n, v in regime.components]
            )
            st.dataframe(
                cdf.style.format({"Sub-score": "{:+.2f}"})
                .map(lambda v: _rdylgn(v, -1, 1) if isinstance(v, (int, float)) else "",
                     subset=["Sub-score"]),
                use_container_width=True, height=240,
            )
            st.caption("Sub-scores oriented so **+ = expansion / risk-on**, **− = contraction / risk-off**.")


def _briefing_markdown(zeberg, cycle, outlook, regime, curve_prob, rel) -> str:
    """Build a shareable one-page markdown briefing of the current read."""
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    out = [f"# Macro Cycle Briefing — {now}", "", "## Regime"]
    if zeberg is not None:
        z = zeberg.state
        try:
            tgt = float(zeberg.target_duration.iloc[-1])
            tilt = float(zeberg.tilt_series.iloc[-1])
        except Exception:
            tgt, tilt = float("nan"), 0.0
        out.append(f"- Cycle phase: **{z.phase}** · market state **{z.market_state}**")
        out.append(f"- Recession odds: {z.recession_prob:.0f}% macro-sequencing"
                   + (f" / {curve_prob:.0f}% yield-curve model" if curve_prob is not None else ""))
        out.append(f"- Duration stance: target ~{tgt:.1f}y (tilt {tilt:+.2f})")
    else:
        out.append(f"- Cycle phase: **{cycle.phase}** · recession odds {cycle.recession_prob:.0f}%")
    out.append(f"- Overall regime score: {regime.score:+.2f} ({regime.label}); "
               f"conviction {regime.conviction*100:.0f}% ({regime.conviction_label})")
    out += ["", "## Bond outlook",
            f"- Short end (≤2Y): {outlook.short.bias} ({outlook.short.conviction} conviction)",
            f"- Long end (10Y+): {outlook.long.bias} ({outlook.long.conviction} conviction)",
            f"- Curve: {outlook.curve_bias}",
            f"- Summary: {outlook.summary}",
            "", "## Data quality", f"- Reliability: {rel*100:.0f}%",
            "", "_Educational / heuristic tool — not investment advice._"]
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Settings (gear popover — no persistent sidebar)
# --------------------------------------------------------------------------- #
def settings_panel() -> tuple[str | None, str, float, dict, str | None, dict]:
    """FRED key, cache controls, and advanced options (collapsed)."""
    _pop = getattr(st, "popover", None)
    container = (_pop("⚙️", use_container_width=False)
                 if _pop else st.expander("⚙️ Settings", expanded=False))
    with container:
        stored = fred_client.resolve_api_key()
        key_input = st.text_input(
            "FRED API key", value="", type="password",
            placeholder="stored in secrets.toml or paste here",
            help="Free key: https://fredaccount.stlouisfed.org/apikeys",
        )
        api_key = key_input.strip() or stored
        if api_key:
            st.success("FRED key detected." if stored and not key_input else "Using provided key.")
        else:
            st.warning("Enter a FRED API key to load data.")

        start_year = st.slider("History start year", 1980, datetime.now().year - 2, 1995)
        start = f"{start_year}-01-01"
        max_age = st.slider("Data freshness (hours)", 1, 168, 12)

        c1, c2 = st.columns(2)
        if c1.button("↻ Refresh stale", use_container_width=True):
            st.cache_data.clear()
            st.rerun()
        if c2.button("⟲ Force refetch", use_container_width=True):
            store.clear()
            st.cache_data.clear()
            st.rerun()
        info = store.summary()
        if info["series"]:
            last = info["last_fetched"]
            last_txt = last[:16].replace("T", " ") if last else "—"
            st.caption(f"{info['series']} series · {info['observations']:,} pts · {last_txt} UTC")
        else:
            st.caption("Local store empty.")

        with st.expander("Advanced", expanded=False):
            st.markdown("**Vintage (ALFRED)**")
            use_vintage = st.checkbox("Point-in-time vintage", value=False)
            vintage_date = st.date_input("As-of date", value=datetime.utcnow().date(),
                                         disabled=not use_vintage)
            realtime_end = vintage_date.strftime("%Y-%m-%d") if use_vintage else None

            st.markdown("**Composite weights**")
            lead_w = st.slider("Leading ×", 0.0, 2.0, 1.0, 0.1, key="cust_lead")
            coin_w = st.slider("Coincident ×", 0.0, 2.0, 1.0, 0.1, key="cust_coin")
            lag_w = st.slider("Lagging ×", 0.0, 2.0, 1.0, 0.1, key="cust_lag")
            excluded = st.multiselect("Exclude indicators",
                                      options=[i.name for i in INDICATORS],
                                      default=[], key="cust_excl")
            if excluded or (lead_w, coin_w, lag_w) != (1.0, 1.0, 1.0):
                st.caption(f"{len(excluded)} excluded · L{lead_w:.1f}/C{coin_w:.1f}/Lg{lag_w:.1f}")
            custom = {
                "layer_mult": {"leading": lead_w, "coincident": coin_w, "lagging": lag_w},
                "excluded": set(excluded),
            }

            st.markdown("**Email alerts**")
            secret_email = st.secrets.get("EMAIL", {}) if hasattr(st, "secrets") else {}
            email_enabled = st.checkbox("Enable alerts",
                                        value=bool(secret_email.get("enabled", False)))
            if email_enabled:
                smtp_host = st.text_input("SMTP host",
                                          value=str(secret_email.get("smtp_host", "")),
                                          placeholder="smtp.gmail.com")
                smtp_port = st.number_input("SMTP port", min_value=1, max_value=65535,
                                            value=int(secret_email.get("smtp_port", 587)), step=1)
                use_tls = st.checkbox("STARTTLS", value=bool(secret_email.get("use_tls", True)))
                use_ssl = st.checkbox("SSL", value=bool(secret_email.get("use_ssl", False)))
                username = st.text_input("Username", value=str(secret_email.get("username", "")))
                password_input = st.text_input("Password", value="", type="password")
                from_email = st.text_input("From", value=str(secret_email.get("from_email", "")))
                to_email = st.text_input("To", value=str(secret_email.get("to_email", "")))
                cooldown_min = st.slider("Cooldown (min)", 15, 1440,
                                         int(secret_email.get("cooldown_min", 240)), 15)
            else:
                smtp_host, smtp_port, use_tls, use_ssl = "", 587, True, False
                username, password_input, from_email, to_email, cooldown_min = "", "", "", "", 240
            email_cfg = {
                "enabled": email_enabled,
                "smtp_host": smtp_host, "smtp_port": int(smtp_port),
                "use_tls": use_tls, "use_ssl": use_ssl,
                "username": username,
                "password": password_input or str(secret_email.get("password", "")),
                "from_email": from_email, "to_email": to_email,
                "cooldown_min": int(cooldown_min),
            }

    return api_key, start, float(max_age), email_cfg, realtime_end, custom


def _customize_indicators(base, custom):
    """Apply user layer-weight multipliers and exclusions to the indicator set."""
    if not custom:
        return list(base)
    excluded = custom.get("excluded", set())
    lm = custom.get("layer_mult", {})
    out = []
    for ind in base:
        if ind.name in excluded:
            continue
        m = lm.get(ind.cycle_role, 1.0)
        out.append(ind if m == 1.0 else dataclasses.replace(ind, weight=ind.weight * m))
    return out


# --------------------------------------------------------------------------- #
# Tabs
# --------------------------------------------------------------------------- #
def tab_overview(results, cycle, outlook, yields, zeberg, nowcast,
                 max_age_hours: float, email_cfg: dict, rec_model=None):
    curve_prob = rec_model.current_prob if (rec_model is not None and rec_model.ok) else None
    _rec_help = (
        "Macro-sequencing estimate, consistent with the cycle phase (leading/"
        "coincident composites). 'Curve model' is the independent calibrated "
        "10Y-3M probit; the two diverge when the curve has re-steepened but "
        "coincident activity is still weak (or vice-versa)."
    )
    rel, _ = _recency_reliability(results, stale_days=max(7, int(max_age_hours // 24) + 3))
    _render_exec_summary(zeberg, cycle, outlook, curve_prob, rel)

    # Overall regime & conviction — blends phase, both recession odds, nowcasts.
    _wei = _latest_value(nowcast.get("WEI")) if nowcast else float("nan")
    _sahm = _latest_value(nowcast.get("SAHMREALTIME")) if nowcast else float("nan")
    _seq_prob = zeberg.state.recession_prob if zeberg is not None else cycle.recession_prob
    _lead_v = zeberg.state.leading if zeberg is not None else cycle.growth_score
    _coin_v = zeberg.state.coincident if zeberg is not None else None
    _regime = compute_regime(
        _lead_v, _coin_v, _seq_prob, curve_prob,
        sahm=(None if math.isnan(_sahm) else _sahm),
        wei=(None if math.isnan(_wei) else _wei),
        reliability=rel,
    )
    _render_conviction(_regime)

    _brief = _briefing_markdown(zeberg, cycle, outlook, _regime, curve_prob, rel)
    st.download_button("⬇ Download briefing (.md)", _brief.encode("utf-8"),
                       file_name="macro_briefing.md", mime="text/markdown", key="dl_brief")

    if rel < 0.6:
        st.warning(
            f"🗄️ **Data reliability {rel*100:.0f}%** — several sources have not been refreshed recently. Use "
            "**↻ Refresh stale** in the sidebar before acting on this read."
        )
    if zeberg is not None:
        _diverging, _div_msg = _signal_divergence(zeberg.state)
        if _diverging:
            st.warning(_div_msg)
    if zeberg is not None:
        z = zeberg.state
        state_color = "red" if z.market_state.endswith("RISK_OFF") else (
            "green" if z.market_state.endswith("RISK_ON") else "orange")
        st.markdown(
            f"### Zeberg cycle phase: :{state_color}[{z.phase}] "
            f"· market state :{state_color}[{z.market_state}]"
        )
        badges = []
        if z.iceberg_event:
            badges.append("🧊 **Iceberg** — leading composite below the −0.3 threshold and falling")
        if z.sinking_event:
            badges.append("🚢 **Sinking** — coincident composite below the −0.5 threshold")
        if badges:
            box = st.error if z.sinking_event else st.warning
            box("  \n".join(badges))

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Leading (LEI)", f"{z.leading:+.2f}σ", delta=f"{z.leading_slope:+.2f} slope")
        c2.metric("Coincident (COI)", f"{z.coincident:+.2f}σ", delta=f"{z.coincident_slope:+.2f} slope")
        c3.metric("Recession probability", f"{z.recession_prob:.0f}%",
                  delta=(f"curve model: {curve_prob:.0f}%" if curve_prob is not None else None),
                  delta_color="off", help=_rec_help)
        c4.metric("Inflation (lagging)", f"{cycle.inflation_score:+.2f}σ",
                  help="Inflation is a lagging confirmation, not a phase driver.")
        c5.metric("Data reliability", f"{rel*100:.0f}%",
                  help="Refresh-based overlay: recently synced sources increase reliability.")
        st.info(z.blurb)
    else:
        meta = PHASES[cycle.phase]
        st.markdown(f"### Current regime: :{'green' if cycle.growth_score>0 else 'orange'}[{cycle.phase}]")
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Growth momentum", f"{cycle.growth_score:+.2f}σ")
        c2.metric("Inflation momentum", f"{cycle.inflation_score:+.2f}σ")
        c3.metric("Recession probability", f"{cycle.recession_prob:.0f}%",
                  delta=(f"curve model: {curve_prob:.0f}%" if curve_prob is not None else None),
                  delta_color="off", help=_rec_help)
        c4.metric("Signal confidence", f"{cycle.confidence*100:.0f}%")
        c5.metric("Data reliability", f"{rel*100:.0f}%",
                  help="Refresh-based overlay: recently synced sources increase reliability.")
        st.info(meta["blurb"])

    left, right = st.columns([1.1, 1])
    with left:
        if zeberg is not None:
            st.plotly_chart(
                charts.zeberg_composite_chart(
                    zeberg.leading_series, zeberg.coincident_series,
                    zeberg.lagging_series, zeberg.switch_events,
                    ICEBERG_THRESHOLD, SINKING_THRESHOLD),
                use_container_width=True, key="ov_zeberg_composite",
            )
        else:
            st.plotly_chart(charts.cycle_clock(cycle), use_container_width=True,
                            key="ov_cycle_clock")
    with right:
        prob = zeberg.state.recession_prob if zeberg is not None else cycle.recession_prob
        st.plotly_chart(
            charts.gauge(prob, "Recession Probability", threshold=50),
            use_container_width=True, key="ov_recession_gauge",
        )
        if curve_prob is not None:
            st.caption(
                f"Gauge = macro-sequencing estimate ({prob:.0f}%). Independent "
                f"yield-curve model (12m-ahead): **{curve_prob:.0f}%**. "
                "A large gap means the curve and the activity data disagree."
            )
        st.markdown(f"**Secondary view (Investment Clock):** {cycle.phase}")
        st.caption(f"Cycle drivers: {', '.join(cycle.drivers)}")

    st.markdown("---")
    st.markdown("#### 🎯 Bond outlook summary")
    st.markdown(outlook.summary)
    oc1, oc2, oc3 = st.columns(3)
    with oc1:
        st.markdown(f"**Short end (≤2Y)**\n\n{outlook.short.bias} · {outlook.short.conviction} conviction")
    with oc2:
        st.markdown(f"**Long end (10Y+)**\n\n{outlook.long.bias} · {outlook.long.conviction} conviction")
    with oc3:
        st.markdown(f"**Curve**\n\n{outlook.curve_bias}")
    if zeberg is not None:
        st.caption(f"Zeberg–Salomon positioning: {zeberg.state.bonds}")
    else:
        st.caption(f"Favored positioning: {cycle.favored}")

    st.markdown("---")
    st.markdown("#### 🚨 Nowcast & alerts")
    wei = nowcast.get("WEI") if nowcast is not None else None
    sahm = nowcast.get("SAHMREALTIME") if nowcast is not None else None
    wei_latest = _latest_value(wei)
    sahm_latest = _latest_value(sahm)
    wei_asof = wei.dropna().index[-1].date() if wei is not None and not wei.dropna().empty else None
    sahm_asof = sahm.dropna().index[-1].date() if sahm is not None and not sahm.dropna().empty else None

    nc1, nc2, nc3 = st.columns(3)
    nc1.metric("WEI (weekly growth)", _fmt(wei_latest),
               help="Weekly Economic Index; near/under 0 suggests weak growth momentum.")
    nc2.metric("Sahm realtime", _fmt(sahm_latest),
               help="Sahm rule proxy; >= 0.50 has historically aligned with recession onset.")
    nc3.metric("Confidence overlay", f"{(cycle.confidence * rel) * 100:.0f}%",
               help="Signal confidence multiplied by recency reliability.")

    alerts: list[tuple[str, str]] = []
    if not math.isnan(sahm_latest):
        if sahm_latest >= 0.50:
            alerts.append(("red", f"Sahm trigger active ({sahm_latest:.2f} >= 0.50): labor deterioration consistent with recession regime."))
        elif sahm_latest >= 0.35:
            alerts.append(("orange", f"Sahm watch ({sahm_latest:.2f}): labor momentum deteriorating."))
        else:
            alerts.append(("green", f"Sahm benign ({sahm_latest:.2f} < 0.35)."))

    if not math.isnan(wei_latest):
        if wei_latest < -1.0:
            alerts.append(("red", f"WEI weak ({wei_latest:.2f}): sharp below-trend growth signal."))
        elif wei_latest < 0.0:
            alerts.append(("orange", f"WEI soft ({wei_latest:.2f}): sub-trend growth momentum."))
        else:
            alerts.append(("green", f"WEI positive ({wei_latest:.2f}): above-trend growth nowcast."))

    # Extended regime thresholds (composite, recession odds, curve inversion).
    if zeberg is not None and not math.isnan(zeberg.state.coincident):
        _coin = zeberg.state.coincident
        if _coin < -1.0:
            alerts.append(("red", f"Coincident composite deeply negative ({_coin:+.2f}σ < −1.0): contraction underway."))
        elif _coin < -0.5:
            alerts.append(("orange", f"Coincident composite below −0.5 ({_coin:+.2f}σ): activity weakening (Sinking)."))
    _rec_seq = zeberg.state.recession_prob if zeberg is not None else cycle.recession_prob
    if not math.isnan(_rec_seq):
        if _rec_seq > 50:
            alerts.append(("red", f"Recession probability elevated ({_rec_seq:.0f}% macro-sequencing)."))
        elif _rec_seq > 25:
            alerts.append(("orange", f"Recession probability building ({_rec_seq:.0f}% macro-sequencing)."))
    _slope = _latest_value(yields.get("T10Y3M")) if yields else float("nan")
    if not math.isnan(_slope) and _slope < 0:
        alerts.append(("orange", f"Yield curve inverted (10Y−3M {_slope:+.2f}pp): classic recession lead signal."))

    if rel < 0.6:
        alerts.append(("orange", "Data reliability degraded: stale inputs reduce conviction."))

    for severity, msg in alerts:
        if severity == "red":
            st.error(msg)
        elif severity == "orange":
            st.warning(msg)
        else:
            st.success(msg)

    if email_cfg.get("enabled", False):
        red_alerts = [msg for sev, msg in alerts if sev == "red"]
        if red_alerts:
            alert_key = "|".join(red_alerts)
            now_ts = datetime.utcnow().timestamp()
            cooldown = max(15, int(email_cfg.get("cooldown_min", 240))) * 60
            last_key = st.session_state.get("email_alert_key")
            last_ts = float(st.session_state.get("email_alert_sent_ts", 0.0))
            ready = (alert_key != last_key) or ((now_ts - last_ts) >= cooldown)
            if ready:
                subject = "Macro dashboard alert: high-severity nowcast signal"
                body = (
                    "High-severity alerts detected in Macro Business-Cycle Dashboard\n\n"
                    f"Time (UTC): {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}\n"
                    f"WEI: {_fmt(wei_latest)}\n"
                    f"Sahm realtime: {_fmt(sahm_latest)}\n"
                    f"Confidence overlay: {(cycle.confidence * rel) * 100:.0f}%\n\n"
                    "Alerts:\n- " + "\n- ".join(red_alerts)
                )
                ok, info = send_email_alert(email_cfg, subject, body)
                if ok:
                    st.session_state["email_alert_key"] = alert_key
                    st.session_state["email_alert_sent_ts"] = now_ts
                    st.caption("Email notification sent for current high-severity alerts.")
                else:
                    st.warning(f"Email notification failed: {info}")
            else:
                mins_left = int(max(0.0, (cooldown - (now_ts - last_ts)) / 60.0))
                st.caption(f"Email alert cooldown active ({mins_left} min remaining).")

    st.caption(
        f"As-of dates — WEI: {wei_asof or 'n/a'} · Sahm: {sahm_asof or 'n/a'}. "
        "Alerts are heuristic and for research only."
    )


def tab_kpis(results):
    st.markdown("### Macro KPIs — quantitative scan")
    df = quant.results_to_frame(results)
    if df.empty:
        st.warning("No KPI data available.")
        return

    cats = ["All"] + CATEGORY_ORDER
    pick = st.selectbox("Filter by category", cats)
    view = df if pick == "All" else df[df["Category"] == pick]

    st.dataframe(
        view.style.format({
            "Latest": "{:,.2f}", "Z-score": "{:+.2f}", "Pctile": "{:.0f}",
            "3m Δ": "{:+.2f}", "12m Δ": "{:+.2f}",
        }).map(_rdylgn, subset=["Z-score"]),
        use_container_width=True,
        height=460,
    )
    _download_csv(view, "macro_kpis.csv", key="dl_kpis")

    st.markdown("---")
    st.markdown("#### 🔍 Detailed evaluation")
    names = [results[k].indicator.name for k in results]
    sel = st.selectbox("Select an indicator", names)
    res = next(r for r in results.values() if r.indicator.name == sel)

    dc1, dc2 = st.columns([1.4, 1])
    with dc1:
        st.plotly_chart(charts.kpi_line_with_bands(res), use_container_width=True,
                        key=f"kpi_line_{res.indicator.series_id}")
    with dc2:
        st.metric(res.indicator.name, f"{_fmt(res.latest)} {res.indicator.units}",
                  delta=f"{res.latest - res.prev:+.2f}" if not math.isnan(res.prev) else None)
        st.markdown(
            f"- **Z-score:** {res.zscore:+.2f}σ\n"
            f"- **Percentile:** {_fmt(res.percentile,0)}\n"
            f"- **3m / 6m / 12m Δ:** {_fmt(res.chg_3m)} / {_fmt(res.chg_6m)} / {_fmt(res.chg_12m)}\n"
            f"- **Trend:** {res.direction_arrow} {res.trend}\n"
            f"- **Zeberg layer:** {res.indicator.layer} ({res.indicator.cycle_role})\n"
            f"- **Assessment:** {res.assessment}"
        )
    st.success(res.evaluation)
    if res.indicator.meaning:
        st.markdown(f"**What it means:** {res.indicator.meaning}")
    st.caption(res.indicator.description)


def tab_yields(yields):
    st.markdown("### Yields & curves")

    latest = {yp.series_id: _latest_value(yields.get(yp.series_id)) for yp in YIELD_CURVE}
    prior = {yp.series_id: _value_asof(yields.get(yp.series_id), 30) for yp in YIELD_CURVE}

    st.plotly_chart(
        charts.yield_curve_chart(YIELD_CURVE, latest, prior, "1M ago"),
        use_container_width=True, key="yc_curve",
    )

    # Key level metrics
    cols = st.columns(6)
    show = ["DGS3MO", "DGS2", "DGS5", "DGS10", "DGS30"]
    for col, sid in zip(cols, show):
        yp = YIELD_BY_ID.get(sid)
        cur, pre = latest.get(sid), prior.get(sid)
        delta = (cur - pre) if (cur == cur and pre == pre) else None
        col.metric(yp.label if yp else sid, f"{_fmt(cur)}%",
                   delta=f"{delta:+.2f}pp" if delta is not None else None)
    spread_2s10s = latest.get("DGS10", float("nan")) - latest.get("DGS2", float("nan"))
    cols[5].metric("10Y-2Y", f"{_fmt(spread_2s10s)}pp")

    st.markdown("---")
    hist = {sid: yields.get(sid) for sid in ["DGS3MO", "DGS2", "DGS10", "DGS30"]}
    labels = {yp.series_id: yp.label for yp in YIELD_CURVE}
    st.plotly_chart(charts.yield_history_chart(hist, labels), use_container_width=True,
                    key="yc_history")

    st.markdown("---")
    st.markdown("#### Curve spreads (recession signals)")
    for spec in CURVE_SPREADS:
        s = yields.get(spec["id"])
        if s is not None and not s.empty:
            recent = s[s.index >= s.index[-1] - pd.Timedelta(days=365 * 8)]
            monthly = recent.resample("ME").last().dropna()
            st.plotly_chart(charts.spread_chart(monthly, spec["label"]),
                            use_container_width=True, key=f"yc_spread_{spec['id']}")

    # 3D surface
    st.markdown("---")
    st.markdown("#### Yield curve surface")
    surface = _build_surface(yields)
    if surface is not None:
        df_s, maturities = surface
        st.plotly_chart(charts.curve_surface(df_s, maturities), use_container_width=True,
                        key="yc_surface")
    else:
        st.caption("Insufficient overlapping data for the surface.")

    # 10Y decomposition: real yield + breakeven, and term premium
    st.markdown("---")
    st.markdown("#### 10Y nominal yield decomposition")
    nom = _latest_value(yields.get("DGS10"))
    real = _latest_value(yields.get("DFII10"))
    be = _latest_value(yields.get("T10YIE"))
    tp = _latest_value(yields.get("THREEFYTP10"))
    dc1, dc2, dc3, dc4 = st.columns(4)
    dc1.metric("10Y nominal", f"{_fmt(nom)}%")
    dc2.metric("Real yield (10Y TIPS)", f"{_fmt(real)}%",
               help="DFII10 — the inflation-protected real yield.")
    dc3.metric("Breakeven inflation", f"{_fmt(be)}%",
               help="T10YIE — market-implied 10Y average inflation.")
    dc4.metric("Term premium (ACM)", f"{_fmt(tp)}%",
               help="THREEFYTP10 — compensation for interest-rate risk over expected short rates.")
    if not (math.isnan(real) or math.isnan(be)):
        st.caption(
            f"Nominal ≈ real + breakeven: {_fmt(real)}% + {_fmt(be)}% = {_fmt(real+be)}% "
            f"(vs observed {_fmt(nom)}%). A selloff led by **real yields** signals a "
            "growth/policy repricing; one led by **breakevens** signals inflation; one led "
            "by the **term premium** signals supply / risk-premium — each calls for a "
            "different trade."
        )


def _build_surface(yields):
    frames = {}
    for yp in YIELD_CURVE:
        s = yields.get(yp.series_id)
        if s is None or s.empty:
            continue
        frames[yp.maturity_years] = s
    if len(frames) < 4:
        return None
    df = pd.DataFrame(frames).sort_index()
    df = df.resample("ME").last().dropna(how="all")
    df = df.tail(60).interpolate(limit_direction="both")
    if df.empty:
        return None
    maturities = sorted(frames.keys())
    df = df[maturities]
    return df, maturities


def tab_outlook(cycle, outlook, results):
    st.markdown("### Bond & yield outlook")
    st.markdown(outlook.summary)
    st.caption(f"Regime playbook: {cycle.favored}")

    st.markdown("---")
    for seg in (outlook.short, outlook.long):
        color = "green" if "Lower" in seg.bias else ("red" if "Higher" in seg.bias else "gray")
        st.markdown(f"#### {seg.segment} — :{color}[{seg.bias}]  ·  {seg.conviction} conviction")
        st.progress(min(1.0, abs(seg.score) / 2.0),
                    text=f"Directional score {seg.score:+.2f} (+ = higher yields)")
        for r in seg.rationale:
            st.markdown(f"- {r}")
        st.markdown("")

    st.markdown("---")
    st.markdown(f"#### Curve shape: {outlook.curve_bias}")
    st.info(outlook.curve_note)

    st.markdown("---")
    st.markdown("#### Signal contributors")
    rows = [
        {"Indicator": r.indicator.name, "Category": r.indicator.category,
         "Role": r.indicator.cycle_role, "Signal (econ)": r.signal_score,
         "Trend": f"{r.direction_arrow} {r.trend}"}
        for r in results.values()
    ]
    contrib = pd.DataFrame(rows).sort_values("Signal (econ)")
    st.dataframe(
        contrib.style.format({"Signal (econ)": "{:+.2f}"})
        .map(_rdylgn, subset=["Signal (econ)"]),
        use_container_width=True, height=420,
    )


def tab_cross_asset(market: pd.DataFrame):
    st.markdown("### Cross-asset context")
    if market is None or market.empty:
        st.warning("Market data unavailable (yfinance download failed or offline).")
        return

    cols = st.columns(min(3, len(market.columns)))
    for i, ticker in enumerate(market.columns):
        s = market[ticker].dropna()
        if s.empty:
            continue
        cur = s.iloc[-1]
        prev = s.iloc[-min(len(s), 22)]
        chg = (cur / prev - 1) * 100 if prev else float("nan")
        cols[i % len(cols)].metric(
            MARKET_TICKERS.get(ticker, ticker), f"{cur:,.2f}",
            delta=f"{chg:+.1f}% (1M)" if not math.isnan(chg) else None,
        )

    st.markdown("---")
    norm = market.dropna().apply(lambda c: c / c.iloc[0] * 100 if c.iloc[0] else c)
    norm = norm.rename(columns=MARKET_TICKERS)
    import plotly.graph_objects as go
    fig = go.Figure()
    for col in norm.columns:
        fig.add_trace(go.Scatter(x=norm.index, y=norm[col], mode="lines", name=col))
    fig.update_layout(template="plotly_dark", height=420,
                      title="Cross-asset performance (rebased = 100)",
                      margin=dict(l=10, r=10, t=50, b=10),
                      legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig, use_container_width=True, key="ca_perf")


def _build_policy_path_proxy(external: dict[str, pd.Series]) -> pd.DataFrame:
    points = [
        ("3M", 0.25, "DGS3MO"),
        ("6M", 0.50, "DGS6MO"),
        ("1Y", 1.00, "DGS1"),
        ("2Y", 2.00, "DGS2"),
    ]
    fed_upper = _latest_value(external.get("DFEDTARU"))
    fed_lower = _latest_value(external.get("DFEDTARL"))
    if math.isnan(fed_upper) or math.isnan(fed_lower):
        spot = _latest_value(external.get("SOFR"))
    else:
        spot = 0.5 * (fed_upper + fed_lower)

    rows = []
    for label, years, sid in points:
        node = _latest_value(external.get(sid))
        if math.isnan(node):
            continue
        rows.append(
            {
                "Tenor": label,
                "Years": years,
                "Implied rate (%)": node,
                "Implied change vs spot (bp)": (node - spot) * 100.0 if not math.isnan(spot) else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def tab_externals(external: dict[str, pd.Series], auctions: pd.DataFrame, flow_market: pd.DataFrame):
    st.markdown("### External datasets: policy path, positioning, supply, and global rates")

    st.markdown("#### 1) Market-implied policy path")
    path = _build_policy_path_proxy(external)
    c1, c2, c3 = st.columns(3)
    c1.metric("SOFR", f"{_fmt(_latest_value(external.get('SOFR')))}%")
    c2.metric("Fed target upper", f"{_fmt(_latest_value(external.get('DFEDTARU')))}%")
    c3.metric("Fed target lower", f"{_fmt(_latest_value(external.get('DFEDTARL')))}%")
    if path.empty:
        st.caption("Policy-path proxy unavailable for the selected history window.")
    else:
        import plotly.graph_objects as go

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=path["Years"],
                y=path["Implied rate (%)"],
                mode="lines+markers",
                name="Treasury-curve implied path",
            )
        )
        fig.update_layout(
            template="plotly_dark",
            height=320,
            margin=dict(l=10, r=10, t=30, b=10),
            xaxis_title="Horizon (years)",
            yaxis_title="Rate (%)",
        )
        st.plotly_chart(fig, use_container_width=True, key="ext_policy_path")
        st.dataframe(
            path.style.format(
                {
                    "Implied rate (%)": "{:.2f}",
                    "Implied change vs spot (bp)": "{:+.0f}",
                }
            ),
            use_container_width=True,
        )

    st.markdown("---")
    st.markdown("#### 2) Positioning and flow context")
    prow = []
    for sid, label in [
        ("TREAST", "Foreign holdings of US Treasuries (TIC proxy)"),
        ("RRPONTSYD", "Overnight RRP usage"),
        ("WTREGEN", "Treasury General Account"),
        ("WALCL", "Fed balance sheet"),
    ]:
        s = external.get(sid)
        if s is None or s.dropna().empty:
            continue
        cur = float(s.dropna().iloc[-1])
        prev = float(s.dropna().iloc[-2]) if len(s.dropna()) > 1 else float("nan")
        delta = cur - prev if not math.isnan(prev) else float("nan")
        prow.append({"Series": label, "Latest": cur, "1-step delta": delta})
    if prow:
        ptab = pd.DataFrame(prow)
        st.dataframe(
            ptab.style.format({"Latest": "{:.2f}", "1-step delta": "{:+.2f}"}),
            use_container_width=True,
        )
    else:
        st.caption("Positioning/flow proxies unavailable from FRED in the current environment.")

    if flow_market is not None and not flow_market.empty:
        rows = []
        for ticker in flow_market.columns:
            px = flow_market[ticker].dropna()
            if len(px) < 30:
                continue
            ret_1m = (px.iloc[-1] / px.iloc[-22] - 1.0) * 100.0
            rows.append({"ETF": ticker, "1M return (%)": ret_1m})
        if rows:
            st.caption("Rates ETF tape (return-based flow proxy)")
            st.dataframe(pd.DataFrame(rows).style.format({"1M return (%)": "{:+.2f}"}), use_container_width=True)

    st.markdown("---")
    st.markdown("#### 3) Treasury supply and auction analytics")
    if auctions is None or auctions.empty:
        st.caption("Auction feed unavailable right now.")
    else:
        ac1, ac2, ac3 = st.columns(3)
        if "offering_amount" in auctions.columns:
            total_offered = float(auctions["offering_amount"].dropna().head(20).sum())
            ac1.metric("Offered (latest 20)", f"${total_offered/1e9:,.1f}bn")
        if "bid_to_cover_ratio" in auctions.columns:
            bt = float(auctions["bid_to_cover_ratio"].dropna().head(20).mean())
            ac2.metric("Avg bid-to-cover", f"{bt:.2f}")
        if "tail" in auctions.columns:
            tail = float(auctions["tail"].dropna().head(20).mean()) if not auctions["tail"].dropna().empty else float("nan")
            ac3.metric("Avg tail", _fmt(tail, 3))

        show_cols = [c for c in ["auction_date", "security_type", "security_term", "offering_amount", "bid_to_cover_ratio", "high_yield", "tail"] if c in auctions.columns]
        shown = auctions[show_cols].copy().head(30)
        st.dataframe(
            shown.style.format(
                {
                    "offering_amount": "${:,.0f}",
                    "bid_to_cover_ratio": "{:.2f}",
                    "high_yield": "{:.3f}",
                    "tail": "{:.3f}",
                },
                na_rep="—",
            ),
            use_container_width=True,
            height=360,
        )

    st.markdown("---")
    st.markdown("#### 4) Global rates context (Bunds, JGBs, Gilts)")
    gl_map = {
        "IRLTLT01USM156N": "US 10Y",
        "IRLTLT01DEM156N": "Germany 10Y (Bund)",
        "IRLTLT01JPM156N": "Japan 10Y (JGB)",
        "IRLTLT01GBM156N": "UK 10Y (Gilt)",
    }
    gl_cols = {label: external[sid].dropna() for sid, label in gl_map.items() if sid in external and not external[sid].dropna().empty}
    if not gl_cols:
        st.caption("Global 10Y series unavailable.")
        return

    gdf = pd.DataFrame(gl_cols).dropna(how="all").sort_index()
    if gdf.empty:
        st.caption("Global 10Y series unavailable.")
        return

    gc = st.columns(min(4, len(gdf.columns)))
    for i, col in enumerate(gdf.columns):
        s = gdf[col].dropna()
        cur = float(s.iloc[-1])
        prev = float(s.iloc[-2]) if len(s) > 1 else float("nan")
        gc[i % len(gc)].metric(col, f"{cur:.2f}%", delta=f"{(cur-prev):+.2f}pp" if not math.isnan(prev) else None)

    import plotly.graph_objects as go

    fig = go.Figure()
    for col in gdf.columns:
        fig.add_trace(go.Scatter(x=gdf.index, y=gdf[col], mode="lines", name=col))
    fig.update_layout(
        template="plotly_dark",
        height=360,
        margin=dict(l=10, r=10, t=30, b=10),
        yaxis_title="Yield (%)",
    )
    st.plotly_chart(fig, use_container_width=True, key="ext_global_rates")


def tab_zeberg(zeberg, results, yields, market, external, rec_model=None):
    st.markdown("### 🧊 Zeberg Business-Cycle Model & Zeberg–Salomon Rotator")
    if zeberg is None:
        st.warning("Not enough overlapping history to build the composite indices.")
        return

    z = zeberg.state
    state_color = "red" if z.market_state.endswith("RISK_OFF") else (
        "green" if z.market_state.endswith("RISK_ON") else "orange")

    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(f"**Phase**\n\n:{state_color}[{z.phase}]")
    c2.markdown(f"**Market state**\n\n:{state_color}[{z.market_state}]")
    c3.markdown(f"**Iceberg**\n\n{'🧊 ACTIVE' if z.iceberg_event else '—'}")
    c4.markdown(f"**Sinking**\n\n{'🚢 ACTIVE' if z.sinking_event else '—'}")

    st.info(z.blurb)
    st.markdown(f"**Bond implication:** {z.bonds}")

    st.plotly_chart(
        charts.zeberg_composite_chart(
            zeberg.leading_series, zeberg.coincident_series,
            zeberg.lagging_series, zeberg.switch_events,
            ICEBERG_THRESHOLD, SINKING_THRESHOLD),
        use_container_width=True, key="zb_composite",
    )

    st.markdown("#### Continuous duration target & guardrail")
    tdf = pd.DataFrame({
        "Target duration (years)": zeberg.target_duration,
        "Tilt": zeberg.tilt_series,
        "Guardrail capped": zeberg.guardrail_capped,
    }).dropna(how="all")
    if not tdf.empty:
        import plotly.graph_objects as go

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=tdf.index,
            y=tdf["Target duration (years)"],
            mode="lines",
            name="Target duration",
            line=dict(color="#4C8BF5", width=2.5),
        ))
        caps = tdf[tdf["Guardrail capped"] > 0.5]
        if not caps.empty:
            fig.add_trace(go.Scatter(
                x=caps.index,
                y=caps["Target duration (years)"],
                mode="markers",
                name="Guardrail capped",
                marker=dict(color="#e74c3c", size=7),
            ))
        fig.update_layout(
            template="plotly_dark",
            height=300,
            margin=dict(l=10, r=10, t=30, b=10),
            yaxis_title="Duration (years)",
            legend=dict(orientation="h", y=-0.2),
        )
        st.plotly_chart(fig, use_container_width=True, key="zb_target_duration")
        cap_now = bool(float(tdf["Guardrail capped"].iloc[-1]) > 0.5)
        if cap_now:
            st.warning("Duration capped: front-end/policy/inflation guardrail is active.")
        else:
            st.success("Guardrail not active: duration extension is currently allowed.")

    st.plotly_chart(charts.zeberg_phase_bar(z), use_container_width=True,
                    key="zb_phase_bar")

    lc, rc = st.columns(2)
    with lc:
        st.markdown("**Leading composite drivers**")
        st.caption(", ".join(z.drivers_leading) or "—")
    with rc:
        st.markdown("**Coincident composite drivers**")
        st.caption(", ".join(z.drivers_coincident) or "—")

    if rec_model is not None and rec_model.ok:
        st.markdown("---")
        st.markdown("#### Calibrated recession probability (probit on 10Y-3M vs USREC)")
        mc1, mc2, mc3, mc4 = st.columns(4)
        mc1.metric("12m-ahead prob", f"{rec_model.current_prob:.0f}%")
        mc2.metric("Curve slope", f"{rec_model.latest_spread:+.2f}pp")
        mc3.metric("AUC", f"{rec_model.auc:.2f}", help="Discrimination vs realised NBER recessions (1.0 = perfect).")
        mc4.metric("Brier score", f"{rec_model.brier:.3f}", help="Calibration error, lower is better.")
        st.plotly_chart(
            charts.line_chart(rec_model.prob_series,
                              "Fitted 12m-ahead recession probability (%)", "%"),
            use_container_width=True, key="zb_recession_probit",
        )
        st.caption(
            f"Logistic regression fit on {rec_model.n_obs} monthly observations since 1982. "
            "This replaces the earlier hand-scored point system with a genuine calibrated "
            "probability (Estrella–Mishkin approach)."
        )

    st.markdown("---")
    st.markdown("#### RISK_ON ↔ RISK_OFF switch history")
    if zeberg.switch_events:
        d2, d10, d20 = yields.get("DGS2"), yields.get("DGS10"), yields.get("DGS20")
        rows = []
        for ev in zeberg.switch_events:
            when = pd.to_datetime(ev["date"])
            later = when + pd.DateOffset(years=1)
            rows.append({
                "Date": when.date(),
                "Switched to": ev["to_state"],
                "Trigger": ev["reason"],
                "2Y": _value_at(d2, when),
                "10Y": _value_at(d10, when),
                "20Y": _value_at(d20, when),
                "2Y +1y": _value_at(d2, later),
                "10Y +1y": _value_at(d10, later),
                "20Y +1y": _value_at(d20, later),
            })
        ev_df = pd.DataFrame(rows).iloc[::-1]
        st.dataframe(
            ev_df.style.format({
                "2Y": "{:.2f}", "10Y": "{:.2f}", "20Y": "{:.2f}",
                "2Y +1y": "{:.2f}", "10Y +1y": "{:.2f}", "20Y +1y": "{:.2f}",
            }, na_rep="—"),
            use_container_width=True, height=300,
        )
        st.caption(
            "Yields (%) at the switch date and one year later — a quick read on whether "
            "the RISK_OFF (long-duration) / RISK_ON call was subsequently validated by "
            "falling / rising yields. '—' means less than a year has elapsed."
        )
    else:
        st.caption("No regime switches over the loaded history.")

    st.markdown("---")
    st.markdown("#### Zeberg-Salomon rotator backtest")
    bc_mode, bc_cost = st.columns(2)
    risk_on_mode = bc_mode.selectbox(
        "RISK_ON sleeve mode",
        options=["treasury", "equity"],
        index=0,
        help="treasury = always-invested rates sleeve; equity = blend in S&P proxy when duration target is very low.",
        key="zb_backtest_mode",
    )
    tx_cost_bp = bc_cost.slider(
        "Turnover cost (bp)",
        min_value=0.0,
        max_value=10.0,
        value=2.0,
        step=0.5,
        key="zb_backtest_cost",
    )
    bt = backtest_rotator(
        target_duration=zeberg.target_duration,
        tilt=zeberg.tilt_series,
        yields=yields,
        market=market,
        risk_on_mode=risk_on_mode,
        tx_cost_bp=float(tx_cost_bp),
    )
    if bt is None or bt.equity.empty:
        st.caption("Insufficient yield history to run the rotator backtest.")
    else:
        st.plotly_chart(
            charts.yield_history_chart(
                {col: bt.equity[col] for col in bt.equity.columns},
                {col: col for col in bt.equity.columns},
            ),
            use_container_width=True,
            key="zb_rotator_equity",
        )
        st.dataframe(
            bt.stats.style.format({
                "CAGR": "{:.2f}%", "Vol": "{:.2f}%", "Sharpe": "{:.2f}", "MaxDD": "{:.2f}%",
            }),
            use_container_width=True,
        )
        bc1, bc2, bc3 = st.columns(3)
        bc1.metric("Sample", f"{bt.n_months} months")
        bc2.metric("Avg strat return in RISK_OFF", f"{bt.avg_riskoff_ret:.2f}%")
        bc3.metric("Avg strat return in RISK_ON", f"{bt.avg_riskon_ret:.2f}%")
        st.caption(f"Annual turnover: {bt.turnover_annual*100:.1f}% · transaction cost model: {tx_cost_bp:.1f}bp per full turnover unit.")

        if bt.split_stats is not None and not bt.split_stats.empty:
            st.markdown("##### In-sample / out-of-sample split (pre-2010 vs post-2010)")
            st.dataframe(
                bt.split_stats.style.format({
                    "Pre-2010 Sharpe": "{:.2f}",
                    "Post-2010 Sharpe": "{:.2f}",
                    "Pre-2010 CAGR": "{:.2f}%",
                    "Post-2010 CAGR": "{:.2f}%",
                    "Pre-2010 MaxDD": "{:.2f}%",
                    "Post-2010 MaxDD": "{:.2f}%",
                }),
                use_container_width=True,
                height=230,
            )

        if bt.returns is not None and not bt.returns.empty and "Strategy" in bt.returns.columns:
            bm_cols = [c for c in bt.returns.columns if c != "Strategy"]
            if bm_cols:
                rb1, rb2 = st.columns([1.2, 1])
                ref_bm = rb1.selectbox("Excess-return benchmark", bm_cols, index=0, key="zb_excess_bm")
                roll_m = rb2.slider("Rolling window (months)", 6, 60, 24, 1, key="zb_excess_roll")

                ex = bt.returns["Strategy"].reindex(bt.returns.index).fillna(0.0) - bt.returns[ref_bm].reindex(bt.returns.index).fillna(0.0)
                # Rolling compounded excess return.
                rolling_ex = (1.0 + ex).rolling(int(roll_m)).apply(np.prod, raw=True) - 1.0
                import plotly.graph_objects as go

                ex_fig = go.Figure()
                ex_fig.add_trace(go.Scatter(
                    x=rolling_ex.index,
                    y=rolling_ex.values * 100.0,
                    mode="lines",
                    name=f"Rolling {roll_m}m excess",
                    line=dict(color="#4C8BF5", width=2),
                ))
                ex_fig.add_hline(y=0.0, line=dict(color="#aaa", width=1, dash="dot"))
                ex_fig.update_layout(
                    template="plotly_dark",
                    title=f"Strategy rolling excess return vs {ref_bm}",
                    height=300,
                    margin=dict(l=10, r=10, t=40, b=10),
                    yaxis_title="Excess return (%)",
                    showlegend=False,
                )
                st.plotly_chart(ex_fig, use_container_width=True, key="zb_rolling_excess")

        if bt.trade_log is not None and not bt.trade_log.empty:
            st.markdown("##### Trade attribution (duration-on episodes)")
            th1, th2, th3 = st.columns(3)
            th1.metric("Trade count", f"{len(bt.trade_log)}")
            th2.metric("Validated hit-rate", f"{bt.hit_rate:.0f}%")
            med_pnl = float(bt.trade_log["P&L (%)"].median()) if "P&L (%)" in bt.trade_log else float("nan")
            th3.metric("Median trade P&L", f"{med_pnl:+.2f}%" if not math.isnan(med_pnl) else "n/a")
            st.dataframe(
                bt.trade_log.style.format({
                    "P&L (%)": "{:+.2f}%",
                    "Benchmark P&L (%)": "{:+.2f}%",
                    "Excess vs benchmark (%)": "{:+.2f}%",
                }),
                use_container_width=True,
                height=260,
            )
        st.caption(
            "Backtest uses a continuous always-invested Treasury duration target with "
            "carry + roll-down + duration/convexity terms and turnover-aware costs. "
            "Interpret as directional validation, not exact implementable PnL."
        )

        with st.expander("Parameter sensitivity (Sharpe)", expanded=False):
            infl_los = [2.25, 2.5, 2.75]
            fe_scales = [0.2, 0.3, 0.4]
            rows = []
            for lo in infl_los:
                for fe in fe_scales:
                    zt = analyze_zeberg(
                        results,
                        yields=yields,
                        external=external,
                        hostility_infl_lo=lo,
                        hostility_fe_scale=fe,
                    )
                    if zt is None:
                        continue
                    bts = backtest_rotator(
                        target_duration=zt.target_duration,
                        tilt=zt.tilt_series,
                        yields=yields,
                        market=market,
                        risk_on_mode=risk_on_mode,
                        tx_cost_bp=float(tx_cost_bp),
                    )
                    sharpe = float("nan")
                    if bts is not None and "Strategy" in bts.stats.index:
                        sharpe = float(bts.stats.loc["Strategy", "Sharpe"])
                    rows.append(
                        {
                            "Inflation floor (%)": lo,
                            "Front-end scale (pp/3m)": fe,
                            "Strategy Sharpe": sharpe,
                        }
                    )
            if rows:
                sdf = pd.DataFrame(rows).sort_values("Strategy Sharpe", ascending=False)
                st.dataframe(
                    sdf.style.format({"Iceberg threshold": "{:.2f}", "Strategy Sharpe": "{:.2f}"}),
                    use_container_width=True,
                    height=210,
                )
            else:
                st.caption("Sensitivity grid unavailable for current data window.")

    st.caption(
        "Independent implementation of publicly described Zeberg Macro Navigation "
        "Framework™ / Zeberg–Salomon Protocol™ concepts. Not affiliated with or "
        "endorsed by Henrik Zeberg / Swissblock. Educational use only."
    )


def tab_diagnostics(results, cycle, zeberg, nowcast, rec_model, max_age_hours, api_key, start):
    st.markdown("### 🔬 Model diagnostics")
    st.caption(
        "Indicator contributions to the composites, the blended regime read, and the leading "
        "signal's historical skill vs NBER recessions. Educational / in-sample."
    )
    curve_prob = rec_model.current_prob if (rec_model is not None and rec_model.ok) else None
    rel, _ = _recency_reliability(results, stale_days=max(7, int(max_age_hours // 24) + 3))

    # ---- 1) Composite contributions by layer -----------------------------
    st.markdown("#### Composite contributions")
    role_map = {"leading": "Leading", "coincident": "Coincident", "lagging": "Lagging"}
    rows = []
    for r in results.values():
        ind = r.indicator
        w = getattr(ind, "weight", 1.0)
        rows.append({
            "Layer": role_map.get(ind.cycle_role, ind.cycle_role),
            "Indicator": ind.name,
            "Weight": w,
            "Latest z (dir-aligned)": r.signal_score,
            "Trend": f"{r.direction_arrow} {r.trend}",
            "Contribution": r.signal_score * w,
        })
    cdf = pd.DataFrame(rows)
    layer_pick = st.selectbox("Layer", ["Leading", "Coincident", "Lagging", "All"],
                              index=0, key="diag_layer")
    view = cdf if layer_pick == "All" else cdf[cdf["Layer"] == layer_pick]
    view = view.sort_values("Contribution")
    st.dataframe(
        view.style.format({"Weight": "{:.2f}", "Latest z (dir-aligned)": "{:+.2f}",
                           "Contribution": "{:+.2f}"})
        .map(lambda v: _rdylgn(v, -1.5, 1.5) if isinstance(v, (int, float)) else "",
             subset=["Latest z (dir-aligned)", "Contribution"]),
        use_container_width=True, height=380,
    )
    _download_csv(view, "composite_contributions.csv", key="dl_diag_contrib")

    # ---- 2) Regime & conviction breakdown --------------------------------
    st.markdown("---")
    st.markdown("#### Regime & conviction breakdown")
    wei = _latest_value(nowcast.get("WEI")) if nowcast else float("nan")
    sahm = _latest_value(nowcast.get("SAHMREALTIME")) if nowcast else float("nan")
    seq = zeberg.state.recession_prob if zeberg is not None else cycle.recession_prob
    lead_v = zeberg.state.leading if zeberg is not None else cycle.growth_score
    coin_v = zeberg.state.coincident if zeberg is not None else None
    regime = compute_regime(lead_v, coin_v, seq, curve_prob,
                            sahm=None if math.isnan(sahm) else sahm,
                            wei=None if math.isnan(wei) else wei, reliability=rel)
    rc1, rc2, rc3 = st.columns(3)
    rc1.metric("Regime score", f"{regime.score:+.2f}", help="−1 contraction … +1 expansion")
    rc2.metric("Regime label", regime.label)
    rc3.metric("Conviction", f"{regime.conviction*100:.0f}% ({regime.conviction_label})")
    bdf = pd.DataFrame([{"Signal": n, "Sub-score": v} for n, v in regime.components])
    if not bdf.empty:
        st.dataframe(
            bdf.style.format({"Sub-score": "{:+.2f}"})
            .map(lambda v: _rdylgn(v, -1, 1) if isinstance(v, (int, float)) else "",
                 subset=["Sub-score"]),
            use_container_width=True,
        )
    st.caption(regime.note)

    # ---- 3) Leading-signal skill vs NBER recessions ----------------------
    st.markdown("---")
    st.markdown("#### Leading-signal skill vs NBER recessions")
    if zeberg is None or not api_key:
        st.caption("Needs the Zeberg composite and a FRED key (for USREC).")
        return
    try:
        usrec = fred_client.fetch_series("USREC", api_key, start="1960-01-01")
    except Exception:
        usrec = None
    if usrec is None or usrec.dropna().empty:
        st.caption("USREC unavailable — cannot compute the historical hit-rate.")
        return
    hr = signal_hit_rate(zeberg.leading_series, usrec, threshold=ICEBERG_THRESHOLD)
    h1, h2, h3, h4 = st.columns(4)
    h1.metric("Precision", f"{hr.precision:.0f}%",
              help=f"Share of the {hr.n_crossings} Iceberg crossings followed by a recession within 12m.")
    h2.metric("Recall", f"{hr.recall:.0f}%",
              help=f"Share of the {hr.n_recessions} recessions flagged by a prior crossing (within 18m).")
    h3.metric("Avg lead", f"{hr.avg_lead_months:.0f} mo" if hr.avg_lead_months == hr.avg_lead_months else "n/a")
    h4.metric("Median lead", f"{hr.median_lead_months:.0f} mo" if hr.median_lead_months == hr.median_lead_months else "n/a")
    st.caption(
        f"'Iceberg' = leading composite crossing below {ICEBERG_THRESHOLD}. Sample since composite "
        f"start: {hr.n_crossings} crossings, {hr.n_recessions} recession onsets. In-sample, educational."
    )

    # ---- 4) Compare to a past vintage (point-in-time) --------------------
    st.markdown("---")
    st.markdown("#### Compare to a past vintage (point-in-time)")
    st.caption(
        "Re-runs the model on data **as it was known N months ago** (ALFRED vintage) and shows "
        "what has changed since. 'Now' uses latest-revised data."
    )
    cvc1, cvc2 = st.columns([1, 1])
    months_ago = cvc1.selectbox("Months ago", [3, 6, 12, 24], index=1, key="diag_vintage_m")
    run_cmp = cvc2.button("Run comparison", key="diag_vintage_run")
    if run_cmp:
        as_of = (pd.Timestamp.today() - pd.DateOffset(months=int(months_ago))).strftime("%Y-%m-%d")
        try:
            vk, vy, ve = load_vintage_snapshot(api_key, start, as_of)
            v_res = quant.analyze_all(list(INDICATORS), vk)
            v_z = analyze_zeberg(v_res, yields=vy, external=ve) if v_res else None
        except Exception as exc:  # noqa: BLE001
            v_z = None
            st.caption(f"Vintage comparison unavailable: {exc}")
        if v_z is None:
            st.caption("Not enough vintage data to rebuild the composite for that date.")
        else:
            now_dur = float(zeberg.target_duration.iloc[-1])
            then_dur = float(v_z.target_duration.iloc[-1])
            rows = [
                {"Metric": "Leading composite (σ)", "Now": zeberg.state.leading, "Then": v_z.state.leading},
                {"Metric": "Coincident composite (σ)", "Now": zeberg.state.coincident, "Then": v_z.state.coincident},
                {"Metric": "Recession prob (macro %)", "Now": zeberg.state.recession_prob, "Then": v_z.state.recession_prob},
                {"Metric": "Target duration (y)", "Now": now_dur, "Then": then_dur},
            ]
            vdf = pd.DataFrame(rows)
            vdf["Δ"] = vdf["Now"] - vdf["Then"]
            st.dataframe(
                vdf.style.format({"Now": "{:.2f}", "Then": "{:.2f}", "Δ": "{:+.2f}"})
                .map(lambda v: _rdylgn(v, -3, 3) if isinstance(v, (int, float)) else "", subset=["Δ"]),
                use_container_width=True,
            )
            st.caption(
                f"Phase **{v_z.state.phase}** (vintage {as_of}) → **{zeberg.state.phase}** (now). "
                "Vintage = first-release data as known then; differences also reflect revisions."
            )


def tab_guide(results, zeberg=None, yields=None):
    st.markdown("### 📚 Methodology & indicator guide")

    st.markdown(
        "#### The Zeberg approach: respect the sequence\n"
        "The economy oscillates around a long-term growth **equilibrium line**. "
        "Recessions are not random shocks — they are *phase transitions* that "
        "unfold in a consistent order. The core discipline is to weight indicators "
        "by **when they move**, not to treat them as equal:\n\n"
        "1. **Leading indicators turn first.** Interest-rate-sensitive activity "
        "(housing, new orders, yield spreads, credit, sentiment) weakens while "
        "headline growth still looks fine. When the leading composite crosses "
        "below equilibrium, that is the **🧊 Iceberg event** — the hull is breached, "
        "a recession is coming, but not immediately.\n"
        "2. **Coincident indicators confirm.** Employment, industrial production and "
        "real income roll over next. When the coincident composite crosses below "
        "equilibrium, that is the **🚢 Sinking event** — contraction is underway.\n"
        "3. **Lagging indicators respond last.** Inflation peaks late and often keeps "
        "falling into the downturn; policy pivots only after the fact. This is why "
        "**inflation must not be used to identify the phase** — it confirms the "
        "aftermath. It is the classic error that leaves central banks 'behind the curve.'\n"
    )

    st.markdown(
        "#### The duration rotator (guardrail-defensive overlay)\n"
        "The phase read above is **cycle context**. The **tradeable signal** is a US-Treasury "
        "**duration** model, rebuilt to beat the market on a risk-adjusted basis:\n\n"
        f"- **Default long duration** (~{BASE_DURATION:.0f}y, the 10Y) to harvest the term "
        "premium and the secular trend — being long duration is hard to beat over the cycle.\n"
        f"- **Step aside to the front end** (~{FLOOR_DURATION:.0f}y) **only when the "
        "policy/inflation guardrail is hostile**: core inflation clearly above the 2% target "
        f"(> ~{HOSTILITY_INFL_LO:.1f}%) **and** the 2Y is still rising (the Fed is tightening). "
        "This is the edge — it dodges the duration disasters of hiking-into-inflation regimes "
        "(e.g. 2022) instead of buying them.\n"
        "- **RISK_OFF** = long-duration bias (tilt > 0); **RISK_ON** = defensive / short the "
        "front end (tilt < 0, guardrail active).\n\n"
        "Backtested (excess return over T-bills, 1-month signal lag, transaction costs) it "
        "**beats buy-and-hold 10Y on Sharpe, CAGR and drawdown** and dominates it out-of-sample "
        "(post-2010). See the **🧊 Zeberg Cycle** tab backtest and `riskonoff_requirements.md` "
        "for the full evidence and acceptance tests. The older 'equities in RISK_ON, long bonds "
        "in RISK_OFF' framing has been retired — it sat in cash most of the time and underperformed."
    )

    st.markdown(
        "#### Two recession probabilities — read them together\n"
        "- **Macro-sequencing odds** move with the leading/coincident composites and are "
        "**consistent with the cycle phase** shown on the Overview. They drive the bond outlook "
        "and portfolio tilt.\n"
        "- **Yield-curve model odds** are an independent, calibrated 10Y-3M probit (Estrella–"
        "Mishkin). They are shown as a **cross-check**, not used to overwrite the phase. A large "
        "gap means the curve and the activity data disagree (e.g. a re-steepened curve against "
        "still-weak coincident data) — informative, not a bug."
    )

    # ---- Model & Evidence (consolidated) ---------------------------------
    st.markdown("---")
    st.markdown("#### 🔬 Model & evidence (at a glance)")
    st.markdown(
        "- **Composites:** transform → direction-align → trailing z-score → EMA smooth → "
        "quality / lead-time-weighted mean (per-series weights listed below).\n"
        "- **Duration signal:** guardrail-defensive overlay — long by default, cut on hostile "
        "policy/inflation.\n"
        "- **Recession odds:** macro-sequencing (phase-consistent) **and** a calibrated 10Y-3M "
        "probit cross-check (AUC / Brier on the Zeberg tab).\n"
        "- **Portfolio:** duration buckets with DV01, key-rate duration, convexity and 1y VaR/ES.\n"
    )
    if zeberg is not None and yields:
        try:
            _bt = backtest_rotator(target_duration=zeberg.target_duration,
                                   tilt=zeberg.tilt_series, yields=yields, tx_cost_bp=2.0)
        except Exception:
            _bt = None
        if _bt is not None and not _bt.stats.empty and "Strategy" in _bt.stats.index:
            keep = [r for r in ["Strategy", "Buy-and-hold 10Y", "Always belly (6y)"]
                    if r in _bt.stats.index]
            ev = _bt.stats.loc[keep, ["CAGR", "Vol", "Sharpe", "MaxDD"]]
            st.markdown("**Duration-rotator backtest** — excess-return Sharpe, 1-month signal lag, after costs:")
            st.dataframe(
                ev.style.format({"CAGR": "{:.2f}%", "Vol": "{:.2f}%",
                                 "Sharpe": "{:.2f}", "MaxDD": "{:.2f}%"}),
                use_container_width=True,
            )
            st.caption(
                f"Sample {_bt.n_months} months · annual turnover {_bt.turnover_annual*100:.0f}%. "
                "Full spec, acceptance criteria and tests: `riskonoff_requirements.md` and "
                "`tests/test_riskonoff.py`."
            )

    st.markdown(
        "#### ✅ Validation & track record\n"
        "- **Backtested** vs buy-and-hold 10Y and static-duration benchmarks on **excess-return "
        "Sharpe** with a **1-month signal lag** and transaction costs (no look-ahead).\n"
        "- **Automated acceptance tests** (`tests/test_riskonoff.py`) enforce the guardrail logic, "
        "the no-look-ahead lag, the excess-Sharpe methodology, the recession hit-rate math, and a "
        "live *beats-the-market* check across a parameter grid.\n"
        "- **Single source of truth:** the tradeable signal, the UI switch table and the backtest "
        "all derive from one function — no divergence between what is shown and what is tested.\n"
        "- Independent implementation of publicly described concepts; **not affiliated with or "
        "endorsed by** Henrik Zeberg / Swissblock.\n"
    )

    st.markdown("---")
    with st.expander("📖 Glossary", expanded=False):
        st.markdown(
            "- **Iceberg event** — leading composite crosses below equilibrium; a recession is "
            "forming (but not immediate).\n"
            "- **Sinking event** — coincident composite crosses below equilibrium; contraction "
            "is underway.\n"
            "- **RISK_OFF / RISK_ON** — the duration bias: RISK_OFF = long-duration lean "
            "(tilt > 0), RISK_ON = defensive / short the front end (tilt < 0).\n"
            "- **Hostility guardrail** — cuts duration only when core inflation is above the 2% "
            "target **and** the 2Y is rising (don't fight the Fed hiking into inflation).\n"
            "- **Carry** — yield income earned; **roll-down** — price gain as a bond ages down a "
            "positively-sloped curve.\n"
            "- **DV01** — dollar P&L for a 1bp parallel yield move; **convexity** — the curvature "
            "benefit for large moves.\n"
            "- **Key-rate duration** — DV01 attributed to each maturity bucket.\n"
            "- **Breakeven** — market-implied inflation (nominal minus TIPS yield).\n"
            "- **VaR / ES** — 95% Value-at-Risk and Expected Shortfall over one year.\n"
            "- **Conviction** — agreement across the signals × data reliability; low when the "
            "engines diverge.\n"
        )

    st.markdown("---")
    st.markdown("#### What each indicator means")
    for layer in ["Leading", "Coincident", "Lagging"]:
        with st.expander(f"{layer} indicators", expanded=(layer == "Leading")):
            for res in results.values():
                ind = res.indicator
                if ind.layer != layer:
                    continue
                st.markdown(f"**{ind.name}** ({ind.series_id}) — *{ind.category}*")
                st.markdown(ind.meaning or ind.description)
                st.markdown("")

    st.markdown("---")
    st.markdown(
        "#### Reading the quant metrics\n"
        "- **Z-score** — how far the latest reading is from its own history, in standard "
        "deviations. ±2σ is an extreme.\n"
        "- **Percentile** — rank of the current value within its full history (0-100).\n"
        "- **3m/6m/12m Δ** — momentum: change in the transformed series over that window.\n"
        "- **Composite (σ)** — direction-aligned, standardized, EMA-smoothed average of a "
        "layer's indicators. Positive = above equilibrium (expansionary), negative = below.\n"
    )
    st.caption(
        "Educational tool — heuristic signals, not investment advice. FRED & yfinance data. "
        "Zeberg framework concepts implemented independently; not affiliated with Henrik "
        "Zeberg / Swissblock."
    )


def tab_scenarios(cycle, zeberg, outlook, yields):
    st.markdown("### 🧪 Scenario stress test & relative-value ideas")
    st.caption(
        "Shock-test the current duration allocation and scan standard rates RV structures. "
        "Outputs are heuristic and educational."
    )

    zstate = zeberg.state if zeberg is not None else None
    market_state = zstate.market_state if zstate is not None else "RISK_ON"

    sc1, sc2, sc3 = st.columns([1.0, 1.0, 1.0])
    with sc1:
        capital = st.number_input("Scenario notional ($)", min_value=10_000.0,
                                  value=100_000.0, step=10_000.0, format="%.0f")
    with sc2:
        risk_posture = st.selectbox("Risk posture for stress book",
                                    ["Defensive", "Neutral", "Aggressive"], index=1)
    with sc3:
        shock_bp = st.slider("Parallel shock sanity check (bp)", -200, 200, 100, 5)

    yl = {yp.series_id: _latest_value(yields.get(yp.series_id)) for yp in YIELD_CURVE}
    slope = yields.get("T10Y3M")
    yl["_T10Y3M"] = _latest_value(slope) if slope is not None else float("nan")
    rec = build_recommendation(cycle, zstate, outlook, yl,
                               capital=float(capital), risk_posture=risk_posture)

    p_pct, p_usd = reprice_parallel(rec.buckets, float(capital), float(shock_bp))
    m1, m2, m3 = st.columns(3)
    m1.metric("Current market state", market_state)
    m2.metric(f"Parallel {shock_bp:+.0f}bp PnL", f"{p_pct:+.2f}%")
    m3.metric("Parallel shock PnL ($)", f"${p_usd:,.0f}")

    st.markdown("---")
    st.markdown("#### Scenario set")
    preset_names = list(SCENARIO_PRESETS.keys())
    selected = st.multiselect(
        "Preset scenarios",
        options=preset_names,
        default=preset_names,
        help="Choose which predefined macro/rates shocks to include in the stress table.",
    )
    presets = {k: SCENARIO_PRESETS[k] for k in selected} if selected else {}
    scenarios = run_scenarios(rec.buckets, float(capital), presets=presets) if presets else []

    st.markdown("#### Custom curve shock")
    cc1, cc2, cc3, cc4 = st.columns([1, 1, 1, 1])
    with cc1:
        short_bp = st.number_input("Short bucket shock (bp)", min_value=-300, max_value=300,
                                   value=0, step=5)
    with cc2:
        medium_bp = st.number_input("Medium bucket shock (bp)", min_value=-300, max_value=300,
                                    value=0, step=5)
    with cc3:
        long_bp = st.number_input("Long bucket shock (bp)", min_value=-300, max_value=300,
                                  value=0, step=5)
    with cc4:
        custom_on = st.checkbox("Include custom scenario", value=False)
    if custom_on:
        scenarios.append(
            run_custom_scenario(
                rec.buckets,
                float(capital),
                "Custom shock",
                float(short_bp),
                float(medium_bp),
                float(long_bp),
            )
        )

    if not scenarios:
        st.caption("Select at least one preset or enable a custom scenario to run stress tests.")
        return
    else:
        best = max(scenarios, key=lambda s: s.portfolio_pnl_usd)
        worst = min(scenarios, key=lambda s: s.portfolio_pnl_usd)
        sm1, sm2, sm3 = st.columns(3)
        sm1.metric("Best scenario", best.name, delta=f"${best.portfolio_pnl_usd:,.0f}")
        sm2.metric("Worst scenario", worst.name, delta=f"${worst.portfolio_pnl_usd:,.0f}")
        sm3.metric("Stress spread", f"${best.portfolio_pnl_usd - worst.portfolio_pnl_usd:,.0f}")

    sdf = pd.DataFrame([
        {
            "Scenario": s.name,
            "Shock S/M/L (bp)": (
                f"{s.shock_bp.get('short', 0):+.0f}/"
                f"{s.shock_bp.get('medium', 0):+.0f}/"
                f"{s.shock_bp.get('long', 0):+.0f}"
            ),
            "Portfolio PnL (%)": s.portfolio_pnl_pct,
            "Portfolio PnL ($)": s.portfolio_pnl_usd,
            "Short bucket (%)": s.bucket_pnl_pct.get("short", float("nan")),
            "Medium bucket (%)": s.bucket_pnl_pct.get("medium", float("nan")),
            "Long bucket (%)": s.bucket_pnl_pct.get("long", float("nan")),
        }
        for s in scenarios
    ]).sort_values("Portfolio PnL ($)", ascending=False)
    st.dataframe(
        sdf.style.format({
            "Portfolio PnL (%)": "{:+.2f}%",
            "Portfolio PnL ($)": "${:+,.0f}",
            "Short bucket (%)": "{:+.2f}%",
            "Medium bucket (%)": "{:+.2f}%",
            "Long bucket (%)": "{:+.2f}%",
        }).map(lambda v: _rdylgn(v, -4, 4) if isinstance(v, (int, float)) else "",
               subset=["Portfolio PnL (%)", "Short bucket (%)", "Medium bucket (%)", "Long bucket (%)"]),
        use_container_width=True,
        height=360,
    )
    _download_csv(sdf, "scenario_stress.csv", key="dl_scenarios")

    st.markdown("#### 🎲 Probability-weighted outcome")
    st.caption(
        "Assign subjective probabilities to the scenarios above to get a probability-weighted "
        "expected P&L and loss probability. Weights are normalised to 100%."
    )
    n = len(scenarios)
    default_p = round(100.0 / n, 1) if n else 0.0
    probs: dict[int, float] = {}
    pcols = st.columns(min(4, n)) if n else []
    for i, s in enumerate(scenarios):
        with pcols[i % len(pcols)]:
            probs[i] = st.number_input(
                f"P: {s.name[:22]}", min_value=0.0, max_value=100.0,
                value=default_p, step=5.0, key=f"scprob_{i}",
            )
    total_p = sum(probs.values()) or 1.0
    exp_pct = sum(probs[i] / total_p * s.portfolio_pnl_pct for i, s in enumerate(scenarios))
    exp_usd = sum(probs[i] / total_p * s.portfolio_pnl_usd for i, s in enumerate(scenarios))
    loss_p = sum(probs[i] / total_p for i, s in enumerate(scenarios) if s.portfolio_pnl_usd < 0) * 100.0
    ew1, ew2, ew3 = st.columns(3)
    ew1.metric("Expected P&L", f"{exp_pct:+.2f}%", delta=f"${exp_usd:,.0f}", delta_color="off")
    ew2.metric("Probability of loss", f"{loss_p:.0f}%")
    ew3.metric("Weights entered", f"{total_p:.0f}%",
               help="Probabilities are normalised to 100% when computing the expectation.")

    st.markdown("#### Bucket dollar attribution")
    pick = st.selectbox("Scenario to inspect", options=sdf["Scenario"].tolist(), key="sc_pick")
    chosen = next(s for s in scenarios if s.name == pick)
    adf = pd.DataFrame([
        {"Bucket": "Short 3-10y", "Shock (bp)": chosen.shock_bp.get("short", 0.0),
         "P&L (%)": chosen.bucket_pnl_pct.get("short", float("nan")),
         "P&L ($)": chosen.bucket_pnl_usd.get("short", float("nan"))},
        {"Bucket": "Medium 10-20y", "Shock (bp)": chosen.shock_bp.get("medium", 0.0),
         "P&L (%)": chosen.bucket_pnl_pct.get("medium", float("nan")),
         "P&L ($)": chosen.bucket_pnl_usd.get("medium", float("nan"))},
        {"Bucket": "Long 20y+", "Shock (bp)": chosen.shock_bp.get("long", 0.0),
         "P&L (%)": chosen.bucket_pnl_pct.get("long", float("nan")),
         "P&L ($)": chosen.bucket_pnl_usd.get("long", float("nan"))},
    ])
    st.dataframe(
        adf.style.format({"Shock (bp)": "{:+.0f}", "P&L (%)": "{:+.2f}%", "P&L ($)": "${:+,.0f}"})
        .map(lambda v: _rdylgn(v, -4, 4) if isinstance(v, (int, float)) else "", subset=["P&L (%)"]),
        use_container_width=True,
        height=200,
    )

    st.markdown("---")
    st.markdown("#### Relative-value trade ideas")
    ideas = rv_ideas(yields, market_state=market_state)
    if not ideas:
        st.caption("Not enough yield history to compute RV z-scores.")
    else:
        idf = pd.DataFrame([
            {
                "Structure": i.name,
                "Level": i.level,
                "Unit": i.unit,
                "Z-score": i.zscore,
                "Percentile": i.percentile,
                "Idea": i.idea,
            }
            for i in ideas
        ]).sort_values("Z-score")
        st.dataframe(
            idf.style.format({"Level": "{:.2f}", "Z-score": "{:+.2f}", "Percentile": "{:.0f}%"})
            .map(lambda v: _rdylgn(v, -2.5, 2.5) if isinstance(v, (int, float)) else "",
                 subset=["Z-score"]),
            use_container_width=True,
            height=280,
        )

    st.markdown("---")
    st.markdown("#### Data as-of and freshness")
    watch = {
        "3M": yields.get("DGS3MO"),
        "2Y": yields.get("DGS2"),
        "5Y": yields.get("DGS5"),
        "10Y": yields.get("DGS10"),
        "20Y": yields.get("DGS20"),
        "30Y": yields.get("DGS30"),
        "10Y-3M": yields.get("T10Y3M"),
        "10Y breakeven": yields.get("T10YIE"),
    }
    now = pd.Timestamp.utcnow().tz_localize(None)
    rows = []
    for name, s in watch.items():
        if s is None or s.dropna().empty:
            rows.append({"Series": name, "As-of": pd.NaT, "Age (days)": float("nan"), "Reliability": "Low"})
            continue
        asof = pd.to_datetime(s.dropna().index[-1]).tz_localize(None)
        age = max(0.0, float((now - asof).days))
        reliability = "High" if age <= 5 else ("Medium" if age <= 14 else "Low")
        rows.append({"Series": name, "As-of": asof.date(), "Age (days)": age, "Reliability": reliability})
    fresh_df = pd.DataFrame(rows).sort_values("Age (days)")
    st.dataframe(
        fresh_df.style.format({"Age (days)": "{:.0f}"})
        .map(lambda v: _rdylgn(15 - float(v), 0, 15) if isinstance(v, (int, float)) else "",
             subset=["Age (days)"]),
        use_container_width=True,
        height=280,
    )
    st.caption(
        "Reliability overlay is based on recency only: High <= 5 days, Medium <= 14 days, "
        "Low > 14 days or missing."
    )


def tab_portfolio(cycle, zeberg, outlook, yields):
    st.markdown("### 💰 US Treasury duration-bucket portfolio")
    st.caption(
        "Allocation across **Short 3–10y · Medium 10–20y · Long 20y+**, driven by the "
        "cycle read, bond outlook and live yield curve. Heuristic — not investment advice."
    )

    # ---- Inputs -----------------------------------------------------------
    ic1, ic2, ic3 = st.columns([1.3, 1, 1])
    capital = ic1.number_input("Capital to allocate ($)", min_value=1000.0,
                               value=100_000.0, step=1000.0, format="%.0f")
    risk = ic2.radio("Risk posture", ["Defensive", "Neutral", "Aggressive"],
                     index=1, horizontal=False,
                     help="Scales conviction: Defensive dampens the tilt, Aggressive amplifies it.")
    zstate = zeberg.state if zeberg is not None else None

    # Representative latest yields per series + curve slope.
    yl = {yp.series_id: _latest_value(yields.get(yp.series_id)) for yp in YIELD_CURVE}
    slope = yields.get("T10Y3M")
    yl["_T10Y3M"] = _latest_value(slope) if slope is not None else float("nan")

    rec = build_recommendation(cycle, zstate, outlook, yl,
                               capital=capital, risk_posture=risk)
    ic3.metric("Duration tilt", f"{rec.duration_tilt:+.2f}",
               help="−1 = fully defensive/short, +1 = maximum long duration.")

    st.markdown(rec.summary)

    # ---- Allocation visuals ----------------------------------------------
    left, right = st.columns([1, 1.15])
    with left:
        st.plotly_chart(
            charts.allocation_donut(
                [f"{b.bucket.label} ({b.bucket.maturity})" for b in rec.buckets],
                [b.weight for b in rec.buckets]),
            use_container_width=True, key="pf_donut",
        )
    with right:
        st.plotly_chart(charts.duration_tilt_gauge(rec.duration_tilt),
                        use_container_width=True, key="pf_tilt_gauge")

    cols = st.columns(3)
    for col, b in zip(cols, rec.buckets):
        col.metric(
            f"{b.bucket.label} · {b.bucket.maturity}",
            f"{b.weight*100:.0f}%",
            delta=f"${b.amount:,.0f}",
            delta_color="off",
        )
        col.caption(
            f"Yield ≈ {_fmt(b.rep_yield)}% · carry {_fmt(b.carry)}% + roll "
            f"{_fmt(b.rolldown)}% · est. 12m {_fmt(b.est_return_12m)}%"
        )

    # ---- Per-bucket reasoning --------------------------------------------
    st.markdown("---")
    st.markdown("#### Allocation reasoning by bucket")
    for b in rec.buckets:
        with st.expander(f"{b.bucket.label} duration ({b.bucket.maturity}) — "
                         f"{b.weight*100:.0f}%  ·  ${b.amount:,.0f}",
                         expanded=(b.weight == max(x.weight for x in rec.buckets))):
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Weight", f"{b.weight*100:.0f}%")
            m2.metric("Carry (yield)", f"{_fmt(b.carry)}%")
            m3.metric("Roll-down", f"{_fmt(b.rolldown)}%",
                      help="Price gain from the bond ageing 1y down a sloped curve.")
            m4.metric("Est. 12m return", f"{_fmt(b.est_return_12m)}%",
                      help="Carry + roll-down − duration × expected yield change.")
            for line in b.rationale:
                st.markdown(f"- {line}")

    # ---- Risk analytics ---------------------------------------------------
    st.markdown("---")
    st.markdown("#### Portfolio risk analytics")
    dgs10 = yields.get("DGS10")
    if dgs10 is not None and len(dgs10.dropna()) > 60:
        vol_pp = float(dgs10.dropna().diff().std() * (252 ** 0.5))
    else:
        vol_pp = 1.0
    risk = compute_risk(rec.buckets, capital, yield_vol_pp=vol_pp)
    rc1, rc2, rc3, rc4 = st.columns(4)
    rc1.metric("Portfolio duration", f"{risk.duration:.1f}y")
    rc2.metric("Convexity", f"{risk.convexity:.0f}")
    rc3.metric("DV01 ($/bp)", f"${risk.dv01:,.0f}",
               help=f"${risk.dv01_per_million:,.0f} per $1mm. Dollar P&L for a 1bp parallel shift.")
    rc4.metric("1y VaR (95%)", f"${risk.var95_1y:,.0f}",
               help=f"Expected shortfall ≈ ${risk.es95_1y:,.0f}. Assumes {risk.yield_vol_pp:.2f}pp annual yield vol.")
    krd_df = pd.DataFrame([
        {"Bucket": f"{b.bucket.label} ({b.bucket.maturity})",
         "Key-rate DV01 ($/bp)": risk.krd[b.bucket.key]}
        for b in rec.buckets
    ])
    st.dataframe(krd_df.style.format({"Key-rate DV01 ($/bp)": "${:,.0f}"}),
                 use_container_width=True)
    st.caption(
        f"A 100bp parallel selloff would cost ≈ ${risk.dv01*100:,.0f} in price terms "
        f"(before a ${0.5*risk.convexity*(0.01**2)*capital:,.0f} convexity offset); "
        "a 100bp rally gains slightly more thanks to positive convexity."
    )

    # ---- Monte Carlo return fan ------------------------------------------
    st.markdown("---")
    st.markdown("#### 🎲 Monte Carlo return fan (illustrative)")
    mcc1, mcc2 = st.columns([1, 2])
    with mcc1:
        drift_bp = st.slider("Assumed annual yield drift (bp)", -150, 150, 0, 10,
                             key="mc_drift", help="+ = gradual selloff, − = gradual rally.")
        st.caption(f"Rate vol ≈ {vol_pp:.2f}pp/yr (from 10Y history). Portfolio duration "
                   f"~{risk.duration:.1f}y.")
    port_carry = sum(b.weight * (b.carry if not math.isnan(b.carry) else 0.0) for b in rec.buckets)
    fan = simulate_duration_fan(risk.duration, risk.convexity, port_carry, vol_pp,
                                drift_bp=float(drift_bp))
    import plotly.graph_objects as go
    _x = list(fan.horizons)
    fig_mc = go.Figure()
    fig_mc.add_trace(go.Scatter(x=_x + _x[::-1], y=fan.p95 + fan.p05[::-1], fill="toself",
                                fillcolor="rgba(52,152,219,0.15)", line=dict(width=0),
                                name="5–95%"))
    fig_mc.add_trace(go.Scatter(x=_x + _x[::-1], y=fan.p75 + fan.p25[::-1], fill="toself",
                                fillcolor="rgba(52,152,219,0.30)", line=dict(width=0),
                                name="25–75%"))
    fig_mc.add_trace(go.Scatter(x=_x, y=fan.p50, line=dict(color="#3498db"), name="Median"))
    fig_mc.update_layout(template="plotly_dark", height=340,
                         margin=dict(l=10, r=10, t=30, b=10),
                         xaxis_title="Horizon (months)", yaxis_title="Cumulative total return (%)",
                         legend=dict(orientation="h", y=-0.2))
    with mcc2:
        st.plotly_chart(fig_mc, use_container_width=True, key="pf_mc_fan")
    fm1, fm2, fm3 = st.columns(3)
    fm1.metric("12m median", f"{fan.p50[11]:+.2f}%")
    fm2.metric("12m 5–95% range", f"{fan.p05[11]:+.1f}% … {fan.p95[11]:+.1f}%")
    fm3.metric("Prob. of 12m loss", f"{fan.prob_loss_12m:.0f}%")
    st.caption(
        "Marginal percentile bands from 10,000 sims of Δyield ~ Normal(drift, vol·√t), repriced via "
        "duration + convexity + carry. Illustrative — assumes normal, constant-vol yields and "
        "ignores spread/curve-reshape risk."
    )

    # ---- Yield curve expectation -----------------------------------------
    st.markdown("---")
    st.markdown("#### Yield curve expectation")
    st.markdown(f"**Expected shape shift: {rec.curve_expectation}**")
    st.info(rec.curve_note)
    oc1, oc2 = st.columns(2)
    oc1.markdown(f"**Short end (≤2Y):** {outlook.short.bias} · {outlook.short.conviction} conviction")
    oc2.markdown(f"**Long end (10Y+):** {outlook.long.bias} · {outlook.long.conviction} conviction")

    # ---- Highest-weight KPIs ---------------------------------------------
    st.markdown("---")
    st.markdown("#### Major KPIs driving the allocation (highest weight first)")
    fac_df = pd.DataFrame([
        {"Factor": f.name, "KPI / signal": f.kpi, "Reading": f.reading,
         "Tilt contribution": f.contribution, "Interpretation": f.note}
        for f in rec.factors
    ])
    st.dataframe(
        fac_df.style.format({"Tilt contribution": "{:+.2f}"})
        .map(lambda v: _rdylgn(v, -0.5, 0.5) if isinstance(v, (int, float)) else "",
             subset=["Tilt contribution"]),
        use_container_width=True, height=380,
    )
    st.caption(
        "Positive contribution = argues for **more** long duration; negative = argues for "
        "**shorter** duration. The tilt is the sum of these, scaled by risk posture. "
        "Heuristic model — not investment advice."
    )

    # ---- Strategy track record (dynamic version of this allocation) ------
    st.markdown("---")
    st.markdown("#### 📈 Strategy track record vs benchmarks")
    st.caption(
        "The recommendation above is a point-in-time snapshot; its **dynamic** version is the "
        "guardrail-defensive duration rotator, backtested below (excess-return Sharpe, 1-month "
        "signal lag, after costs). The **belly (6y)** sleeve is a reasonable **US Agg duration "
        "proxy**; the full benchmark set (incl. a 60/40 comparator via equity mode) is on the "
        "🧊 Zeberg Cycle tab."
    )
    if zeberg is not None and yields:
        bt_pf = backtest_rotator(target_duration=zeberg.target_duration,
                                 tilt=zeberg.tilt_series, yields=yields, tx_cost_bp=2.0)
        if bt_pf is not None and not bt_pf.stats.empty:
            st.plotly_chart(
                charts.yield_history_chart(
                    {c: bt_pf.equity[c] for c in bt_pf.equity.columns},
                    {c: c for c in bt_pf.equity.columns}),
                use_container_width=True, key="pf_track_equity",
            )
            st.dataframe(
                bt_pf.stats.style.format({"CAGR": "{:.2f}%", "Vol": "{:.2f}%",
                                          "Sharpe": "{:.2f}", "MaxDD": "{:.2f}%"}),
                use_container_width=True,
            )
            tr1, tr2, tr3 = st.columns(3)
            tr1.metric("Sample", f"{bt_pf.n_months} months")
            tr2.metric("Annual turnover", f"{bt_pf.turnover_annual*100:.0f}%")
            tr3.metric("Avg monthly RISK_OFF / RISK_ON",
                       f"{bt_pf.avg_riskoff_ret:+.2f}% / {bt_pf.avg_riskon_ret:+.2f}%")
            r_strat = (bt_pf.returns["Strategy"].dropna()
                       if "Strategy" in getattr(bt_pf, "returns", pd.DataFrame()).columns
                       else pd.Series(dtype=float))
            if not r_strat.empty:
                def _cum(s):
                    return float((1 + s).prod() - 1) * 100.0 if len(s) else float("nan")
                ytd = r_strat[r_strat.index.year == r_strat.index[-1].year]
                yc1, yc2, yc3, yc4 = st.columns(4)
                yc1.metric("YTD", f"{_cum(ytd):+.2f}%")
                yc2.metric("Trailing 3m", f"{_cum(r_strat.tail(3)):+.2f}%")
                yc3.metric("Trailing 6m", f"{_cum(r_strat.tail(6)):+.2f}%")
                yc4.metric("Trailing 12m", f"{_cum(r_strat.tail(12)):+.2f}%")
        else:
            st.caption("Backtest unavailable for the current yield history.")
    else:
        st.caption("Backtest unavailable — needs the Zeberg composite and yield history.")



# --------------------------------------------------------------------------- #
# New tab functions — 5-tab layout
# --------------------------------------------------------------------------- #
def tab_dashboard(results, cycle, outlook, yields, zeberg, nowcast,
                  max_age: float, email_cfg: dict, rec_model=None):
    """Signal-first command center: status strip → composite + curve → outlook."""
    curve_prob = rec_model.current_prob if (rec_model is not None and rec_model.ok) else None
    rel, _ = _recency_reliability(results, stale_days=max(7, int(max_age // 24) + 3))

    z = zeberg.state if zeberg is not None else None
    seq_prob = z.recession_prob if z else cycle.recession_prob
    try:
        tgt = float(zeberg.target_duration.iloc[-1]) if zeberg is not None else float("nan")
        tilt = float(zeberg.tilt_series.iloc[-1]) if zeberg is not None else 0.0
        capped = bool(zeberg.guardrail_capped.iloc[-1] > 0) if zeberg is not None else False
    except Exception:
        tgt, tilt, capped = float("nan"), 0.0, False

    _wei = _latest_value(nowcast.get("WEI")) if nowcast else float("nan")
    _sahm = _latest_value(nowcast.get("SAHMREALTIME")) if nowcast else float("nan")
    _regime = compute_regime(
        z.leading if z else cycle.growth_score,
        z.coincident if z else None,
        seq_prob, curve_prob,
        sahm=None if math.isnan(_sahm) else _sahm,
        wei=None if math.isnan(_wei) else _wei,
        reliability=rel,
    )

    # --- Row 1: status strip ---
    p1, p2, p3, p4 = st.columns(4)
    _bc = st.container  # border-container helper
    try:
        with p1:
            with st.container(border=True):
                st.metric("Regime", z.phase if z else cycle.phase,
                          delta=f"{_regime.label}  {_regime.score:+.2f}",
                          delta_color="off")
        with p2:
            with st.container(border=True):
                dur_label = f"~{tgt:.1f}y" if not math.isnan(tgt) else "n/a"
                st.metric("Duration target", dur_label,
                          delta="guardrail active" if capped else f"tilt {tilt:+.2f}",
                          delta_color="off")
        with p3:
            with st.container(border=True):
                rec_delta = f"{curve_prob:.0f}% curve model" if curve_prob is not None else None
                st.metric("Recession odds", f"{seq_prob:.0f}% macro",
                          delta=rec_delta, delta_color="off")
        with p4:
            with st.container(border=True):
                st.metric("Conviction", f"{_regime.conviction*100:.0f}%",
                          delta=_regime.conviction_label, delta_color="off")
    except TypeError:
        # Older Streamlit without border parameter
        with p1:
            st.metric("Regime", z.phase if z else cycle.phase,
                      delta=f"{_regime.label}  {_regime.score:+.2f}", delta_color="off")
        with p2:
            st.metric("Duration target",
                      f"~{tgt:.1f}y" if not math.isnan(tgt) else "n/a",
                      delta="guardrail active" if capped else f"tilt {tilt:+.2f}",
                      delta_color="off")
        with p3:
            st.metric("Recession odds", f"{seq_prob:.0f}% macro",
                      delta=f"{curve_prob:.0f}% curve" if curve_prob is not None else None,
                      delta_color="off")
        with p4:
            st.metric("Conviction", f"{_regime.conviction*100:.0f}%",
                      delta=_regime.conviction_label, delta_color="off")

    # --- Row 2: composite chart | yield curve + alert badges ---
    left, right = st.columns([3, 2])
    with left:
        if zeberg is not None:
            st.plotly_chart(
                charts.zeberg_composite_chart(
                    zeberg.leading_series, zeberg.coincident_series,
                    zeberg.lagging_series, zeberg.switch_events,
                    ICEBERG_THRESHOLD, SINKING_THRESHOLD),
                use_container_width=True, key="db_zeberg",
            )
        else:
            st.plotly_chart(charts.cycle_clock(cycle), use_container_width=True,
                            key="db_cycle_clock")

    with right:
        latest_yc = {yp.series_id: _latest_value(yields.get(yp.series_id)) for yp in YIELD_CURVE}
        prior_yc = {yp.series_id: _value_asof(yields.get(yp.series_id), 30) for yp in YIELD_CURVE}
        st.plotly_chart(
            charts.yield_curve_chart(YIELD_CURVE, latest_yc, prior_yc, "1M ago"),
            use_container_width=True, key="db_yield_curve",
        )
        # Three compact alert badges
        _slope = _latest_value(yields.get("T10Y3M")) if yields else float("nan")
        for sev, msg in [
            ("red" if _sahm >= 0.50 else "orange" if _sahm >= 0.35 else "green",
             f"Sahm {_sahm:.2f}  {'trigger' if _sahm >= 0.50 else 'watch' if _sahm >= 0.35 else 'benign'}")
            if not math.isnan(_sahm) else ("green", "Sahm — n/a"),
            ("red" if _wei < -1.0 else "orange" if _wei < 0 else "green",
             f"WEI {_wei:.2f}  {'weak' if _wei < -1.0 else 'soft' if _wei < 0 else 'positive'}")
            if not math.isnan(_wei) else ("green", "WEI — n/a"),
            ("orange" if (not math.isnan(_slope) and _slope < 0) else "green",
             f"Curve 10Y−3M  {_slope:+.2f}pp" if not math.isnan(_slope) else "Curve — n/a"),
        ]:
            if sev == "red":
                st.error(msg)
            elif sev == "orange":
                st.warning(msg)
            else:
                st.success(msg)

    # Signal divergence warning (shown when leading and coincident disagree)
    if zeberg is not None:
        _diverging, _div_msg = _signal_divergence(zeberg.state)
        if _diverging:
            st.warning(_div_msg)

    # --- Row 3: bond outlook panels ---
    st.markdown("---")
    oc1, oc2, oc3 = st.columns(3)
    for col, seg, label in [(oc1, outlook.short, "Short end  ≤2Y"),
                             (oc2, outlook.long, "Long end  10Y+")]:
        with col:
            try:
                with st.container(border=True):
                    st.markdown(f"**{label}**")
                    color = "green" if "Lower" in seg.bias else ("red" if "Higher" in seg.bias else "gray")
                    st.markdown(f":{color}[{seg.bias}]  ·  {seg.conviction}")
                    if seg.rationale:
                        st.caption(seg.rationale[0])
            except TypeError:
                st.markdown(f"**{label}**")
                color = "green" if "Lower" in seg.bias else ("red" if "Higher" in seg.bias else "gray")
                st.markdown(f":{color}[{seg.bias}]  ·  {seg.conviction}")
    with oc3:
        try:
            with st.container(border=True):
                st.markdown("**Curve shape**")
                st.markdown(outlook.curve_bias)
                if zeberg is not None:
                    st.caption(zeberg.state.bonds)
        except TypeError:
            st.markdown(f"**Curve shape**  ·  {outlook.curve_bias}")

    # Email alert trigger (if enabled)
    if email_cfg.get("enabled", False) and nowcast is not None:
        _red_alerts = []
        if not math.isnan(_sahm) and _sahm >= 0.50:
            _red_alerts.append(f"Sahm trigger active ({_sahm:.2f}).")
        if not math.isnan(_wei) and _wei < -1.0:
            _red_alerts.append(f"WEI weak ({_wei:.2f}).")
        if _red_alerts:
            _alert_key = "|".join(_red_alerts)
            _now_ts = datetime.utcnow().timestamp()
            _cooldown = max(15, int(email_cfg.get("cooldown_min", 240))) * 60
            if (_alert_key != st.session_state.get("email_alert_key") or
                    (_now_ts - float(st.session_state.get("email_alert_sent_ts", 0))) >= _cooldown):
                ok, _ = send_email_alert(
                    email_cfg,
                    "Macro dashboard: high-severity alert",
                    f"High-severity alerts — {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}\n\n"
                    + "\n".join(_red_alerts),
                )
                if ok:
                    st.session_state["email_alert_key"] = _alert_key
                    st.session_state["email_alert_sent_ts"] = _now_ts

    # Briefing download
    _brief = _briefing_markdown(zeberg, cycle, outlook, _regime, curve_prob, rel)
    st.download_button("Download briefing", _brief.encode("utf-8"),
                       file_name="macro_briefing.md", mime="text/markdown",
                       key="dl_brief_db")


def tab_rates(yields, market, external, auctions, flow_market):
    """Full rates picture: curve dominant, spreads & decomposition, then expanders."""
    import plotly.graph_objects as go

    latest = {yp.series_id: _latest_value(yields.get(yp.series_id)) for yp in YIELD_CURVE}
    prior = {yp.series_id: _value_asof(yields.get(yp.series_id), 30) for yp in YIELD_CURVE}

    # Dominant yield curve
    st.plotly_chart(
        charts.yield_curve_chart(YIELD_CURVE, latest, prior, "1M ago"),
        use_container_width=True, key="rt_curve",
    )

    # Key level strip
    lvl_cols = st.columns(6)
    for col, sid in zip(lvl_cols, ["DGS3MO", "DGS2", "DGS5", "DGS10", "DGS30"]):
        yp = YIELD_BY_ID.get(sid)
        cur, pre = latest.get(sid), prior.get(sid)
        delta = (cur - pre) if (cur == cur and pre == pre) else None
        col.metric(yp.label if yp else sid, f"{_fmt(cur)}%",
                   delta=f"{delta:+.2f}pp" if delta is not None else None)
    spread_2s10s = latest.get("DGS10", float("nan")) - latest.get("DGS2", float("nan"))
    lvl_cols[5].metric("10Y−2Y", f"{_fmt(spread_2s10s)}pp")

    # Spreads table + 10Y decomposition side by side
    sp_col, dec_col = st.columns(2)
    with sp_col:
        st.markdown("**Curve spreads**")
        spread_rows = []
        for spec in CURVE_SPREADS:
            s = yields.get(spec["id"])
            v = _latest_value(s) if s is not None else float("nan")
            p = _value_asof(s, 30) if s is not None else float("nan")
            chg = v - p if not (math.isnan(v) or math.isnan(p)) else float("nan")
            spread_rows.append({"Spread": spec["label"], "Level (pp)": v, "Δ 1M": chg})
        sdf = pd.DataFrame(spread_rows)
        st.dataframe(
            sdf.style.format({"Level (pp)": "{:+.2f}", "Δ 1M": "{:+.2f}"}, na_rep="—")
            .map(lambda v: _rdylgn(v, -1, 1) if isinstance(v, (int, float)) else "",
                 subset=["Level (pp)"]),
            use_container_width=True, height=240,
        )

    with dec_col:
        st.markdown("**10Y decomposition**")
        nom = _latest_value(yields.get("DGS10"))
        real = _latest_value(yields.get("DFII10"))
        be = _latest_value(yields.get("T10YIE"))
        tp = _latest_value(yields.get("THREEFYTP10"))
        dc1, dc2 = st.columns(2)
        dc1.metric("Nominal 10Y", f"{_fmt(nom)}%")
        dc1.metric("Real (TIPS)", f"{_fmt(real)}%")
        dc2.metric("Breakeven", f"{_fmt(be)}%")
        dc2.metric("Term premium", f"{_fmt(tp)}%")
        if not (math.isnan(real) or math.isnan(be)):
            st.caption(f"Real {_fmt(real)} + BE {_fmt(be)} = {_fmt(real+be)}% "
                       f"(nominal {_fmt(nom)}%).")

    # Expanders for secondary content
    with st.expander("Rate history & curve surface", expanded=False):
        hist = {sid: yields.get(sid) for sid in ["DGS3MO", "DGS2", "DGS5", "DGS10", "DGS30"]}
        labels = {yp.series_id: yp.label for yp in YIELD_CURVE}
        st.plotly_chart(charts.yield_history_chart(hist, labels),
                        use_container_width=True, key="rt_history")
        for spec in CURVE_SPREADS:
            s = yields.get(spec["id"])
            if s is not None and not s.empty:
                recent = s[s.index >= s.index[-1] - pd.Timedelta(days=365 * 8)]
                monthly = recent.resample("ME").last().dropna()
                st.plotly_chart(charts.spread_chart(monthly, spec["label"]),
                                use_container_width=True, key=f"rt_spread_{spec['id']}")
        surface = _build_surface(yields)
        if surface is not None:
            df_s, maturities = surface
            st.plotly_chart(charts.curve_surface(df_s, maturities),
                            use_container_width=True, key="rt_surface")

    with st.expander("Cross-asset & global rates", expanded=False):
        if market is not None and not market.empty:
            mcols = st.columns(min(4, len(market.columns)))
            for i, ticker in enumerate(market.columns):
                s = market[ticker].dropna()
                if s.empty:
                    continue
                cur = s.iloc[-1]
                prev = s.iloc[-min(len(s), 22)]
                chg = (cur / prev - 1) * 100 if prev else float("nan")
                mcols[i % len(mcols)].metric(
                    MARKET_TICKERS.get(ticker, ticker), f"{cur:,.2f}",
                    delta=f"{chg:+.1f}%" if not math.isnan(chg) else None,
                )
            norm = market.dropna().apply(lambda c: c / c.iloc[0] * 100 if c.iloc[0] else c)
            norm = norm.rename(columns=MARKET_TICKERS)
            fig_ca = go.Figure()
            for col in norm.columns:
                fig_ca.add_trace(go.Scatter(x=norm.index, y=norm[col], mode="lines", name=col))
            fig_ca.update_layout(template="plotly_dark", paper_bgcolor="#0d1117",
                                 plot_bgcolor="#161b22", height=280,
                                 margin=dict(l=4, r=4, t=8, b=40),
                                 legend=dict(orientation="h", y=-0.15, font=dict(size=10)))
            st.plotly_chart(fig_ca, use_container_width=True, key="rt_cross_asset")

        gl_map = {
            "IRLTLT01USM156N": "US 10Y", "IRLTLT01DEM156N": "Germany 10Y",
            "IRLTLT01JPM156N": "Japan 10Y", "IRLTLT01GBM156N": "UK 10Y",
        }
        gl_cols = {lbl: external[sid].dropna()
                   for sid, lbl in gl_map.items()
                   if sid in external and not external[sid].dropna().empty}
        if gl_cols:
            gdf = pd.DataFrame(gl_cols).dropna(how="all").sort_index()
            if not gdf.empty:
                gc = st.columns(min(4, len(gdf.columns)))
                for i, col in enumerate(gdf.columns):
                    s2 = gdf[col].dropna()
                    cur2 = float(s2.iloc[-1])
                    prev2 = float(s2.iloc[-2]) if len(s2) > 1 else float("nan")
                    gc[i % len(gc)].metric(col, f"{cur2:.2f}%",
                                           delta=f"{(cur2-prev2):+.2f}pp" if not math.isnan(prev2) else None)
                fig_gl = go.Figure()
                for col in gdf.columns:
                    fig_gl.add_trace(go.Scatter(x=gdf.index, y=gdf[col], mode="lines", name=col))
                fig_gl.update_layout(template="plotly_dark", paper_bgcolor="#0d1117",
                                     plot_bgcolor="#161b22", height=280,
                                     margin=dict(l=4, r=4, t=8, b=40),
                                     yaxis_title="Yield (%)",
                                     legend=dict(orientation="h", y=-0.15, font=dict(size=10)))
                st.plotly_chart(fig_gl, use_container_width=True, key="rt_global")

    with st.expander("Policy & positioning", expanded=False):
        path = _build_policy_path_proxy(external)
        pc1, pc2, pc3 = st.columns(3)
        pc1.metric("SOFR", f"{_fmt(_latest_value(external.get('SOFR')))}%")
        pc2.metric("Fed upper", f"{_fmt(_latest_value(external.get('DFEDTARU')))}%")
        pc3.metric("Fed lower", f"{_fmt(_latest_value(external.get('DFEDTARL')))}%")
        if not path.empty:
            fig_pp = go.Figure()
            fig_pp.add_trace(go.Scatter(x=path["Years"], y=path["Implied rate (%)"],
                                        mode="lines+markers", line=dict(color="#58a6ff", width=2)))
            fig_pp.update_layout(template="plotly_dark", paper_bgcolor="#0d1117",
                                 plot_bgcolor="#161b22", height=220,
                                 margin=dict(l=4, r=4, t=8, b=8),
                                 xaxis_title="Horizon (years)", yaxis_title="Rate (%)")
            st.plotly_chart(fig_pp, use_container_width=True, key="rt_policy_path")

        prow = []
        for sid, lbl in [("TREAST", "Foreign holdings (TIC)"), ("RRPONTSYD", "Overnight RRP"),
                          ("WTREGEN", "Treasury General Account"), ("WALCL", "Fed balance sheet")]:
            s = external.get(sid)
            if s is None or s.dropna().empty:
                continue
            cur = float(s.dropna().iloc[-1])
            prev = float(s.dropna().iloc[-2]) if len(s.dropna()) > 1 else float("nan")
            prow.append({"Series": lbl, "Latest": cur,
                         "1-step Δ": cur - prev if not math.isnan(prev) else float("nan")})
        if prow:
            st.dataframe(pd.DataFrame(prow).style.format(
                {"Latest": "{:.2f}", "1-step Δ": "{:+.2f}"}),
                use_container_width=True)

        if flow_market is not None and not flow_market.empty:
            etf_rows = []
            for ticker in flow_market.columns:
                px = flow_market[ticker].dropna()
                if len(px) >= 30:
                    etf_rows.append({"ETF": ticker,
                                     "1M return (%)": (px.iloc[-1] / px.iloc[-22] - 1) * 100})
            if etf_rows:
                st.caption("Rates ETF tape")
                st.dataframe(pd.DataFrame(etf_rows).style.format({"1M return (%)": "{:+.2f}"}),
                             use_container_width=True)

        if auctions is not None and not auctions.empty:
            st.markdown("**Treasury auction analytics**")
            ac1, ac2, ac3 = st.columns(3)
            if "offering_amount" in auctions.columns:
                ac1.metric("Offered (last 20)",
                           f"${float(auctions['offering_amount'].dropna().head(20).sum())/1e9:,.1f}bn")
            if "bid_to_cover_ratio" in auctions.columns:
                ac2.metric("Avg bid-to-cover",
                           f"{float(auctions['bid_to_cover_ratio'].dropna().head(20).mean()):.2f}")
            if "tail" in auctions.columns and not auctions["tail"].dropna().empty:
                ac3.metric("Avg tail",
                           _fmt(float(auctions["tail"].dropna().head(20).mean()), 3))
            show_cols = [c for c in ["auction_date", "security_term", "offering_amount",
                                     "bid_to_cover_ratio", "high_yield", "tail"]
                         if c in auctions.columns]
            st.dataframe(auctions[show_cols].head(20).style.format(
                {"offering_amount": "${:,.0f}", "bid_to_cover_ratio": "{:.2f}",
                 "high_yield": "{:.3f}", "tail": "{:.3f}"}, na_rep="—"),
                use_container_width=True, height=300)


def tab_positioning(cycle, zeberg, outlook, yields, results):
    """Portfolio allocation, scenario stress, MC fan, and RV ideas."""
    import plotly.graph_objects as go

    zstate = zeberg.state if zeberg is not None else None
    yl = {yp.series_id: _latest_value(yields.get(yp.series_id)) for yp in YIELD_CURVE}
    slope = yields.get("T10Y3M")
    yl["_T10Y3M"] = _latest_value(slope) if slope is not None else float("nan")

    # Inputs
    ic1, ic2, ic3 = st.columns([1.3, 1, 1])
    capital = ic1.number_input("Capital ($)", min_value=1000.0, value=100_000.0,
                               step=1000.0, format="%.0f", key="pos_capital")
    risk = ic2.radio("Risk posture", ["Defensive", "Neutral", "Aggressive"],
                     index=1, horizontal=False, key="pos_risk")
    rec = build_recommendation(cycle, zstate, outlook, yl, capital=capital, risk_posture=risk)
    ic3.metric("Duration tilt", f"{rec.duration_tilt:+.2f}",
               help="−1 = fully defensive, +1 = max long duration.")

    # Allocation row
    al1, al2, al3, al4 = st.columns([2, 2, 1, 1])
    with al1:
        st.plotly_chart(
            charts.allocation_donut([b.bucket.label for b in rec.buckets],
                                    [b.weight for b in rec.buckets]),
            use_container_width=True, key="pos_donut",
        )
    with al2:
        st.plotly_chart(charts.duration_tilt_gauge(rec.duration_tilt),
                        use_container_width=True, key="pos_tilt")

    dgs10 = yields.get("DGS10")
    vol_pp = (float(dgs10.dropna().diff().std() * (252 ** 0.5))
              if dgs10 is not None and len(dgs10.dropna()) > 60 else 1.0)
    risk_m = compute_risk(rec.buckets, capital, yield_vol_pp=vol_pp)

    with al3:
        st.metric("Duration", f"{risk_m.duration:.1f}y")
        st.metric("Convexity", f"{risk_m.convexity:.0f}")
    with al4:
        st.metric("DV01 ($/bp)", f"${risk_m.dv01:,.0f}")
        st.metric("1y VaR", f"${risk_m.var95_1y:,.0f}")

    # Scenario stress
    st.markdown("---")
    st.markdown("**Scenario stress**")
    preset_names = list(SCENARIO_PRESETS.keys())
    selected = st.multiselect("Presets", options=preset_names, default=preset_names,
                              key="pos_presets", label_visibility="collapsed")
    sc1, sc2 = st.columns([1, 3])
    with sc1:
        shock_bp = st.slider("Parallel shock (bp)", -200, 200, 100, 5, key="pos_shock")
        p_pct, p_usd = reprice_parallel(rec.buckets, float(capital), float(shock_bp))
        st.metric(f"{shock_bp:+.0f}bp PnL", f"{p_pct:+.2f}%",
                  delta=f"${p_usd:,.0f}", delta_color="off")
    with sc2:
        presets = {k: SCENARIO_PRESETS[k] for k in selected} if selected else {}
        scenarios = run_scenarios(rec.buckets, float(capital), presets=presets) if presets else []
        if scenarios:
            sdf = pd.DataFrame([{
                "Scenario": s.name,
                "Shocks S/M/L (bp)": (f"{s.shock_bp.get('short', 0):+.0f}/"
                                       f"{s.shock_bp.get('medium', 0):+.0f}/"
                                       f"{s.shock_bp.get('long', 0):+.0f}"),
                "P&L (%)": s.portfolio_pnl_pct,
                "P&L ($)": s.portfolio_pnl_usd,
            } for s in scenarios]).sort_values("P&L ($)", ascending=False)
            st.dataframe(
                sdf.style.format({"P&L (%)": "{:+.2f}%", "P&L ($)": "${:+,.0f}"})
                .map(lambda v: _rdylgn(v, -4, 4) if isinstance(v, (int, float)) else "",
                     subset=["P&L (%)"]),
                use_container_width=True, height=280,
            )

    # Expanders
    with st.expander("Bucket detail & reasoning", expanded=False):
        for b in rec.buckets:
            st.markdown(f"**{b.bucket.label}  ·  {b.bucket.maturity}** — "
                        f"{b.weight*100:.0f}%  ·  ${b.amount:,.0f}")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Carry", f"{_fmt(b.carry)}%")
            m2.metric("Roll-down", f"{_fmt(b.rolldown)}%")
            m3.metric("Est. 12m return", f"{_fmt(b.est_return_12m)}%")
            m4.metric("Yield", f"{_fmt(b.rep_yield)}%")
            for line in b.rationale:
                st.markdown(f"- {line}")

    with st.expander("Monte Carlo & track record", expanded=False):
        port_carry = sum(b.weight * (b.carry if not math.isnan(b.carry) else 0.0)
                         for b in rec.buckets)
        fan = simulate_duration_fan(risk_m.duration, risk_m.convexity, port_carry, vol_pp)
        _x = list(fan.horizons)
        fig_mc = go.Figure()
        fig_mc.add_trace(go.Scatter(x=_x + _x[::-1], y=fan.p95 + fan.p05[::-1],
                                    fill="toself", fillcolor="rgba(88,166,255,0.10)",
                                    line=dict(width=0), name="5–95%"))
        fig_mc.add_trace(go.Scatter(x=_x + _x[::-1], y=fan.p75 + fan.p25[::-1],
                                    fill="toself", fillcolor="rgba(88,166,255,0.22)",
                                    line=dict(width=0), name="25–75%"))
        fig_mc.add_trace(go.Scatter(x=_x, y=fan.p50,
                                    line=dict(color="#58a6ff", width=2), name="Median"))
        fig_mc.update_layout(template="plotly_dark", paper_bgcolor="#0d1117",
                             plot_bgcolor="#161b22", height=280,
                             margin=dict(l=4, r=4, t=8, b=40),
                             xaxis_title="Horizon (months)",
                             yaxis_title="Cumulative return (%)",
                             legend=dict(orientation="h", y=-0.15, font=dict(size=10)))
        st.plotly_chart(fig_mc, use_container_width=True, key="pos_mc_fan")
        fm1, fm2, fm3 = st.columns(3)
        fm1.metric("12m median", f"{fan.p50[11]:+.2f}%")
        fm2.metric("12m 5–95% range", f"{fan.p05[11]:+.1f}% … {fan.p95[11]:+.1f}%")
        fm3.metric("12m loss probability", f"{fan.prob_loss_12m:.0f}%")

        if zeberg is not None and yields:
            bt_pf = backtest_rotator(target_duration=zeberg.target_duration,
                                     tilt=zeberg.tilt_series, yields=yields, tx_cost_bp=2.0)
            if bt_pf is not None and not bt_pf.stats.empty:
                st.markdown("**Strategy track record**")
                st.plotly_chart(
                    charts.yield_history_chart(
                        {c: bt_pf.equity[c] for c in bt_pf.equity.columns},
                        {c: c for c in bt_pf.equity.columns}),
                    use_container_width=True, key="pos_track_equity",
                )
                st.dataframe(bt_pf.stats.style.format(
                    {"CAGR": "{:.2f}%", "Vol": "{:.2f}%",
                     "Sharpe": "{:.2f}", "MaxDD": "{:.2f}%"}),
                    use_container_width=True)
                tr1, tr2, tr3 = st.columns(3)
                tr1.metric("Sample", f"{bt_pf.n_months} months")
                tr2.metric("Annual turnover", f"{bt_pf.turnover_annual*100:.0f}%")
                tr3.metric("RISK_OFF / RISK_ON avg",
                           f"{bt_pf.avg_riskoff_ret:+.2f}% / {bt_pf.avg_riskon_ret:+.2f}%")
                r_strat = (bt_pf.returns["Strategy"].dropna()
                           if "Strategy" in getattr(bt_pf, "returns", pd.DataFrame()).columns
                           else pd.Series(dtype=float))
                if not r_strat.empty:
                    def _cum(s): return float((1 + s).prod() - 1) * 100.0 if len(s) else float("nan")
                    ytd = r_strat[r_strat.index.year == r_strat.index[-1].year]
                    yc1, yc2, yc3, yc4 = st.columns(4)
                    yc1.metric("YTD", f"{_cum(ytd):+.2f}%")
                    yc2.metric("Trailing 3m", f"{_cum(r_strat.tail(3)):+.2f}%")
                    yc3.metric("Trailing 6m", f"{_cum(r_strat.tail(6)):+.2f}%")
                    yc4.metric("Trailing 12m", f"{_cum(r_strat.tail(12)):+.2f}%")

    with st.expander("RV trade ideas & custom shock", expanded=False):
        market_state = zeberg.state.market_state if zeberg is not None else "RISK_ON"
        ideas = rv_ideas(yields, market_state=market_state)
        if ideas:
            idf = pd.DataFrame([{
                "Structure": i.name, "Level": i.level, "Unit": i.unit,
                "Z-score": i.zscore, "Percentile": i.percentile, "Idea": i.idea,
            } for i in ideas]).sort_values("Z-score")
            st.dataframe(
                idf.style.format({"Level": "{:.2f}", "Z-score": "{:+.2f}",
                                  "Percentile": "{:.0f}%"})
                .map(lambda v: _rdylgn(v, -2.5, 2.5) if isinstance(v, (int, float)) else "",
                     subset=["Z-score"]),
                use_container_width=True, height=220,
            )
        cc1, cc2, cc3, cc4 = st.columns([1, 1, 1, 1])
        short_bp = cc1.number_input("Short (bp)", -300, 300, 0, 5, key="pos_cshort")
        medium_bp = cc2.number_input("Medium (bp)", -300, 300, 0, 5, key="pos_cmedium")
        long_bp = cc3.number_input("Long (bp)", -300, 300, 0, 5, key="pos_clong")
        if cc4.button("Run custom", key="pos_crun"):
            cs = run_custom_scenario(rec.buckets, float(capital), "Custom",
                                     float(short_bp), float(medium_bp), float(long_bp))
            st.metric("Custom PnL", f"{cs.portfolio_pnl_pct:+.2f}%",
                      delta=f"${cs.portfolio_pnl_usd:,.0f}", delta_color="off")


def tab_research(results, cycle, zeberg, nowcast, rec_model, yields,
                 market, external, max_age, api_key, start):
    """Three expanders: KPI Scan | Cycle Mechanics | Signal Diagnostics."""
    with st.expander("Macro KPI Scan", expanded=False):
        tab_kpis(results)

    with st.expander("Cycle Mechanics", expanded=False):
        if zeberg is not None:
            tab_zeberg(zeberg, results, yields, market, external, rec_model)
        else:
            st.warning("Insufficient history to build the composite indices.")

    with st.expander("Signal Diagnostics", expanded=False):
        tab_diagnostics(results, cycle, zeberg, nowcast, rec_model, max_age, api_key, start)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> None:
    _htitle, _hgear = st.columns([0.92, 0.08])
    with _htitle:
        st.title("Macro Business-Cycle Dashboard")
    with _hgear:
        api_key, start, max_age, email_cfg, realtime_end, custom = settings_panel()
    st.caption(
        "⚠️ Educational / research tool — heuristic signals, not investment advice. "
        "Validate independently before any trading decision."
    )

    if not api_key:
        st.info(
            "Open the **⚙️ Settings** menu (top-right) and enter your **FRED API key** to begin.\n\n"
            "Get a free key at https://fredaccount.stlouisfed.org/apikeys, then either "
            "paste it in Settings or add it to `.streamlit/secrets.toml` as "
            "`FRED_API_KEY = \"...\"`."
        )
        return

    kpi_raw, errors = load_kpis(api_key, start, max_age, realtime_end=realtime_end)
    yields = load_yields(api_key, start, max_age, realtime_end=realtime_end)
    nowcast, nowcast_errors = load_nowcast(api_key, start, max_age, realtime_end=realtime_end)
    external, external_errors = load_external_data(api_key, start, max_age)
    auctions = load_auction_data()

    if not kpi_raw:
        st.error("No macro data returned. Check that your FRED API key is valid.")
        if errors:
            st.caption(f"Errors: {errors}")
        return

    active_indicators = _customize_indicators(INDICATORS, custom)
    results = quant.analyze_all(active_indicators, kpi_raw)
    if not results:
        st.error("Data fetched but analysis produced no results.")
        return

    cycle = detect_cycle(results)
    zeberg = analyze_zeberg(results, yields=yields, external=external)
    rec_model = fit_recession_model(api_key)
    outlook = build_outlook(cycle, results, zeberg.state if zeberg is not None else None)

    for err_label, err_dict in [("KPI", errors), ("nowcast", nowcast_errors),
                                 ("external", external_errors)]:
        if err_dict:
            with st.expander(f"⚠️ {len(err_dict)} {err_label} series failed", expanded=False):
                for sid, msg in err_dict.items():
                    st.caption(f"**{sid}**: {msg}")

    market = load_market(max_age)
    flow_market = load_flow_market(max_age)

    tabs = st.tabs(["Dashboard", "Rates", "Positioning", "Research", "Guide"])
    with tabs[0]:
        tab_dashboard(results, cycle, outlook, yields, zeberg, nowcast,
                      max_age, email_cfg, rec_model)
    with tabs[1]:
        tab_rates(yields, market, external, auctions, flow_market)
    with tabs[2]:
        tab_positioning(cycle, zeberg, outlook, yields, results)
    with tabs[3]:
        tab_research(results, cycle, zeberg, nowcast, rec_model, yields,
                     market, external, max_age, api_key, start)
    with tabs[4]:
        tab_guide(results, zeberg, yields)


if __name__ == "__main__":
    main()
