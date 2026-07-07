# Portfolio Tracker

This Streamlit app provides a professional bond portfolio tracker with:

- Live (cached) price fetch via `yfinance` (with graceful fallback)
- Manual or optional live USDNOK FX rate
- Editable holdings and target allocations in the sidebar
- Corrected allocation math and monthly dividend estimates (from market value)
- Historical portfolio chart using either target or market weights
- Rebalancing recommendations (share-level) and estimated NOK cost
- CSV export of snapshots

Run locally:

```bash
pip install -r requirements.txt
streamlit run portfolio_tracker.py
```

Notes:
- By default the app uses manual USDNOK; you can switch to live FX in the sidebar.
- Prices may fail to fetch; when that happens the app warns and uses 0.0 for missing prices — consider entering manual overrides in the sidebar.