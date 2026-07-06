"""Market data via yfinance for cross-asset context (equities, vol, FX, commodities)."""

from __future__ import annotations

import pandas as pd
import streamlit as st


@st.cache_data(ttl=60 * 30, show_spinner=False)
def fetch_market_history(tickers: list[str], period: str = "5y") -> pd.DataFrame:
    """Return a wide DataFrame of adjusted close prices for the given tickers.

    Columns are ticker symbols. Tickers that fail to download are simply
    omitted. Requires network access; returns an empty frame on total failure.
    """
    try:
        import yfinance as yf
    except ImportError:  # pragma: no cover
        return pd.DataFrame()

    if not tickers:
        return pd.DataFrame()

    try:
        raw = yf.download(
            tickers,
            period=period,
            interval="1d",
            auto_adjust=True,
            progress=False,
            group_by="column",
        )
    except Exception:
        return pd.DataFrame()

    if raw is None or raw.empty:
        return pd.DataFrame()

    # yfinance returns a MultiIndex (field, ticker) for multiple tickers.
    if isinstance(raw.columns, pd.MultiIndex):
        if "Close" in raw.columns.get_level_values(0):
            close = raw["Close"].copy()
        else:
            close = raw.xs(raw.columns.levels[0][0], axis=1, level=0).copy()
    else:
        close = raw[["Close"]].copy()
        close.columns = [tickers[0]]

    return close.dropna(how="all")
