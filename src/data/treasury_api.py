"""Treasury data fetchers used for auction/supply analytics."""

from __future__ import annotations

import pandas as pd
import requests
import streamlit as st

_BASE = (
    "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/"
    "v1/accounting/od/auctions_query"
)
_TIMEOUT = 30


@st.cache_data(ttl=60 * 60, show_spinner=False)
def fetch_recent_auctions(limit: int = 60) -> pd.DataFrame:
    """Return recent Treasury auctions from FiscalData.

    The endpoint is public and does not require an API key.
    """
    params = {
        "page[size]": str(int(max(10, min(limit, 200)))),
        "sort": "-auction_date",
    }
    try:
        resp = requests.get(_BASE, params=params, timeout=_TIMEOUT)
        if resp.status_code != 200:
            return pd.DataFrame()
        payload = resp.json()
        rows = payload.get("data", [])
        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows)
        # Keep only fields used by the UI, if available.
        keep = [
            "auction_date",
            "security_type",
            "security_term",
            "offering_amount",
            "bid_to_cover_ratio",
            "high_yield",
            "tail",
            "total_tendered",
        ]
        cols = [c for c in keep if c in df.columns]
        if cols:
            df = df[cols]

        if "auction_date" in df.columns:
            df["auction_date"] = pd.to_datetime(df["auction_date"], errors="coerce")
        for col in ["offering_amount", "bid_to_cover_ratio", "high_yield", "tail", "total_tendered"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        return df.sort_values("auction_date", ascending=False) if "auction_date" in df.columns else df
    except Exception:
        return pd.DataFrame()
