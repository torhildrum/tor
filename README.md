# 📈 Macro Business-Cycle Dashboard

A Streamlit tool for **bond traders** to follow the business cycle, monitor macro
KPIs with quantitative analysis, visualize yields and yield curves, and frame a
short- and long-term bond/yield outlook.

## Features

- **Business-cycle clock** — composite growth vs. inflation momentum places the
  economy in one of four regimes (Recovery, Overheat, Stagflation, Reflation)
  with a heuristic recession probability.
- **KPI scan** — 25+ FRED indicators across Growth, Labor, Inflation, Leading,
  Financial Conditions, Credit, Monetary and Housing, each with z-score,
  percentile, 3/6/12-month momentum, trend classification and a plain-English
  evaluation tailored to bond implications.
- **Yields & curves** — current vs. prior yield curve, historical yields, curve
  spreads (10Y-2Y, 10Y-3M) as recession signals, and a 3D curve surface.
- **Bond outlook engine** — turns the cycle state and KPI signals into directional
  views for the short end (≤2Y) and long end (10Y+), an expected curve-shape
  shift, and an auditable rationale for every call.
- **Cross-asset context** — S&P 500, MOVE (rate vol), US Dollar, gold, oil,
  copper via yfinance.

## Data sources

- **FRED** (requires a free API key) — macro indicators and treasury yields.
- **yfinance** — cross-asset market data (no key required).

## Requirements

- Python 3.10+

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### FRED API key

Get a free key at <https://fredaccount.stlouisfed.org/apikeys>, then either:

1. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and set
   `FRED_API_KEY = "your_key"`, **or**
2. Paste the key into the sidebar at runtime.

## Run

```powershell
streamlit run app.py
```

The app opens in your browser. Use the sidebar to set the history start year or
refresh cached data.

## Email notifications

The app can send email alerts for high-severity nowcast triggers (red alerts)
using SMTP.

Configure in sidebar, or set in `.streamlit/secrets.toml`:

```toml
[EMAIL]
enabled = true
smtp_host = "smtp.example.com"
smtp_port = 587
use_tls = true
use_ssl = false
username = "your_user"
password = "your_password"
from_email = "alerts@example.com"
to_email = "you@example.com"
cooldown_min = 240
```

Only red alerts trigger email sends, and duplicate sends are throttled by the
cooldown window.

## Project structure

```
app.py                       # Streamlit entry point (tabs & layout)
src/
  config/indicators.py       # KPI + yield series definitions (edit here to add data)
  data/fred_client.py        # FRED REST client with caching
  data/market_data.py        # yfinance cross-asset loader
  analysis/quant.py          # transforms, z-scores, momentum, evaluations
  analysis/business_cycle.py # cycle-phase detection & recession probability
  analysis/bond_outlook.py   # short/long-end views & curve-shape engine
  ui/charts.py               # Plotly chart builders
```

## Extending

To track a new indicator, add an `Indicator(...)` entry to `INDICATORS` in
`src/config/indicators.py` — the analysis, KPI table and cycle composite pick it
up automatically.

## Disclaimer

Educational tool. The signals, scores and outlook are heuristic and **not
investment advice**.
