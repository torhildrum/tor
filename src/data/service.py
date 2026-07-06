"""Data service: serve from the local store, fetch from source only when stale.

This is the single entry point the app uses for data. Each call consults the
persistent :mod:`src.data.store`; the network (FRED / yfinance) is only touched
for series that are missing, lack the requested history, or have gone stale.
On a network failure it transparently falls back to any stored copy.
"""

from __future__ import annotations

import pandas as pd

from src.config.indicators import MARKET_TICKERS
from src.data import fred_client, market_data, store


def _fred_cache_id(series_id: str, realtime_start: str | None, realtime_end: str | None) -> str:
    """Build a cache key so ALFRED vintages do not overwrite latest-revised data."""
    if not realtime_start and not realtime_end:
        return series_id
    rs = realtime_start or ""
    re = realtime_end or ""
    return f"{series_id}__rt_{rs}_{re}"


def get_fred_many(
    series_ids: list[str],
    api_key: str,
    start: str,
    max_age_hours: float,
    realtime_start: str | None = None,
    realtime_end: str | None = None,
) -> tuple[dict[str, pd.Series], dict[str, str]]:
    """Return ``{series_id: Series}`` plus a ``{series_id: error}`` map.

    Fresh series are read from the store; stale/missing ones are fetched and
    saved. Network failures fall back to the stored copy when available.
    """
    out: dict[str, pd.Series] = {}
    errors: dict[str, str] = {}

    for sid in series_ids:
        cache_id = _fred_cache_id(sid, realtime_start, realtime_end)
        if store.needs_fetch(cache_id, start, max_age_hours):
            try:
                series = fred_client.fetch_series(
                    sid,
                    api_key,
                    start=start,
                    realtime_start=realtime_start,
                    realtime_end=realtime_end,
                )
                store.save_series(cache_id, series, "fred", fetch_start=start)
                out[sid] = series
            except Exception as exc:  # noqa: BLE001 - fall back to cache
                cached = store.load_series(cache_id, start=start)
                if cached is not None:
                    cached.name = sid
                    out[sid] = cached
                else:
                    errors[sid] = str(exc)
        else:
            cached = store.load_series(cache_id, start=start)
            if cached is not None:
                cached.name = sid
                out[sid] = cached
    return out, errors


def get_market(
    tickers: list[str] | None = None,
    period: str = "5y",
    max_age_hours: float = 12.0,
) -> pd.DataFrame:
    """Return a wide DataFrame of market closes, cached in the store.

    yfinance is called once for all tickers only if at least one ticker is
    stale/missing; otherwise everything is served from the store.
    """
    tickers = tickers or list(MARKET_TICKERS.keys())
    # Market history reaches ~5y back; use a fixed start for freshness checks.
    start = (pd.Timestamp.today() - pd.DateOffset(years=5)).strftime("%Y-%m-%d")
    stale = [t for t in tickers if store.needs_fetch(t, start, max_age_hours)]

    if stale:
        fresh = market_data.fetch_market_history(tickers, period=period)
        if fresh is not None and not fresh.empty:
            for col in fresh.columns:
                col_series = fresh[col].dropna()
                if not col_series.empty:
                    store.save_series(str(col), col_series, "yfinance", fetch_start=None)

    columns: dict[str, pd.Series] = {}
    for t in tickers:
        s = store.load_series(t)
        if s is not None:
            columns[t] = s
    if not columns:
        return pd.DataFrame()
    return pd.DataFrame(columns).sort_index()
