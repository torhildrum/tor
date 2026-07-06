"""Thin FRED API client with Streamlit caching.

Uses the public FRED REST endpoint directly (only ``requests`` needed). The API
key is read from ``st.secrets["FRED_API_KEY"]`` or the ``FRED_API_KEY``
environment variable, or can be passed explicitly.
"""

from __future__ import annotations

import os
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

FRED_BASE = "https://api.stlouisfed.org/fred"
_TIMEOUT = 30


class FredError(RuntimeError):
    """Raised when the FRED API returns an error or no data."""


def resolve_api_key(explicit: str | None = None) -> str | None:
    """Return the FRED API key from the explicit arg, secrets, or env."""
    if explicit:
        return explicit.strip()
    try:
        key = st.secrets.get("FRED_API_KEY")  # type: ignore[attr-defined]
        if key:
            return str(key).strip()
    except Exception:
        pass
    env = os.environ.get("FRED_API_KEY")
    return env.strip() if env else None


@st.cache_data(ttl=60 * 60, show_spinner=False)
def fetch_series(
    series_id: str,
    api_key: str,
    start: str = "1990-01-01",
    end: str | None = None,
    realtime_start: str | None = None,
    realtime_end: str | None = None,
) -> pd.Series:
    """Fetch a single FRED series as a float ``pd.Series`` indexed by date.

    Missing observations ("." in FRED) are dropped. Results are cached for an
    hour keyed on the arguments.
    """
    if not api_key:
        raise FredError("Missing FRED API key.")

    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": start,
    }
    if end:
        params["observation_end"] = end
    if realtime_start:
        params["realtime_start"] = realtime_start
    if realtime_end:
        params["realtime_end"] = realtime_end

    resp = requests.get(f"{FRED_BASE}/series/observations", params=params, timeout=_TIMEOUT)
    if resp.status_code != 200:
        raise FredError(f"FRED error {resp.status_code} for {series_id}: {resp.text[:200]}")

    payload = resp.json()
    obs = payload.get("observations", [])
    if not obs:
        raise FredError(f"No observations returned for {series_id}.")

    frame = pd.DataFrame(obs)
    frame["date"] = pd.to_datetime(frame["date"])
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    series = frame.set_index("date")["value"].dropna()
    series.name = series_id
    return series


@st.cache_data(ttl=60 * 60, show_spinner=False)
def fetch_series_meta(series_id: str, api_key: str) -> dict:
    """Fetch metadata (title, units, frequency, last update) for a series."""
    if not api_key:
        raise FredError("Missing FRED API key.")
    params = {"series_id": series_id, "api_key": api_key, "file_type": "json"}
    resp = requests.get(f"{FRED_BASE}/series", params=params, timeout=_TIMEOUT)
    if resp.status_code != 200:
        raise FredError(f"FRED meta error {resp.status_code} for {series_id}")
    items = resp.json().get("seriess", [])
    return items[0] if items else {}


def fetch_many(
    series_ids: list[str],
    api_key: str,
    start: str = "1990-01-01",
    realtime_start: str | None = None,
    realtime_end: str | None = None,
) -> dict[str, pd.Series]:
    """Fetch multiple series, skipping ones that fail.

    Returns a mapping of ``series_id -> Series``. Failures are recorded on the
    returned dict under ``__errors__``.
    """
    out: dict[str, pd.Series] = {}
    errors: dict[str, str] = {}
    for sid in series_ids:
        try:
            out[sid] = fetch_series(
                sid,
                api_key,
                start=start,
                realtime_start=realtime_start,
                realtime_end=realtime_end,
            )
        except Exception as exc:  # noqa: BLE001 - collect and continue
            errors[sid] = str(exc)
    if errors:
        out["__errors__"] = errors  # type: ignore[assignment]
    return out


def validate_key(api_key: str) -> bool:
    """Return True if the key can fetch a lightweight series."""
    try:
        fetch_series("FEDFUNDS", api_key, start=str(datetime.now().year - 1) + "-01-01")
        return True
    except Exception:
        return False
