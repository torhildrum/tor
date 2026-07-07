from portfolio_utils import compute_market_values, compute_current_percentages, compute_monthly_dividends


def test_market_values_and_percentages():
    prices = {"A": 10.0, "B": 20.0}
    config = {"A": {"shares": 10, "target_pct": 50, "yield_pct": 2.0},
              "B": {"shares": 5, "target_pct": 50, "yield_pct": 3.0}}
    usdnok = 10.0
    market_values, total = compute_market_values(prices, config, usdnok)
    assert market_values["A"] == 10 * 10.0 * 10.0
    assert market_values["B"] == 5 * 20.0 * 10.0
    percents = compute_current_percentages(market_values, total)
    # A = 1000, B = 1000 -> 50% each
    assert round(percents["A"], 6) == 50.0
    assert round(percents["B"], 6) == 50.0


def test_monthly_dividend():
    mv = 120000
    yield_pct = 3.6
    md = compute_monthly_dividends(mv, yield_pct)
    assert round(md, 2) == round(120000 * 0.036 / 12, 2)
