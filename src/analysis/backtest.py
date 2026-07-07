"""Backtest for the Zeberg continuous duration rotator.

Uses an always-invested Treasury sleeve with a continuous target-duration input
from the Zeberg signal engine. Monthly return model:

    carry + roll-down - duration * dY + 0.5 * convexity * dY^2

with turnover-aware transaction costs. Includes benchmark set beyond cash/10Y
to avoid comparing against an unrealistically de-risked baseline.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class BacktestResult:
    equity: pd.DataFrame          # strategy + benchmark equity curves
    returns: pd.DataFrame         # monthly returns by sleeve
    stats: pd.DataFrame           # rows per series, cols: CAGR, Vol, Sharpe, MaxDD
    split_stats: pd.DataFrame     # in/out-of-sample stats by sleeve
    n_months: int
    avg_riskoff_ret: float        # avg monthly strat return while RISK_OFF (%)
    avg_riskon_ret: float
    turnover_annual: float
    hit_rate: float
    trade_log: pd.DataFrame
    ok: bool = True


_DUR_MAP = {2.0: 1.9, 5.0: 4.7, 10.0: 8.5, 20.0: 14.5, 30.0: 18.5}


def _curve_frame(yields: dict[str, pd.Series]) -> pd.DataFrame:
    nodes = {
        2.0: yields.get("DGS2"),
        5.0: yields.get("DGS5"),
        10.0: yields.get("DGS10"),
        20.0: yields.get("DGS20"),
        30.0: yields.get("DGS30"),
    }
    cols = {k: v.resample("ME").last() / 100.0 for k, v in nodes.items() if v is not None and not v.dropna().empty}
    if len(cols) < 3:
        return pd.DataFrame()
    return pd.DataFrame(cols).dropna(how="all").sort_index()


def _node_returns(curve: pd.DataFrame) -> pd.DataFrame:
    """Per-node monthly total return with carry, roll and convexity."""
    if curve.empty:
        return pd.DataFrame()
    out = pd.DataFrame(index=curve.index)
    tenors = sorted(curve.columns.tolist())
    for t in tenors:
        y = curve[t]
        dy = y.diff()
        d = _DUR_MAP.get(float(t), 6.0)
        conv = d * d
        # Approximate roll-down from previous month's local curve slope at tenor t.
        roll = pd.Series(0.0, index=curve.index)
        for i in range(1, len(curve)):
            prev = curve.iloc[i - 1]
            xs = np.array(tenors, dtype=float)
            ys = np.array([float(prev.get(x, np.nan)) for x in tenors], dtype=float)
            valid = ~np.isnan(ys)
            if valid.sum() < 2:
                continue
            xv, yv = xs[valid], ys[valid]
            y_m = float(np.interp(t, xv, yv))
            y_m1 = float(np.interp(max(xv.min(), t - 1.0), xv, yv))
            roll.iloc[i] = d * (y_m - y_m1) / 12.0
        carry = y.shift(1) / 12.0
        out[t] = carry + roll - d * dy + 0.5 * conv * (dy ** 2)
    return out.dropna(how="all")


def _interpolate_target_return(node_ret: pd.DataFrame, target_duration: pd.Series,
                               lag: int = 1) -> pd.Series:
    """Interpolate node returns to a target duration each month.

    The target-duration signal is **lagged by ``lag`` month(s)** so the duration
    held during month *t* is decided from information available at the end of
    month *t-1* (removes look-ahead). Benchmarks pass a constant series, for
    which the lag is a harmless no-op.
    """
    idx = node_ret.index.intersection(target_duration.index)
    if len(idx) == 0:
        return pd.Series(dtype=float)
    nr = node_ret.reindex(idx)
    td = target_duration.reindex(idx).ffill().shift(lag).clip(0.25, 18.0)
    dur_nodes = np.array([_DUR_MAP.get(float(t), 0.0) for t in nr.columns], dtype=float)
    order = np.argsort(dur_nodes)
    d_sorted = dur_nodes[order]
    cols_sorted = list(nr.columns[order])

    vals = []
    for date in idx:
        row = nr.loc[date, cols_sorted]
        if row.isna().all():
            vals.append(np.nan)
            continue
        xv = d_sorted[~row.isna().to_numpy()]
        yv = row.dropna().to_numpy(dtype=float)
        if len(xv) == 0:
            vals.append(np.nan)
        elif len(xv) == 1:
            vals.append(float(yv[0]))
        else:
            vals.append(float(np.interp(float(td.loc[date]), xv, yv)))
    return pd.Series(vals, index=idx, name="Strategy").dropna()


def _duration_benchmark(node_ret: pd.DataFrame, target_dur: float, name: str) -> pd.Series:
    s = _interpolate_target_return(node_ret, pd.Series(target_dur, index=node_ret.index))
    s.name = name
    return s


def _trade_log(target_duration: pd.Series, ret: pd.Series,
               benchmark: pd.Series | None = None,
               on_threshold: float = 6.5) -> pd.DataFrame:
    """Trade attribution from duration-on/off transitions."""
    td = target_duration.reindex(ret.index).ffill()
    on = td > on_threshold
    rows = []
    start = None
    for i in range(1, len(on)):
        if not bool(on.iloc[i - 1]) and bool(on.iloc[i]):
            start = on.index[i]
        elif bool(on.iloc[i - 1]) and not bool(on.iloc[i]) and start is not None:
            end = on.index[i]
            seg = ret.loc[(ret.index >= start) & (ret.index <= end)]
            pnl = float((1.0 + seg).prod() - 1.0) * 100.0 if not seg.empty else np.nan
            bench_pnl = np.nan
            excess = np.nan
            validated = False
            if benchmark is not None:
                bseg = benchmark.reindex(seg.index).dropna()
                if not bseg.empty:
                    bench_pnl = float((1.0 + bseg).prod() - 1.0) * 100.0
                    excess = pnl - bench_pnl
                    validated = bool((pnl > 0.0) and (excess > 0.0))
            rows.append({
                "Entry": start.date(),
                "Exit": end.date(),
                "Months": int(len(seg)),
                "P&L (%)": pnl,
                "Benchmark P&L (%)": bench_pnl,
                "Excess vs benchmark (%)": excess,
                "Validated": "Yes" if validated else "No",
            })
            start = None
    return pd.DataFrame(rows)


def _stats(ret: pd.Series, rf: pd.Series | None = None) -> dict:
    """Return CAGR, Vol, Sharpe, MaxDD. Sharpe is on **excess** return over the
    risk-free bill (``rf`` monthly), so low-duration/cash sleeves are not
    flattered by simply earning the bill."""
    r = ret.dropna()
    if len(r) < 12:
        return {"CAGR": np.nan, "Vol": np.nan, "Sharpe": np.nan, "MaxDD": np.nan}
    equity = (1 + r).cumprod()
    years = len(r) / 12.0
    cagr = equity.iloc[-1] ** (1 / years) - 1
    vol = r.std() * np.sqrt(12)
    excess = r if rf is None else (r - rf.reindex(r.index).fillna(0.0))
    ex_vol = excess.std() * np.sqrt(12)
    sharpe = (excess.mean() * 12) / ex_vol if ex_vol else np.nan
    dd = float((equity / equity.cummax() - 1).min())
    return {"CAGR": cagr * 100, "Vol": vol * 100, "Sharpe": sharpe, "MaxDD": dd * 100}


def _split_stats(returns: pd.DataFrame,
                 split_date: str = "2010-01-01",
                 rf: pd.Series | None = None) -> pd.DataFrame:
    """Compute in-sample vs out-of-sample stats per sleeve."""
    if returns.empty:
        return pd.DataFrame()
    split = pd.Timestamp(split_date)
    rows = []
    for col in returns.columns:
        s = returns[col].dropna()
        pre = s[s.index < split]
        post = s[s.index >= split]
        pre_stats = _stats(pre, rf)
        post_stats = _stats(post, rf)
        rows.append(
            {
                "Sleeve": col,
                "Pre-2010 Sharpe": pre_stats["Sharpe"],
                "Post-2010 Sharpe": post_stats["Sharpe"],
                "Pre-2010 CAGR": pre_stats["CAGR"],
                "Post-2010 CAGR": post_stats["CAGR"],
                "Pre-2010 MaxDD": pre_stats["MaxDD"],
                "Post-2010 MaxDD": post_stats["MaxDD"],
            }
        )
    return pd.DataFrame(rows)


def backtest_rotator(target_duration: pd.Series,
                     tilt: pd.Series,
                     yields: dict[str, pd.Series],
                     market: pd.DataFrame | None = None,
                     risk_on_mode: str = "treasury",
                     tx_cost_bp: float = 2.0) -> BacktestResult | None:
    """Backtest a continuous, always-invested duration strategy.

    Parameters
    ----------
    target_duration:
        Monthly target duration series from Zeberg signal function.
    tilt:
        Monthly tilt in [-1, +1], used for attribution of risk-on/off windows.
    risk_on_mode:
        ``treasury`` (default) keeps all exposure in Treasuries.
        ``equity`` blends in S&P proxy when target duration is very low.
    tx_cost_bp:
        Cost per full-duration turnover unit in basis points.
    """
    curve = _curve_frame(yields)
    if curve.empty or target_duration is None or target_duration.empty:
        return None

    node_ret = _node_returns(curve)
    strat_ret = _interpolate_target_return(node_ret, target_duration)
    if strat_ret.empty:
        return None

    # Optional equity RISK_ON leg: blend in equity when target duration is near minimum.
    eq = pd.Series(dtype=float)
    if risk_on_mode == "equity" and market is not None and "^GSPC" in market.columns:
        eq = market["^GSPC"].dropna().resample("ME").last().pct_change().reindex(strat_ret.index)
        td = target_duration.reindex(strat_ret.index).ffill().clip(0.25, 18.0)
        w_eq = ((2.5 - td) / 2.25).clip(lower=0.0, upper=1.0)
        strat_ret = (1.0 - w_eq) * strat_ret + w_eq * eq.fillna(0.0)

    td = target_duration.reindex(strat_ret.index).ffill().clip(0.25, 18.0)
    turnover = td.diff().abs().fillna(0.0) / (18.0 - 0.25)
    tc = turnover * (tx_cost_bp / 10_000.0)
    strat_ret = strat_ret - tc

    b10 = _duration_benchmark(node_ret.reindex(strat_ret.index), 8.5, "Buy-and-hold 10Y")
    belly = _duration_benchmark(node_ret.reindex(strat_ret.index), 6.0, "Always belly (6y)")
    neutral = _duration_benchmark(node_ret.reindex(strat_ret.index), 4.0, "Duration-neutral (4y)")
    short = _duration_benchmark(node_ret.reindex(strat_ret.index), 1.9, "Short 2Y")

    pieces = [strat_ret.rename("Strategy"), b10, belly, neutral, short]
    if risk_on_mode == "equity" and not eq.dropna().empty:
        sixty_forty = (0.6 * eq.fillna(0.0) + 0.4 * belly.reindex(eq.index).fillna(0.0)).reindex(strat_ret.index)
        sixty_forty.name = "60/40 proxy"
        pieces.append(sixty_forty)

    ret_table = pd.concat(pieces, axis=1).dropna(how="all")
    equity = (1.0 + ret_table.fillna(0.0)).cumprod()

    # Risk-free (3M T-bill) monthly series for excess-return Sharpe.
    bill = yields.get("DGS3MO")
    rf = ((bill.resample("ME").last() / 100.0 / 12.0).reindex(ret_table.index).ffill()
          if bill is not None and not bill.dropna().empty
          else pd.Series(0.0, index=ret_table.index))

    stats = pd.DataFrame({col: _stats(ret_table[col], rf) for col in ret_table.columns}).T
    split_stats = _split_stats(ret_table, rf=rf)

    t = tilt.reindex(strat_ret.index).ffill()
    off = strat_ret[t > 0]
    on = strat_ret[t <= 0]
    bench = ret_table.get("Buy-and-hold 10Y")
    trade_log = _trade_log(td, strat_ret, benchmark=bench)
    if trade_log.empty:
        hit_rate = float("nan")
    else:
        hit_rate = float((trade_log["Validated"] == "Yes").mean() * 100.0)
    return BacktestResult(
        equity=equity,
        returns=ret_table,
        stats=stats,
        split_stats=split_stats,
        n_months=len(strat_ret),
        avg_riskoff_ret=float(off.mean() * 100) if not off.empty else float("nan"),
        avg_riskon_ret=float(on.mean() * 100) if not on.empty else float("nan"),
        turnover_annual=float(turnover.mean() * 12.0),
        hit_rate=hit_rate,
        trade_log=trade_log,
    )
