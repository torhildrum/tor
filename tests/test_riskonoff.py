"""Test cases for the RISK_ON/RISK_OFF guardrail-defensive duration model.

Runnable without pytest:  ``py tests/test_riskonoff.py``
Exits non-zero if any test fails. Unit tests use synthetic data and always run;
the integration test is skipped if the local SQLite store has no cached data.

Each test maps to a requirement in ``riskonoff_requirements.md`` (see TC ids).
"""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.analysis import zeberg as zb
from src.analysis import backtest as bt

_MONTHLY = pd.date_range("2015-01-31", "2024-12-31", freq="ME")


def _core(series: pd.Series) -> dict:
    """Minimal fake KpiResult carrying a `.transformed` core-inflation series."""
    return {"PCEPILFE": SimpleNamespace(transformed=series)}


# --------------------------------------------------------------------------- #
# Test registry / runner
# --------------------------------------------------------------------------- #
_RESULTS: list[tuple[str, bool, str]] = []


def _check(tc: str, cond: bool, detail: str = "") -> None:
    _RESULTS.append((tc, bool(cond), detail))


# --------------------------------------------------------------------------- #
# TC1 — R1: guardrail cuts duration when inflation hot AND front end rising
# --------------------------------------------------------------------------- #
def tc1_guardrail_cuts_when_hostile() -> None:
    idx = _MONTHLY
    infl = pd.Series(5.0, index=idx)                    # core inflation 5% (>> 2% target)
    dgs2 = pd.Series(np.arange(len(idx)) * 0.4, index=idx)  # front end rising ~0.4pp/mo (Fed hiking)
    h = zb._policy_hostility(idx, _core(infl), {"DGS2": dgs2})
    target, tilt, capped = zb._build_duration_signal(idx, h)
    _check("TC1", target.min() < 3.5 and tilt.min() < 0,
           f"min target={target.min():.2f}y (expect <3.5), min tilt={tilt.min():.2f} (expect <0)")


# --------------------------------------------------------------------------- #
# TC2 — R2: no cut when inflation is at target (even if front end rising)
# --------------------------------------------------------------------------- #
def tc2_no_cut_at_target_inflation() -> None:
    idx = _MONTHLY
    infl = pd.Series(2.0, index=idx)                    # at target
    dgs2 = pd.Series(np.linspace(0.5, 6.0, len(idx)), index=idx)  # rising
    h = zb._policy_hostility(idx, _core(infl), {"DGS2": dgs2})
    target, _, _ = zb._build_duration_signal(idx, h)
    _check("TC2", np.allclose(target.values, zb.BASE_DURATION),
           f"target should equal base {zb.BASE_DURATION}; got min {target.min():.2f}/max {target.max():.2f}")


# --------------------------------------------------------------------------- #
# TC3 — R3: no cut when Fed is NOT tightening (front end falling) despite hot CPI
# --------------------------------------------------------------------------- #
def tc3_no_cut_when_not_tightening() -> None:
    idx = _MONTHLY
    infl = pd.Series(5.0, index=idx)                    # hot
    dgs2 = pd.Series(np.linspace(6.0, 0.5, len(idx)), index=idx)  # falling
    h = zb._policy_hostility(idx, _core(infl), {"DGS2": dgs2})
    target, _, _ = zb._build_duration_signal(idx, h)
    _check("TC3", np.allclose(target.values, zb.BASE_DURATION),
           f"target should stay at base {zb.BASE_DURATION}; got min {target.min():.2f}")


# --------------------------------------------------------------------------- #
# TC4 — R4: target duration and tilt stay within bounds for any hostility
# --------------------------------------------------------------------------- #
def tc4_bounds() -> None:
    idx = _MONTHLY
    h = pd.Series(np.linspace(0.0, 1.0, len(idx)), index=idx)
    target, tilt, capped = zb._build_duration_signal(idx, h)
    ok = (target.min() >= zb.FLOOR_DURATION - 1e-9 and target.max() <= zb.MAX_DURATION + 1e-9
          and tilt.min() >= -1.0 - 1e-9 and tilt.max() <= 1.0 + 1e-9
          and set(np.unique(capped.values)).issubset({0.0, 1.0}))
    _check("TC4", ok, f"target[{target.min():.2f},{target.max():.2f}] tilt[{tilt.min():.2f},{tilt.max():.2f}]")


# --------------------------------------------------------------------------- #
# TC5 — R5: tilt / RISK semantics + event derivation
# --------------------------------------------------------------------------- #
def tc5_tilt_semantics() -> None:
    idx = _MONTHLY
    # hostility 0 -> long duration -> RISK_OFF; hostility 1 -> short -> RISK_ON
    t_off, tilt_off, _ = zb._build_duration_signal(idx, pd.Series(0.0, index=idx))
    t_on, tilt_on, _ = zb._build_duration_signal(idx, pd.Series(1.0, index=idx))
    state_off, _ = zb._events_from_tilt(tilt_off)
    state_on, _ = zb._events_from_tilt(tilt_on)
    ok = (tilt_off.iloc[-1] > 0 and state_off == "RISK_OFF"
          and tilt_on.iloc[-1] < 0 and state_on == "RISK_ON"
          and abs(t_off.iloc[-1] - zb.BASE_DURATION) < 1e-9
          and abs(t_on.iloc[-1] - zb.FLOOR_DURATION) < 1e-9)
    _check("TC5", ok, f"off:{state_off}(tilt {tilt_off.iloc[-1]:.2f}) on:{state_on}(tilt {tilt_on.iloc[-1]:.2f})")


# --------------------------------------------------------------------------- #
# TC6 — R6: Sharpe is computed on EXCESS return over the risk-free bill
# --------------------------------------------------------------------------- #
def tc6_excess_sharpe() -> None:
    idx = _MONTHLY
    rng = np.random.default_rng(0)
    rf = pd.Series(0.004, index=idx)                        # ~4.9%/yr bill
    ret = rf + pd.Series(rng.normal(0.001, 0.01, len(idx)), index=idx)  # small excess
    s_excess = bt._stats(ret, rf)["Sharpe"]
    s_total = bt._stats(ret, None)["Sharpe"]
    cash_sharpe = bt._stats(rf.copy(), rf)["Sharpe"]        # cash ~ zero excess
    ok = (s_excess < s_total) and (abs(cash_sharpe) < 0.2 or np.isnan(cash_sharpe))
    _check("TC6", ok, f"excess Sharpe {s_excess:.2f} < total {s_total:.2f}; cash excess Sharpe ~0 ({cash_sharpe})")


# --------------------------------------------------------------------------- #
# TC7 — R7: backtest lags the signal by one month (no look-ahead)
# --------------------------------------------------------------------------- #
def tc7_no_lookahead() -> None:
    idx = _MONTHLY
    # two-node return frame (durations from _DUR_MAP: 2.0->1.9, 10.0->8.5)
    node = pd.DataFrame({2.0: pd.Series(rng_seed(idx, 1), index=idx),
                         10.0: pd.Series(rng_seed(idx, 2), index=idx)})
    td = pd.Series(np.where(np.arange(len(idx)) < len(idx) // 2, 8.5, 1.9), index=idx)
    lagged = bt._interpolate_target_return(node, td, lag=1)
    manual = bt._interpolate_target_return(node, td.shift(1), lag=0)
    ok = np.allclose(lagged.dropna().values, manual.reindex(lagged.index).dropna().values)
    _check("TC7", ok, "interp(lag=1) equals interp(shifted target, lag=0)")


def rng_seed(idx, seed):
    return np.random.default_rng(seed).normal(0.003, 0.02, len(idx))


# --------------------------------------------------------------------------- #
# TC8 — R8: integration — strategy beats buy-and-hold 10Y + robust grid
# --------------------------------------------------------------------------- #
def tc8_integration_beats_market() -> None:
    from src.config.indicators import INDICATORS, YIELD_CURVE, CURVE_SPREADS
    from src.data import store
    from src.analysis import quant

    raw = {i.series_id: store.load_series(i.series_id) for i in INDICATORS}
    raw = {k: v for k, v in raw.items() if v is not None and not v.empty}
    yields = {}
    for sid in [y.series_id for y in YIELD_CURVE] + [s["id"] for s in CURVE_SPREADS] + ["T10YIE"]:
        s = store.load_series(sid)
        if s is not None and not s.empty:
            yields[sid] = s
    if len(raw) < 15 or "DGS10" not in yields:
        _check("TC8", True, "SKIPPED — no cached data in local store")
        return
    external = {sid: store.load_series(sid) for sid in ["SOFR", "DFEDTARU", "DFEDTARL"]}
    external = {k: v for k, v in external.items() if v is not None and not v.empty}

    results = quant.analyze_all(INDICATORS, raw)
    z = zb.analyze_zeberg(results, yields=yields, external=external)
    res = bt.backtest_rotator(target_duration=z.target_duration, tilt=z.tilt_series,
                              yields=yields, tx_cost_bp=2.0)
    s = res.stats
    strat, b10 = s.loc["Strategy"], s.loc["Buy-and-hold 10Y"]
    td22 = z.target_duration
    td22 = td22[(td22.index >= "2022-03-01") & (td22.index <= "2022-12-31")]
    conds = {
        "Sharpe>10Y": strat["Sharpe"] > b10["Sharpe"],
        "MaxDD<10Y": strat["MaxDD"] > b10["MaxDD"],
        "CAGR>=10Y-0.5": strat["CAGR"] >= b10["CAGR"] - 0.5,
        "2022 cut<=5y": (td22.max() <= 5.0) if not td22.empty else True,
        "turnover<6": res.turnover_annual < 6.0,
    }
    split = res.split_stats.set_index("Sleeve")
    strat_post = float(split.loc["Strategy", "Post-2010 Sharpe"])
    b10_post = float(split.loc["Buy-and-hold 10Y", "Post-2010 Sharpe"])
    conds["post2010 Sharpe>=0.40"] = strat_post >= 0.40
    conds["post2010 Sharpe>10Y"] = strat_post > b10_post

    # Robustness check: validate behavior across a small guardrail grid rather
    # than relying on a single tuned point.
    lo_grid = [2.3, 2.5, 2.7]
    fe_grid = [0.25, 0.30, 0.35]
    sharpe_wins = 0
    dd_wins = 0
    spreads: list[float] = []
    post_wins = 0
    post_spreads: list[float] = []
    for lo in lo_grid:
        for fe in fe_grid:
            zt = zb.analyze_zeberg(
                results,
                yields=yields,
                external=external,
                hostility_infl_lo=lo,
                hostility_fe_scale=fe,
            )
            if zt is None:
                continue
            bts = bt.backtest_rotator(
                target_duration=zt.target_duration,
                tilt=zt.tilt_series,
                yields=yields,
                tx_cost_bp=2.0,
            )
            stg = bts.stats.loc["Strategy"]
            mkt = bts.stats.loc["Buy-and-hold 10Y"]
            spreads.append(float(stg["Sharpe"] - mkt["Sharpe"]))
            sharpe_wins += int(stg["Sharpe"] > mkt["Sharpe"])
            dd_wins += int(stg["MaxDD"] > mkt["MaxDD"])

            split_g = bts.split_stats.set_index("Sleeve")
            stg_post_g = float(split_g.loc["Strategy", "Post-2010 Sharpe"])
            mkt_post_g = float(split_g.loc["Buy-and-hold 10Y", "Post-2010 Sharpe"])
            post_spreads.append(stg_post_g - mkt_post_g)
            post_wins += int(stg_post_g > mkt_post_g)

    combos = max(1, len(spreads))
    conds["grid Sharpe>=6/9"] = sharpe_wins >= 6
    conds["grid MaxDD>=7/9"] = dd_wins >= 7
    conds["grid med Sharpe spread>0"] = float(np.median(spreads)) > 0.0
    conds["grid post2010 Sharpe>=6/9"] = post_wins >= 6
    conds["grid post med Sharpe spread>0"] = float(np.median(post_spreads)) > 0.0

    detail = (f"strat S={strat['Sharpe']:.2f}/CAGR={strat['CAGR']:.2f}/DD={strat['MaxDD']:.1f} "
              f"vs 10Y S={b10['Sharpe']:.2f}/CAGR={b10['CAGR']:.2f}/DD={b10['MaxDD']:.1f}; "
              f"post2010 S={strat_post:.2f} vs 10Y {b10_post:.2f}; "
              f"grid wins S={sharpe_wins}/{combos}, DD={dd_wins}/{combos}, postS={post_wins}/{combos}; "
              + ", ".join(f"{k}={'Y' if v else 'N'}" for k, v in conds.items()))
    _check("TC8", all(conds.values()), detail)


# --------------------------------------------------------------------------- #
# TC9 — R9: abrupt inflation re-acceleration + tightening forces quick de-risk
# --------------------------------------------------------------------------- #
def tc9_reacceleration_shock_response() -> None:
    idx = _MONTHLY
    n = len(idx)
    pre_n = n // 2
    infl = pd.Series(np.r_[np.full(pre_n, 2.1), np.full(n - pre_n, 4.6)], index=idx)
    # Flat-ish front end pre-shock, then abrupt re-pricing higher.
    dgs2 = pd.Series(np.r_[np.linspace(1.0, 2.0, pre_n), np.linspace(2.0, 8.0, n - pre_n)], index=idx)
    h = zb._policy_hostility(idx, _core(infl), {"DGS2": dgs2})
    target, _, _ = zb._build_duration_signal(idx, h)

    pre = float(target.iloc[pre_n - 1])
    post_3m = float(target.iloc[min(pre_n + 2, n - 1)])
    trough = float(target.iloc[pre_n:].min())
    ok = (pre > 7.5 and post_3m < 5.0 and trough < 3.5)
    _check(
        "TC9",
        ok,
        f"pre={pre:.2f}y, +3m={post_3m:.2f}y, post-shock min={trough:.2f}y",
    )


# --------------------------------------------------------------------------- #
# TC10 — R10: fast disinflation + front-end pivot re-extends duration
# --------------------------------------------------------------------------- #
def tc10_pivot_recovery_symmetry() -> None:
    idx = _MONTHLY
    n = len(idx)
    split = n // 2
    infl = pd.Series(np.r_[np.full(split, 4.8), np.linspace(4.8, 2.1, n - split)], index=idx)
    dgs2 = pd.Series(np.r_[np.linspace(1.0, 5.8, split), np.linspace(5.8, 2.0, n - split)], index=idx)
    h = zb._policy_hostility(idx, _core(infl), {"DGS2": dgs2})
    target, _, _ = zb._build_duration_signal(idx, h)

    low = float(target.iloc[:split].min())
    tail_mean = float(target.iloc[-4:].mean())
    last = float(target.iloc[-1])
    ok = (low < 3.5 and tail_mean > 7.0 and last > 7.5)
    _check(
        "TC10",
        ok,
        f"early min={low:.2f}y, last-4m avg={tail_mean:.2f}y, last={last:.2f}y",
    )


# --------------------------------------------------------------------------- #
# TC11 — R11: conviction is HIGH when signals agree, regime labelled correctly
# --------------------------------------------------------------------------- #
def tc11_conviction_agreement() -> None:
    from src.analysis.conviction import compute_regime
    # All signals point to expansion (leading/coincident +, low recession odds, benign Sahm)
    r = compute_regime(leading=1.2, coincident=1.0, recession_prob_seq=5.0,
                        recession_prob_curve=8.0, sahm=0.0, wei=2.5, reliability=1.0)
    ok = (r.score > 0.5 and r.conviction >= 0.66 and r.conviction_label == "high"
          and r.label == "Expansion")
    _check("TC11", ok, f"score={r.score:+.2f} conviction={r.conviction:.2f} ({r.conviction_label}) label={r.label}")


# --------------------------------------------------------------------------- #
# TC12 — R12: conviction FALLS when signals diverge and with low reliability
# --------------------------------------------------------------------------- #
def tc12_conviction_divergence() -> None:
    from src.analysis.conviction import compute_regime
    # Divergent: leading up but coincident deeply down and high macro recession odds,
    # while curve says low odds — the current live situation.
    div = compute_regime(leading=0.4, coincident=-0.8, recession_prob_seq=90.0,
                          recession_prob_curve=9.0, sahm=0.2, wei=1.0, reliability=1.0)
    agree = compute_regime(leading=-0.9, coincident=-0.9, recession_prob_seq=85.0,
                           recession_prob_curve=80.0, sahm=0.7, wei=-1.0, reliability=1.0)
    # Same divergent signals but stale data -> even lower conviction.
    stale = compute_regime(leading=0.4, coincident=-0.8, recession_prob_seq=90.0,
                           recession_prob_curve=9.0, sahm=0.2, wei=1.0, reliability=0.3)
    ok = (div.conviction < agree.conviction        # disagreement lowers conviction
          and stale.conviction < div.conviction    # stale data lowers it further
          and 0.0 <= div.conviction <= 1.0)
    _check("TC12", ok,
           f"divergent={div.conviction:.2f} < agreeing={agree.conviction:.2f}; stale={stale.conviction:.2f}")


# --------------------------------------------------------------------------- #
# TC13 — R13: leading-signal hit-rate precision/recall/lead vs recessions
# --------------------------------------------------------------------------- #
def tc13_signal_hit_rate() -> None:
    from src.analysis.diagnostics import signal_hit_rate
    idx = _MONTHLY
    sig = pd.Series(0.0, index=idx)
    sig.iloc[10:14] = -0.5     # fresh Iceberg crossing at month 10 (recession follows)
    sig.iloc[60:64] = -0.5     # fresh crossing at 60 (no recession follows -> false positive)
    rec = pd.Series(0.0, index=idx)
    rec.iloc[16:22] = 1.0      # recession onset at month 16 (~6m after first crossing)
    hr = signal_hit_rate(sig, rec, threshold=-0.3, horizon=12, lookback=18)
    ok = (hr.n_crossings == 2 and hr.n_recessions == 1
          and abs(hr.precision - 50.0) < 1e-6 and abs(hr.recall - 100.0) < 1e-6
          and abs(hr.avg_lead_months - 6.0) < 1e-6)
    _check("TC13", ok,
           f"prec={hr.precision:.0f}% recall={hr.recall:.0f}% cross={hr.n_crossings} "
           f"rec={hr.n_recessions} lead={hr.avg_lead_months:.0f}m")


# --------------------------------------------------------------------------- #
# TC14 — R14: Monte Carlo fan widens with horizon and centres on carry
# --------------------------------------------------------------------------- #
def tc14_montecarlo_fan() -> None:
    from src.analysis.montecarlo import simulate_duration_fan
    fan = simulate_duration_fan(duration=8.0, convexity=64.0, carry_pct=4.0,
                                yield_vol_pp=1.0, drift_bp=0.0, n=20000, seed=1)
    spread_6m = fan.p95[5] - fan.p05[5]
    spread_24m = fan.p95[23] - fan.p05[23]
    med_12m = fan.p50[11]
    ok = (spread_24m > spread_6m                     # uncertainty grows with horizon
          and abs(med_12m - 4.0) < 1.5               # 12m median ≈ 1y carry (drift 0)
          and 0.0 <= fan.prob_loss_12m <= 100.0
          and len(fan.terminal_12m) == 20000)
    _check("TC14", ok,
           f"6m spread={spread_6m:.1f} < 24m spread={spread_24m:.1f}; 12m median={med_12m:.2f}%; "
           f"P(loss12m)={fan.prob_loss_12m:.0f}%")


def main() -> int:
    for fn in [tc1_guardrail_cuts_when_hostile, tc2_no_cut_at_target_inflation,
               tc3_no_cut_when_not_tightening, tc4_bounds, tc5_tilt_semantics,
               tc6_excess_sharpe, tc7_no_lookahead, tc8_integration_beats_market,
               tc9_reacceleration_shock_response, tc10_pivot_recovery_symmetry,
               tc11_conviction_agreement, tc12_conviction_divergence,
               tc13_signal_hit_rate, tc14_montecarlo_fan]:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            _RESULTS.append((fn.__name__, False, f"EXCEPTION: {exc}"))
    print("=" * 70)
    for tc, ok, detail in _RESULTS:
        print(f"[{'PASS' if ok else 'FAIL'}] {tc}" + (f" — {detail}" if detail else ""))
    passed = sum(1 for _, ok, _ in _RESULTS if ok)
    print("=" * 70)
    print(f"{passed}/{len(_RESULTS)} tests passed")
    return 0 if passed == len(_RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
