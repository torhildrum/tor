"""Calibrated recession-probability model (Estrella–Mishkin style).

Fits a logistic regression of the NBER recession indicator (FRED ``USREC``) on
the **lagged 10Y-3M Treasury spread** (FRED ``T10Y3M``) to produce a genuine
12-month-ahead recession probability, replacing the hand-scored point systems.

The logistic regression is fit with IRLS in pure NumPy (no scipy/sklearn
dependency). Reliability is reported via the in-sample Brier score and AUC.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import streamlit as st

from src.data import fred_client

HORIZON_MONTHS = 12


@dataclass
class RecessionModel:
    intercept: float
    beta_spread: float
    current_prob: float          # P(recession within HORIZON_MONTHS), 0-100
    prob_series: pd.Series       # fitted 12m-ahead probability over history (0-100)
    brier: float
    auc: float
    latest_spread: float
    n_obs: int
    ok: bool = True


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -35, 35)))


def _fit_logit(X: np.ndarray, y: np.ndarray, iters: int = 60) -> np.ndarray:
    """IRLS logistic regression. X includes an intercept column."""
    n, k = X.shape
    beta = np.zeros(k)
    ridge = 1e-6 * np.eye(k)
    for _ in range(iters):
        p = _sigmoid(X @ beta)
        w = np.clip(p * (1 - p), 1e-6, None)
        hessian = X.T @ (X * w[:, None]) + ridge
        grad = X.T @ (y - p)
        try:
            step = np.linalg.solve(hessian, grad)
        except np.linalg.LinAlgError:
            break
        beta = beta + step
        if np.max(np.abs(step)) < 1e-8:
            break
    return beta


def _auc(y: np.ndarray, p: np.ndarray) -> float:
    """Area under ROC via rank statistic (Mann-Whitney U)."""
    pos = p[y == 1]
    neg = p[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    order = np.argsort(p)
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(1, len(p) + 1)
    r_pos = ranks[y == 1].sum()
    return float((r_pos - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


@st.cache_data(ttl=60 * 60, show_spinner=False)
def fit_recession_model(api_key: str, start: str = "1982-01-01") -> RecessionModel | None:
    """Fetch USREC + T10Y3M and fit the 12m-ahead recession probit."""
    try:
        spread = fred_client.fetch_series("T10Y3M", api_key, start=start)
        usrec = fred_client.fetch_series("USREC", api_key, start=start)
    except Exception:
        return None
    if spread.empty or usrec.empty:
        return None

    sp_m = spread.resample("ME").mean().dropna()
    rec_m = usrec.resample("ME").max().reindex(sp_m.index).ffill()

    # Feature = spread at t; target = recession at t + HORIZON.
    target = rec_m.shift(-HORIZON_MONTHS)
    df = pd.DataFrame({"spread": sp_m, "y": target}).dropna()
    if len(df) < 60:
        return None

    X = np.column_stack([np.ones(len(df)), df["spread"].to_numpy()])
    y = df["y"].to_numpy().astype(float)
    beta = _fit_logit(X, y)

    p_hist = _sigmoid(X @ beta)
    brier = float(np.mean((p_hist - y) ** 2))
    auc = _auc(y, p_hist)

    latest_spread = float(sp_m.iloc[-1])
    current_p = float(_sigmoid(np.array([1.0, latest_spread]) @ beta))

    # Full fitted series (12m-ahead prob) indexed by observation date.
    prob_series = pd.Series(_sigmoid(X @ beta) * 100.0, index=df.index, name="recession_prob")

    return RecessionModel(
        intercept=float(beta[0]),
        beta_spread=float(beta[1]),
        current_prob=current_p * 100.0,
        prob_series=prob_series,
        brier=brier,
        auc=auc,
        latest_spread=latest_spread,
        n_obs=len(df),
        ok=True,
    )
