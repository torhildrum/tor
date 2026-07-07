import pandas as pd
from typing import Dict, Tuple


def compute_market_values(prices: Dict[str, float], config: Dict[str, dict], usdnok: float) -> Tuple[Dict[str, float], float]:
    """Compute NOK market values per ticker and total portfolio value."""
    market_values = {}
    total = 0.0
    for t, info in config.items():
        price = prices.get(t)
        if price is None:
            price = 0.0
        shares = info.get("shares", 0)
        val_nok = shares * price * usdnok
        market_values[t] = val_nok
        total += val_nok
    return market_values, total


def compute_current_percentages(market_values: Dict[str, float], total_value: float) -> Dict[str, float]:
    """Compute current percentage allocation per ticker."""
    if total_value == 0:
        return {t: 0.0 for t in market_values}
    return {t: (v / total_value * 100) for t, v in market_values.items()}


def compute_monthly_dividends(market_value_nok: float, yield_pct: float) -> float:
    """Compute monthly dividend in NOK from market value and yield percent."""
    return market_value_nok * (yield_pct / 100) / 12


def compute_rebalance_plan(config: Dict[str, dict], prices: Dict[str, float], total_value: float, usdnok: float) -> pd.DataFrame:
    """Return a DataFrame with target shares, share delta, and estimated NOK cost for rebalancing."""
    rows = []
    for t, info in config.items():
        target_pct = info.get("target_pct", 0) / 100
        current_shares = info.get("shares", 0)
        price = prices.get(t) or 0.0
        current_val = current_shares * price * usdnok
        target_val = total_value * target_pct
        # avoid division by zero
        if price * usdnok > 0:
            target_shares = round(target_val / (price * usdnok))
        else:
            target_shares = 0
        share_delta = target_shares - current_shares
        est_cost_nok = share_delta * price * usdnok
        rows.append({
            "ETF": t,
            "Current %": round((current_val / total_value * 100) if total_value else 0.0, 2),
            "Target %": round(target_pct * 100, 2),
            "Share Delta": int(share_delta),
            "Est Cost NOK": round(est_cost_nok, 2),
        })
    return pd.DataFrame(rows)
