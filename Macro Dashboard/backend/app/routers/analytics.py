"""
Analytics router: portfolio allocation and performance endpoints
"""
import json
import urllib.request
from datetime import datetime
from typing import List

import pandas as pd
import yfinance as yf
from fastapi import APIRouter, Depends, HTTPException, status, Header, Query
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..auth import decode_token

router = APIRouter()


def get_current_user(authorization: str = Header(None), db: Session = Depends(get_db)) -> models.User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid authorization header")

    token = authorization.replace("Bearer ", "")
    token_data = decode_token(token)
    if not token_data:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    user = db.query(models.User).filter(models.User.email == token_data.email).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


def get_user_portfolio(portfolio_id: str, current_user: models.User, db: Session) -> models.Portfolio:
    portfolio = db.query(models.Portfolio).filter(
        models.Portfolio.id == portfolio_id,
        models.Portfolio.user_id == current_user.id
    ).first()
    if not portfolio:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Portfolio not found")
    return portfolio


def fetch_usdnok_rate() -> float:
    try:
        url = "https://api.exchangerate.host/latest?base=USD&symbols=NOK"
        with urllib.request.urlopen(url, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))
            return float(data["rates"].get("NOK", 1.0))
    except Exception:
        return 1.0


def fetch_price_history(ticker: str, period: str):
    ticker_obj = yf.Ticker(ticker)
    return ticker_obj.history(period=period)["Close"]


def fetch_current_price(ticker: str) -> float:
    try:
        hist = yf.Ticker(ticker).history(period="1d")
        if not hist.empty:
            return float(hist["Close"].iloc[-1])
    except Exception:
        pass
    return 0.0


def calculate_sharpe(returns: pd.Series) -> float:
    if returns.empty or returns.std() == 0:
        return None
    daily_sharpe = returns.mean() / returns.std()
    return float(daily_sharpe * (252 ** 0.5))


@router.get("/portfolios/{portfolio_id}/allocation", response_model=List[schemas.AllocationResponse])
def portfolio_allocation(
    portfolio_id: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    portfolio = get_user_portfolio(portfolio_id, current_user, db)
    holdings = db.query(models.Holding).filter(models.Holding.portfolio_id == portfolio.id).all()
    usdnok = fetch_usdnok_rate()

    total_value = 0.0
    rows = []
    for holding in holdings:
        price = fetch_current_price(holding.ticker)
        value_nok = float(price) * float(holding.shares) * usdnok
        total_value += value_nok
        rows.append({
            "ticker": holding.ticker,
            "asset_class": holding.asset_class,
            "shares": holding.shares,
            "price_usd": price,
            "value_nok": value_nok,
            "current_pct": 0.0,
            "target_pct": 0.0,
            "monthly_dividend_nok": 0.0,
        })

    for row in rows:
        if total_value:
            row["current_pct"] = round(row["value_nok"] / total_value * 100, 2)
        row["target_pct"] = 0.0
        row["monthly_dividend_nok"] = 0.0

    return rows


@router.get("/portfolios/{portfolio_id}/performance", response_model=schemas.PerformanceResponse)
def portfolio_performance(
    portfolio_id: str,
    period: str = Query("6mo", pattern="^(1mo|3mo|6mo|1yr|3yr|ytd)$"),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    portfolio = get_user_portfolio(portfolio_id, current_user, db)
    holdings = db.query(models.Holding).filter(models.Holding.portfolio_id == portfolio.id).all()
    benchmark_ticker = portfolio.benchmark_ticker or "^GSPC"

    if not holdings:
        return {
            "period": period,
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "outperformance": 0.0,
            "sharpe_ratio": None,
        }

    tickers = [holding.ticker for holding in holdings if holding.ticker]
    tickers.append(benchmark_ticker)
    try:
        price_data = yf.download(tickers, period=period, progress=False)["Close"]
    except Exception:
        price_data = pd.DataFrame()

    if price_data.empty:
        return {
            "period": period,
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "outperformance": 0.0,
            "sharpe_ratio": None,
        }

    if isinstance(price_data, pd.Series):
        price_data = price_data.to_frame()

    benchmark_series = price_data[benchmark_ticker].dropna() if benchmark_ticker in price_data.columns else pd.Series(dtype=float)
    portfolio_series = pd.Series(0.0, index=benchmark_series.index)

    for holding in holdings:
        ticker = holding.ticker
        if ticker not in price_data.columns:
            continue
        series = price_data[ticker].reindex(portfolio_series.index).fillna(method="ffill").fillna(method="bfill").fillna(0.0)
        portfolio_series += series * float(holding.shares)

    if portfolio_series.empty or benchmark_series.empty or portfolio_series.iloc[0] == 0:
        return {
            "period": period,
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "outperformance": 0.0,
            "sharpe_ratio": None,
        }

    portfolio_return = float((portfolio_series.iloc[-1] / portfolio_series.iloc[0] - 1) * 100)
    benchmark_return = float((benchmark_series.iloc[-1] / benchmark_series.iloc[0] - 1) * 100)
    outperformance = float(portfolio_return - benchmark_return)

    daily_returns = portfolio_series.pct_change().dropna()
    sharpe_ratio = calculate_sharpe(daily_returns)

    return {
        "period": period,
        "portfolio_return": round(portfolio_return, 2),
        "benchmark_return": round(benchmark_return, 2),
        "outperformance": round(outperformance, 2),
        "sharpe_ratio": round(sharpe_ratio, 2) if sharpe_ratio is not None else None,
    }
