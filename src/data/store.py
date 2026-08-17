"""Persistent SQLite cache for time-series data.

Stores every fetched FRED/market series locally so the app only calls the
network when the stored copy is missing, does not cover the requested history,
or has gone stale. The database lives at ``data/cache.db`` by default.

Schema
------
``observations(series_id, obs_date, value)`` — one row per data point.
``series_meta(series_id, source, last_fetched, first_obs, last_obs, rows)`` —
freshness bookkeeping used to decide whether a refetch is needed.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

_DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "cache.db"
_LOCK = threading.Lock()


def _db_path() -> Path:
    override = os.environ.get("MACRO_CACHE_DB")
    path = Path(override) if override else _DEFAULT_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), timeout=30, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db() -> None:
    """Create tables if they do not already exist (and migrate old schemas)."""
    with _LOCK, _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS observations (
                series_id TEXT NOT NULL,
                obs_date  TEXT NOT NULL,
                value     REAL,
                PRIMARY KEY (series_id, obs_date)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS series_meta (
                series_id    TEXT PRIMARY KEY,
                source       TEXT,
                last_fetched TEXT,
                fetch_start  TEXT,
                first_obs    TEXT,
                last_obs     TEXT,
                rows         INTEGER
            )
            """
        )
        # Migrate databases created before fetch_start existed.
        cols = {r[1] for r in conn.execute("PRAGMA table_info(series_meta)")}
        if "fetch_start" not in cols:
            conn.execute("ALTER TABLE series_meta ADD COLUMN fetch_start TEXT")


def get_meta(series_id: str) -> dict | None:
    """Return stored metadata for a series, or ``None`` if absent."""
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT series_id, source, last_fetched, fetch_start, first_obs, last_obs, rows "
            "FROM series_meta WHERE series_id = ?",
            (series_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "series_id": row[0],
        "source": row[1],
        "last_fetched": row[2],
        "fetch_start": row[3],
        "first_obs": row[4],
        "last_obs": row[5],
        "rows": row[6],
    }


def get_latest_meta(series_id: str) -> dict | None:
    """Return newest metadata row for a base series id.

    Includes ALFRED-vintage cache ids (``<series_id>__rt_...``) so callers can
    evaluate freshness without needing to know which key variant was used.
    """
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT series_id, source, last_fetched, fetch_start, first_obs, last_obs, rows "
            "FROM series_meta "
            "WHERE series_id = ? OR series_id LIKE ? "
            "ORDER BY last_fetched DESC LIMIT 1",
            (series_id, f"{series_id}__rt_%"),
        ).fetchone()
    if not row:
        return None
    return {
        "series_id": row[0],
        "source": row[1],
        "last_fetched": row[2],
        "fetch_start": row[3],
        "first_obs": row[4],
        "last_obs": row[5],
        "rows": row[6],
    }


def _age_hours(iso_ts: str | None) -> float:
    if not iso_ts:
        return float("inf")
    try:
        ts = datetime.fromisoformat(iso_ts)
    except ValueError:
        return float("inf")
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - ts
    return delta.total_seconds() / 3600.0


def needs_fetch(series_id: str, start: str, max_age_hours: float) -> bool:
    """Decide whether a series must be (re)fetched from source.

    Refetch when: no local copy, the copy was fetched with a *later* start than
    now requested (so earlier history is needed), or the copy is older than
    ``max_age_hours``. A ``fetch_start`` of ``None`` means the series has no
    start constraint (e.g. market data) and skips the history check.
    """
    meta = get_meta(series_id)
    if not meta or not meta.get("rows"):
        return True
    fetch_start = meta.get("fetch_start")
    if fetch_start and start and fetch_start > start:
        return True
    return _age_hours(meta.get("last_fetched")) > max_age_hours


def load_series(series_id: str, start: str | None = None) -> pd.Series | None:
    """Load a stored series as a float ``pd.Series`` (optionally from ``start``)."""
    init_db()
    query = "SELECT obs_date, value FROM observations WHERE series_id = ?"
    params: list = [series_id]
    if start:
        query += " AND obs_date >= ?"
        params.append(start)
    query += " ORDER BY obs_date"
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    if not rows:
        return None
    idx = pd.to_datetime([r[0] for r in rows])
    values = [r[1] for r in rows]
    series = pd.Series(values, index=idx, name=series_id).dropna()
    return series if not series.empty else None


def save_series(series_id: str, series: pd.Series, source: str,
                fetch_start: str | None = None) -> None:
    """Persist a series (full replace) and update its freshness metadata.

    ``fetch_start`` is the ``observation_start`` used when fetching; storing it
    lets :func:`needs_fetch` know how far back the cached copy actually reaches.
    """
    series = series.dropna()
    if series.empty:
        return
    records = [
        (series_id, ts.strftime("%Y-%m-%d"), float(val))
        for ts, val in series.items()
    ]
    now = datetime.now(timezone.utc).isoformat()
    first_obs = series.index.min().strftime("%Y-%m-%d")
    last_obs = series.index.max().strftime("%Y-%m-%d")
    init_db()
    with _LOCK, _connect() as conn:
        conn.execute("DELETE FROM observations WHERE series_id = ?", (series_id,))
        conn.executemany(
            "INSERT OR REPLACE INTO observations (series_id, obs_date, value) "
            "VALUES (?, ?, ?)",
            records,
        )
        conn.execute(
            "INSERT OR REPLACE INTO series_meta "
            "(series_id, source, last_fetched, fetch_start, first_obs, last_obs, rows) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (series_id, source, now, fetch_start, first_obs, last_obs, len(records)),
        )


def summary() -> dict:
    """Return a small overview of the cache for display."""
    init_db()
    with _connect() as conn:
        n_series = conn.execute("SELECT COUNT(*) FROM series_meta").fetchone()[0]
        last = conn.execute("SELECT MAX(last_fetched) FROM series_meta").fetchone()[0]
        n_obs = conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
    return {"series": n_series, "observations": n_obs, "last_fetched": last}


def clear() -> None:
    """Wipe all cached data (used by a force-refresh)."""
    init_db()
    with _LOCK, _connect() as conn:
        conn.execute("DELETE FROM observations")
        conn.execute("DELETE FROM series_meta")
