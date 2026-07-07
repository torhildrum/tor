import os
import streamlit as st
import pandas as pd
import yfinance as yf
import plotly.express as px
from datetime import datetime
from math import floor
import json
from pathlib import Path
from portfolio_utils import (
    compute_market_values,
    compute_current_percentages,
    compute_monthly_dividends,
    compute_rebalance_plan,
)
from backend_client import PortfolioAPIClient


def refresh_backend_portfolios(client: PortfolioAPIClient):
    status, payload = client.list_portfolios()
    if status == 200 and isinstance(payload, list):
        st.session_state.backend_portfolios = payload
        if payload and not st.session_state.api_portfolio_id:
            st.session_state.api_portfolio_id = payload[0].get("id")
            st.session_state.selected_backend_portfolio_id = payload[0].get("id")
    else:
        st.session_state.backend_portfolios = []


def refresh_backend_holdings(client: PortfolioAPIClient, portfolio_id: str):
    status, payload = client.list_holdings(portfolio_id)
    if status == 200 and isinstance(payload, list):
        st.session_state.backend_holdings = payload
    else:
        st.session_state.backend_holdings = []


def backend_holdings_to_config(holdings):
    config = {}
    for holding in holdings:
        ticker = holding.get("ticker")
        shares = float(holding.get("shares", 0) or 0)
        if ticker:
            config[ticker] = {
                "shares": int(shares),
                "target_pct": 0,
                "yield_pct": get_dividend_yield(ticker) or default_config.get(ticker, {}).get("yield_pct", 0),
            }
    return config


def get_selected_backend_portfolio():
    if not st.session_state.selected_backend_portfolio_id:
        return None
    return next((p for p in st.session_state.backend_portfolios if p.get("id") == st.session_state.selected_backend_portfolio_id), None)


st.set_page_config(page_title="Professional Bond Portfolio Tracker", layout="wide")
st.title("📊 Professional Bond Portfolio Tracker")

# ====================== CONFIG ======================
initial_capital = 3_400_000
default_config = {
    "VGIT": {"target_pct": 55, "shares": 3080, "yield_pct": 3.6},
    "SHY":  {"target_pct": 25, "shares": 1000, "yield_pct": 3.9},
    "TLT":  {"target_pct": 20, "shares": 710, "yield_pct": 4.4},
}

# Persistence
config_file = Path("portfolio_config.json")
api_base_url = os.getenv("PORTFOLIO_API_BASE_URL", "http://127.0.0.1:8000/api/v1")

if "api_token" not in st.session_state:
    st.session_state.api_token = None
if "api_portfolio_id" not in st.session_state:
    st.session_state.api_portfolio_id = None
if "api_status" not in st.session_state:
    st.session_state.api_status = ""
if "backend_portfolios" not in st.session_state:
    st.session_state.backend_portfolios = []
if "backend_holdings" not in st.session_state:
    st.session_state.backend_holdings = []
if "selected_backend_portfolio_id" not in st.session_state:
    st.session_state.selected_backend_portfolio_id = None
if "selected_backend_holding_id" not in st.session_state:
    st.session_state.selected_backend_holding_id = None

# Sidebar: editable holdings and settings
st.sidebar.header("Settings")
usdnok_source = st.sidebar.selectbox("USDNOK Source", ["Manual", "Live (exchangerate.host)"], index=0)
manual_usdnok = st.sidebar.number_input("Manual USDNOK", value=10.60, step=0.01)
use_live_fx = usdnok_source != "Manual"

st.sidebar.markdown("---")
st.sidebar.header("Holdings (editable)")

# Try to load saved config (session first, then file)
saved_config = None
if st.session_state.get("loaded_config"):
    saved_config = st.session_state.get("loaded_config")
elif config_file.exists():
    try:
        with open(config_file) as f:
            saved_config = json.load(f)
    except Exception:
        saved_config = None

@st.cache_data(ttl=3600)
def get_dividend_yield(ticker: str):
    try:
        t = yf.Ticker(ticker)
        info = t.info
        if "dividendYield" in info and info["dividendYield"]:
            yield_val = info["dividendYield"]
            # yfinance returns decimal (e.g., 0.036), but if it's already a percentage (>1), use as-is
            if yield_val < 1:
                return yield_val * 100  # Convert 0.036 to 3.6
            else:
                return yield_val  # Already a percentage
        return None
    except Exception:
        return None

config = {}
for ticker, info in default_config.items():
    init = saved_config.get(ticker, info) if saved_config else info
    shares = st.sidebar.number_input(f"{ticker} shares", value=init["shares"], step=1, key=f"{ticker}_shares")
    target = st.sidebar.number_input(f"{ticker} target %", value=init["target_pct"], min_value=0, max_value=100, key=f"{ticker}_target")
    
    # Fetch yield from data; fallback to default if fetch fails
    yield_pct = get_dividend_yield(ticker)
    if yield_pct is None:
        yield_pct = init["yield_pct"]
    
    config[ticker] = {"shares": int(shares), "target_pct": int(target), "yield_pct": float(yield_pct)}

st.markdown(f"**Portfolio Size (initial):** {initial_capital:,.0f} NOK")

# Save / Load buttons
if st.sidebar.button("Save config to file"):
    try:
        with open(config_file, "w") as f:
            json.dump(config, f, indent=2)
        st.sidebar.success(f"Saved config to {config_file}")
    except Exception as e:
        st.sidebar.error(f"Failed to save config: {e}")

if st.sidebar.button("Load config from file"):
    if config_file.exists():
        try:
            with open(config_file) as f:
                loaded = json.load(f)
            st.session_state["loaded_config"] = loaded
            st.experimental_rerun()
        except Exception as e:
            st.sidebar.error(f"Failed to load config: {e}")
    else:
        st.sidebar.warning("No saved config file found.")

@st.cache_data(ttl=3600)
def get_price(ticker: str):
    try:
        hist = yf.Ticker(ticker).history(period="1d")
        return round(hist['Close'].iloc[-1], 2)
    except Exception:
        return None

@st.cache_data(ttl=3600)
def get_usdnok_live():
    try:
        r = yf.utils.get_json("https://api.exchangerate.host/latest?base=USD&symbols=NOK")
        return float(r["rates"]["NOK"])
    except Exception:
        return None

# Fetch prices
prices = {}
price_failures = []
for etf in config:
    p = get_price(etf)
    prices[etf] = p
    if p is None:
        price_failures.append(etf)

# Determine FX
usdnok = manual_usdnok
fx_last_updated = None
if use_live_fx:
    live_fx = get_usdnok_live()
    if live_fx:
        usdnok = live_fx
        fx_last_updated = datetime.now()

if price_failures:
    st.warning(f"Price fetch failed for: {', '.join(price_failures)}. Using manual overrides or last-known values.")

# Compute market values (first pass) and total
market_values, total_value = compute_market_values(prices, config, usdnok)
current_pcts = compute_current_percentages(market_values, total_value)

st.sidebar.markdown("---")
st.sidebar.header("Cloud Sync")
api_email = st.sidebar.text_input("API email", key="api_email")
api_password = st.sidebar.text_input("API password", type="password", key="api_password")

if st.sidebar.button("Login"):
    try:
        client = PortfolioAPIClient(api_base_url)
        _, payload = client.login(api_email, api_password)
        if isinstance(payload, dict) and payload.get("access_token"):
            st.session_state.api_token = payload["access_token"]
            st.session_state.api_status = "Connected to backend"
            st.sidebar.success("Logged in to backend")
            client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
            refresh_backend_portfolios(client)
            if st.session_state.selected_backend_portfolio_id:
                refresh_backend_holdings(client, st.session_state.selected_backend_portfolio_id)
        else:
            st.sidebar.error(f"Login failed: {payload}")
    except Exception as exc:
        st.sidebar.error(f"Login failed: {exc}")

if st.sidebar.button("Sign up"):
    try:
        client = PortfolioAPIClient(api_base_url)
        _, payload = client.signup(api_email, api_password)
        st.session_state.api_status = "Account created"
        st.sidebar.success("Account created; you can now log in")
    except Exception as exc:
        st.sidebar.error(f"Signup failed: {exc}")

if st.session_state.api_token:
    st.sidebar.success("Backend authenticated")

    portfolio_name = st.sidebar.text_input("New portfolio name", value="Streamlit Portfolio", key="new_portfolio_name")
    portfolio_description = st.sidebar.text_area("New portfolio description", value="Synced from Streamlit tracker", key="new_portfolio_description")
    portfolio_benchmark = st.sidebar.text_input("Benchmark ticker", value="^GSPC", key="new_portfolio_benchmark")

    existing_portfolios = st.session_state.backend_portfolios or []
    portfolio_ids = [None] + [portfolio.get("id") for portfolio in existing_portfolios]
    selected_index = 0
    if st.session_state.selected_backend_portfolio_id in portfolio_ids:
        selected_index = portfolio_ids.index(st.session_state.selected_backend_portfolio_id)
    selected_portfolio_id = st.sidebar.selectbox(
        "Select backend portfolio",
        options=portfolio_ids,
        format_func=lambda pid: "New portfolio" if pid is None else next((p.get("name") for p in existing_portfolios if p.get("id") == pid), "Unknown portfolio"),
        index=selected_index,
        key="selected_backend_portfolio_id",
    )
    st.session_state.selected_backend_portfolio_id = selected_portfolio_id
    if selected_portfolio_id:
        if st.session_state.backend_holdings and st.session_state.backend_holdings[0].get("portfolio_id") != selected_portfolio_id:
            st.session_state.backend_holdings = []
        st.session_state.api_portfolio_id = selected_portfolio_id
        selected_portfolio = next((p for p in existing_portfolios if p.get("id") == selected_portfolio_id), None)
        if selected_portfolio:
            st.sidebar.caption(f"Using backend portfolio: {selected_portfolio.get('name')} ({selected_portfolio.get('benchmark_ticker', '^GSPC')})")
            if not st.session_state.backend_holdings:
                refresh_backend_holdings(PortfolioAPIClient(api_base_url, st.session_state.api_token), selected_portfolio_id)

    if st.sidebar.button("Refresh portfolios"):
        try:
            client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
            refresh_backend_portfolios(client)
            st.sidebar.success("Refreshed portfolio list")
        except Exception as exc:
            st.sidebar.error(f"Refresh failed: {exc}")

    if st.sidebar.button("Create portfolio"):
        try:
            client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
            _, portfolio = client.create_portfolio(portfolio_name, portfolio_description, portfolio_benchmark)
            st.session_state.api_portfolio_id = portfolio["id"]
            st.session_state.selected_backend_portfolio_id = portfolio["id"]
            refresh_backend_portfolios(client)
            st.sidebar.success("Created backend portfolio")
        except Exception as exc:
            st.sidebar.error(f"Create portfolio failed: {exc}")

    def sync_local_config_to_backend(selected_portfolio_id: str):
        client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
        _, existing_holdings = client.list_holdings(selected_portfolio_id)
        existing_holdings_map = {
            holding.get("ticker"): holding for holding in existing_holdings or [] if isinstance(holding, dict) and holding.get("ticker")
        }

        local_tickers = set(config.keys())
        backend_tickers = set(existing_holdings_map.keys())

        # Update existing holdings and create new ones
        for ticker, info in config.items():
            holding_data = {
                "ticker": ticker,
                "shares": float(info["shares"]),
                "asset_class": "Equities",
                "cost_basis_total": round(market_values.get(ticker, 0.0), 2),
                "cost_basis_per_share": round(prices.get(ticker) or 0.0, 2),
                "purchase_date": datetime.today().strftime("%Y-%m-%d"),
            }
            if ticker in existing_holdings_map:
                holding_id = existing_holdings_map[ticker]["id"]
                client.update_holding(selected_portfolio_id, holding_id, holding_data)
            else:
                client.create_holding(selected_portfolio_id, holding_data)

        # Delete holdings that exist in backend but are no longer in local config
        for ticker in backend_tickers - local_tickers:
            holding_id = existing_holdings_map[ticker]["id"]
            client.delete_holding(selected_portfolio_id, holding_id)

        refresh_backend_holdings(client, selected_portfolio_id)

    if st.sidebar.button("Sync to backend"):
        try:
            client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
            if not selected_portfolio_id:
                _, portfolio = client.create_portfolio(portfolio_name, portfolio_description, portfolio_benchmark)
                selected_portfolio_id = portfolio["id"]
                st.session_state.api_portfolio_id = selected_portfolio_id
                st.session_state.selected_backend_portfolio_id = selected_portfolio_id
                refresh_backend_portfolios(client)

            st.session_state.api_portfolio_id = selected_portfolio_id
            sync_local_config_to_backend(selected_portfolio_id)
            st.session_state.api_status = "Synced holdings to backend"
            st.sidebar.success("Portfolio synced to backend")
        except Exception as exc:
            st.sidebar.error(f"Sync failed: {exc}")

    if selected_portfolio_id:
        st.sidebar.markdown("---")
        st.sidebar.subheader("Backend holdings")
        if st.sidebar.button("Refresh holdings", key="refresh_backend_holdings"):
            try:
                client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
                refresh_backend_holdings(client, selected_portfolio_id)
                st.sidebar.success("Refreshed holdings")
            except Exception as exc:
                st.sidebar.error(f"Refresh holdings failed: {exc}")

        backend_holdings = st.session_state.backend_holdings or []
        holding_ids = [holding.get("id") for holding in backend_holdings]
        if holding_ids:
            selected_holding_id = st.sidebar.selectbox(
                "Select holding",
                options=holding_ids,
                format_func=lambda hid: next((f"{h.get('ticker')} ({h.get('shares')})" for h in backend_holdings if h.get('id') == hid), "Unknown"),
                key="selected_backend_holding_id",
            )
            selected_holding = next((h for h in backend_holdings if h.get("id") == selected_holding_id), None)
            if selected_holding:
                update_shares = st.sidebar.number_input(
                    "Shares",
                    value=float(selected_holding.get("shares", 0) or 0),
                    step=0.01,
                    key="update_holding_shares",
                )
                update_asset_class = st.sidebar.text_input(
                    "Asset class",
                    value=selected_holding.get("asset_class", "Equities"),
                    key="update_holding_asset_class",
                )
                update_cost_basis_total = st.sidebar.number_input(
                    "Cost basis total",
                    value=float(selected_holding.get("cost_basis_total", 0) or 0),
                    step=0.01,
                    key="update_holding_cost_basis_total",
                )
                update_cost_basis_per_share = st.sidebar.number_input(
                    "Cost basis per share",
                    value=float(selected_holding.get("cost_basis_per_share", 0) or 0),
                    step=0.01,
                    key="update_holding_cost_basis_per_share",
                )
                update_purchase_date = st.sidebar.date_input(
                    "Purchase date",
                    value=datetime.strptime(selected_holding.get("purchase_date", datetime.today().strftime("%Y-%m-%d")), "%Y-%m-%d").date(),
                    key="update_holding_purchase_date",
                )
                if st.sidebar.button("Update holding", key="update_holding_button"):
                    try:
                        client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
                        client.update_holding(
                            selected_portfolio_id,
                            selected_holding_id,
                            {
                                "shares": update_shares,
                                "asset_class": update_asset_class,
                                "cost_basis_total": update_cost_basis_total,
                                "cost_basis_per_share": update_cost_basis_per_share,
                                "purchase_date": update_purchase_date.strftime("%Y-%m-%d"),
                            },
                        )
                        refresh_backend_holdings(client, selected_portfolio_id)
                        st.sidebar.success("Holding updated")
                    except Exception as exc:
                        st.sidebar.error(f"Update holding failed: {exc}")
                if st.sidebar.button("Delete holding", key="delete_holding_button"):
                    try:
                        client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
                        client.delete_holding(selected_portfolio_id, selected_holding_id)
                        refresh_backend_holdings(client, selected_portfolio_id)
                        st.sidebar.success("Holding deleted")
                    except Exception as exc:
                        st.sidebar.error(f"Delete holding failed: {exc}")

        st.sidebar.markdown("---")
        st.sidebar.subheader("Add backend holding")
        new_holding_ticker = st.sidebar.text_input("New ticker", value="", key="new_holding_ticker")
        new_holding_shares = st.sidebar.number_input("Shares", min_value=0.0, value=0.0, step=0.01, key="new_holding_shares")
        new_holding_asset_class = st.sidebar.text_input("Asset class", value="Equities", key="new_holding_asset_class")
        new_holding_cost_basis_total = st.sidebar.number_input("Cost basis total", min_value=0.0, value=0.0, step=0.01, key="new_holding_cost_basis_total")
        new_holding_cost_basis_per_share = st.sidebar.number_input("Cost basis per share", min_value=0.0, value=0.0, step=0.01, key="new_holding_cost_basis_per_share")
        new_holding_purchase_date = st.sidebar.date_input("Purchase date", datetime.today().date(), key="new_holding_purchase_date")
        if st.sidebar.button("Create holding", key="create_holding_button"):
            try:
                client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
                client.create_holding(
                    selected_portfolio_id,
                    {
                        "ticker": new_holding_ticker.upper(),
                        "shares": new_holding_shares,
                        "asset_class": new_holding_asset_class,
                        "cost_basis_total": new_holding_cost_basis_total,
                        "cost_basis_per_share": new_holding_cost_basis_per_share,
                        "purchase_date": new_holding_purchase_date.strftime("%Y-%m-%d"),
                    },
                )
                refresh_backend_holdings(client, selected_portfolio_id)
                st.sidebar.success("Holding created")
            except Exception as exc:
                st.sidebar.error(f"Create holding failed: {exc}")

    if st.sidebar.button("Load from backend"):
        try:
            client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
            if selected_portfolio_id:
                portfolio = next((p for p in existing_portfolios if p.get("id") == selected_portfolio_id), None)
                if not portfolio:
                    _, portfolios = client.list_portfolios()
                    if portfolios and isinstance(portfolios, list):
                        portfolio = next((p for p in portfolios if p.get("id") == selected_portfolio_id), None)
            else:
                _, portfolios = client.list_portfolios()
                portfolio = portfolios[0] if isinstance(portfolios, list) and portfolios else None

            if portfolio:
                st.session_state.api_portfolio_id = portfolio["id"]
                st.session_state.selected_backend_portfolio_id = portfolio["id"]
                _, holdings = client.list_holdings(portfolio["id"])
                if holdings and isinstance(holdings, list) and holdings:
                    loaded_config = {}
                    for holding in holdings:
                        ticker = holding.get("ticker")
                        shares = float(holding.get("shares", 0) or 0)
                        if ticker:
                            loaded_config[ticker] = {
                                "shares": int(shares),
                                "target_pct": 0,
                                "yield_pct": get_dividend_yield(ticker) or default_config.get(ticker, {}).get("yield_pct", 0),
                            }
                    st.session_state["loaded_config"] = loaded_config
                    st.session_state.backend_holdings = holdings
                    st.session_state.api_status = "Loaded holdings from backend"
                    st.sidebar.success("Loaded holdings from backend")
                    st.rerun()
                else:
                    st.sidebar.info("No holdings found in the backend portfolio")
            else:
                st.sidebar.info("No portfolios found in backend")
        except Exception as exc:
            st.sidebar.error(f"Load failed: {exc}")

    if selected_portfolio_id and st.sidebar.button("Fetch backend analytics"):
        try:
            client = PortfolioAPIClient(api_base_url, st.session_state.api_token)
            _, allocation = client.get_portfolio_allocation(selected_portfolio_id)
            _, performance = client.get_portfolio_performance(selected_portfolio_id)
            st.session_state.backend_allocation = allocation
            st.session_state.backend_performance = performance
            st.sidebar.success("Fetched backend analytics")
        except Exception as exc:
            st.sidebar.error(f"Analytics fetch failed: {exc}")

if st.session_state.api_status:
    st.sidebar.caption(st.session_state.api_status)

selected_backend_portfolio = get_selected_backend_portfolio()
if selected_backend_portfolio:
    st.sidebar.markdown("---")
    st.sidebar.subheader("Selected Backend Portfolio")
    st.sidebar.write(f"**{selected_backend_portfolio.get('name')}**")
    st.sidebar.write(selected_backend_portfolio.get('description', 'No description'))
    st.sidebar.write(f"Benchmark: {selected_backend_portfolio.get('benchmark_ticker', '^GSPC')}")

    backend_tickers = {holding.get("ticker") for holding in st.session_state.backend_holdings or [] if holding.get("ticker")}
    local_tickers = set(config.keys())
    only_local = sorted(local_tickers - backend_tickers)
    only_backend = sorted(backend_tickers - local_tickers)

    st.markdown("### Backend / Local Portfolio Comparison")
    cols = st.columns(3)
    cols[0].metric("Local holdings", len(local_tickers))
    cols[1].metric("Backend holdings", len(backend_tickers))
    cols[2].metric("Matched tickers", len(local_tickers & backend_tickers))

    if only_local:
        st.warning(f"Local-only tickers: {', '.join(only_local)}")
    if only_backend:
        st.info(f"Backend-only tickers: {', '.join(only_backend)}")

    if st.session_state.backend_holdings:
        st.subheader("Backend holdings detail")
        backend_df = pd.DataFrame(st.session_state.backend_holdings)
        display_cols = [col for col in ["ticker", "shares", "asset_class", "cost_basis_total", "cost_basis_per_share", "purchase_date"] if col in backend_df.columns]
        st.dataframe(backend_df[display_cols], use_container_width=True)

st.header("Current Portfolio Status")

# Compute monthly dividends per holding
monthly_divs = {
    t: compute_monthly_dividends(market_values[t], config[t]["yield_pct"]) for t in config
}

# Build display dataframe (keep numeric columns for export)
rows = []
for t, info in config.items():
    price = prices.get(t) or 0.0
    shares = info["shares"]
    val_nok = market_values.get(t, 0.0)
    rows.append({
        "ETF": t,
        "Price USD": price,
        "Shares": shares,
        "Value NOK": int(val_nok),
        "Current %": round(current_pcts.get(t, 0.0), 2),
        "Target %": info["target_pct"],
        "Monthly Dividend NOK": round(monthly_divs.get(t, 0.0), 2),
    })

df = pd.DataFrame(rows)
st.dataframe(df.set_index("ETF"), use_container_width=True)

st.metric("Total Portfolio Value (NOK)", f"{int(total_value):,}", f"{int(total_value - initial_capital):,}")

# Portfolio KPIs
total_monthly_div = sum(monthly_divs.values())
st.info(f"Estimated Monthly Dividends: {int(total_monthly_div):,} NOK — Portfolio yield ~ {total_monthly_div*12/total_value*100 if total_value else 0:.2f}%")

if st.session_state.backend_holdings and not selected_backend_portfolio:
    st.subheader("Backend Portfolio Holdings")
    backend_df = pd.DataFrame(st.session_state.backend_holdings)
    if not backend_df.empty:
        display_columns = [col for col in ["ticker", "shares", "asset_class", "cost_basis_total", "cost_basis_per_share", "purchase_date"] if col in backend_df.columns]
        st.dataframe(backend_df[display_columns], use_container_width=True)
        if st.button("Load backend holdings into local tracker"):
            st.session_state.loaded_config = backend_holdings_to_config(st.session_state.backend_holdings)
            st.session_state.api_status = "Loaded backend holdings into local config"
            st.success("Backend holdings loaded to local tracker")
            st.experimental_rerun()

if st.session_state.get("backend_allocation"):
    st.subheader("Backend Allocation")
    try:
        alloc_df = pd.DataFrame(st.session_state.backend_allocation)
        st.dataframe(alloc_df.set_index("ticker"), use_container_width=True)
    except Exception:
        st.write(st.session_state.backend_allocation)

if st.session_state.get("backend_performance"):
    st.subheader("Backend Performance")
    perf = st.session_state.backend_performance
    st.metric("Portfolio Return", f"{perf.get('portfolio_return', 0):.2f}%")
    st.metric("Benchmark Return", f"{perf.get('benchmark_return', 0):.2f}%")
    st.metric("Outperformance", f"{perf.get('outperformance', 0):.2f}%")
    if perf.get("sharpe_ratio") is not None:
        st.caption(f"Sharpe Ratio: {perf.get('sharpe_ratio')}")

# ====================== PERFORMANCE GRAPHS ======================
st.header("Portfolio Performance")

col1, col2 = st.columns(2)

with col1:
    st.subheader("Portfolio Value Trend")
    try:
        hist = yf.download(list(config.keys()), period="6mo")["Close"]
        # Calculate portfolio value using actual shares (not weights)
        shares_series = pd.Series({t: config[t]["shares"] for t in config})
        shares_series = shares_series.reindex(hist.columns).fillna(0)
        portfolio_hist = (hist * shares_series).sum(axis=1) * usdnok
        fig1 = px.line(portfolio_hist, title="Portfolio Value Over Time (NOK)")
        fig1.update_yaxes(tickprefix="NOK ")
        st.plotly_chart(fig1, use_container_width=True)
    except Exception as e:
        st.error(f"Failed to build historical chart: {e}")

with col2:
    st.subheader("Total Return Projection")
    dates = pd.date_range(end=datetime.today(), periods=730)  # 2 years
    total_return = [total_value * (1 + i * 0.0004) for i in range(730)]  # ~8% annualized approx
    fig2 = px.line(x=dates, y=total_return, title="Projected Total Return (Price + Dividends)")
    st.plotly_chart(fig2, use_container_width=True)

# ====================== REBALANCING ======================
st.header("Rebalancing Suggestion")
rebalance_df = compute_rebalance_plan(config, prices, total_value, usdnok)
st.dataframe(rebalance_df.set_index("ETF"), use_container_width=True)

# Export snapshot
csv = df.reset_index().to_csv(index=False).encode("utf-8")
st.download_button("Export Snapshot CSV", csv, file_name=f"portfolio_snapshot_{datetime.now().date()}.csv", mime="text/csv")

st.success("Tracker ready — edits saved to session. Use Export to save snapshots.")