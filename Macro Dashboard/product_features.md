# Portfolio Tracker - Feature List

## Phase 0: MVP ✅ (Current / Live)

### Core Tracking
- [ ] `feat_0_01` | Live price fetching via yfinance (cached 1h)
- [ ] `feat_0_02` | Manual USDNOK FX rate input + optional live fetch
- [ ] `feat_0_03` | Editable holdings (shares, target allocation)
- [ ] `feat_0_04` | Real-time portfolio valuation (NOK)
- [ ] `feat_0_05` | Current allocation % calculation (corrected math)

### Analytics & Reporting
- [ ] `feat_0_06` | Monthly dividend estimation per holding
- [ ] `feat_0_07` | Portfolio yield % calculation
- [ ] `feat_0_08` | Historical portfolio value trend (6-month chart)
- [ ] `feat_0_09` | 2-year return projection (linear ~8% annualized)
- [ ] `feat_0_10` | CSV export of portfolio snapshot

### Rebalancing
- [ ] `feat_0_11` | Share-level rebalancing suggestions
- [ ] `feat_0_12` | Estimated NOK cost per trade

### Persistence
- [ ] `feat_0_13` | Save/load config to local JSON file
- [ ] `feat_0_14` | Session-state based editing (edits persist within session)

---

## Phase 1: Core Portfolio Features (Q3-Q4 2026)

### Multi-Asset & Portfolio Support
- [ ] `feat_1_01` | Support 10-50 holdings (unlimited asset classes)
- [ ] `feat_1_02` | Asset class tagging (stocks, bonds, real estate, crypto)
- [ ] `feat_1_03` | Multiple portfolio support (separate accounts/strategies)
- [ ] `feat_1_04` | Portfolio naming & descriptions
- [ ] `feat_1_05` | Quick switch between portfolios (sidebar dropdown)

### Enhanced Data & Inputs
- [ ] `feat_1_06` | Purchase price & cost basis tracking (FIFO/LIFO/avg-cost methods)
- [ ] `feat_1_07` | Manual price override (for private holdings or delays)
- [ ] `feat_1_08` | Transaction history import (CSV upload)
- [ ] `feat_1_09` | Dividend history tracking per holding
- [ ] `feat_1_10` | Corporate action tracking (splits, mergers)

### Enhanced Analytics
- [ ] `feat_1_11` | Realized & unrealized gains/losses (per holding & total)
- [ ] `feat_1_12` | Performance vs. benchmark (e.g., S&P 500, bond indices)
- [ ] `feat_1_13` | Sector allocation breakdown (pie chart)
- [ ] `feat_1_14` | Currency exposure summary (if multi-currency)
- [ ] `feat_1_15` | Income breakdown by source (dividends, interest, capital gains)

### Tax Features
- [ ] `feat_1_16` | Tax lot accounting (track purchase date, cost basis)
- [ ] `feat_1_17` | Tax-gain/loss summary (for tax filing)
- [ ] `feat_1_18` | Tax reporting form generation (preview for 1040 Schedule D)
- [ ] `feat_1_19` | Calendar year tax view (isolated tax year performance)

### User Management & Cloud
- [ ] `feat_1_20` | User authentication (email/password)
- [ ] `feat_1_21` | Cloud sync (portfolio data stored in DB)
- [ ] `feat_1_22` | Data backup & export (full backup as JSON/CSV)
- [ ] `feat_1_23` | Multi-device sync (use same portfolio on mobile & desktop)
- [ ] `feat_1_24` | Share portfolio read-only link (for advisors/family viewing)

### Rebalancing Enhancements
- [ ] `feat_1_25` | Rebalancing frequency settings (quarterly, semi-annual, etc.)
- [ ] `feat_1_26` | Drift tolerance threshold (e.g., rebalance when >5% drift)
- [ ] `feat_1_27` | Dry-run rebalancing (preview without executing)
- [ ] `feat_1_28` | Tax-aware rebalancing (flag holdings with large gains)

---

## Phase 2: Risk & Optimization (Q1-Q2 2027)

### Risk Metrics
- [ ] `feat_2_01` | Volatility calculation (annualized standard deviation)
- [ ] `feat_2_02` | Sharpe ratio per portfolio & holdings
- [ ] `feat_2_03` | Maximum drawdown (historical analysis)
- [ ] `feat_2_04` | Correlation matrix between holdings
- [ ] `feat_2_05` | Value-at-Risk (VaR) at 95% confidence
- [ ] `feat_2_06` | Conditional Value-at-Risk (CVaR)

### Scenario & Stress Testing
- [ ] `feat_2_07` | Historical scenario replay (market crash simulations)
- [ ] `feat_2_08` | User-defined shock scenarios (e.g., -20% stocks, +5% bonds)
- [ ] `feat_2_09` | Portfolio stress test results dashboard
- [ ] `feat_2_10` | Sensitivity analysis (price sensitivity per holding)

### Portfolio Optimization
- [ ] `feat_2_11` | Mean-variance optimization recommendations
- [ ] `feat_2_12` | Efficient frontier visualization
- [ ] `feat_2_13` | Monte Carlo return projections (10,000 paths)
- [ ] `feat_2_14` | Goal-based rebalancing (e.g., minimize volatility given return target)
- [ ] `feat_2_15` | Constrained optimization (min/max allocation per holding)

### Automated Rebalancing
- [ ] `feat_2_16` | Automatic rebalancing triggers (via email alert)
- [ ] `feat_2_17` | Scheduled rebalancing (quarterly, annual)
- [ ] `feat_2_18` | Dollar-cost averaging (DCA) rebalancing recommendations
- [ ] `feat_2_19` | Tax-loss harvesting automation (flag opportunities)
- [ ] `feat_2_20` | One-click rebalancing execution (mock trades)

### Alternative Assets
- [ ] `feat_2_21` | Options portfolio support (calls, puts, spreads)
- [ ] `feat_2_22` | Options Greeks calculation (delta, gamma, vega)
- [ ] `feat_2_23` | Real estate holdings tracking (properties, REITs)
- [ ] `feat_2_24` | Private equity / hedge fund holdings (manual tracking)
- [ ] `feat_2_25` | Crypto holdings integration (live price feeds)

### Advanced Analytics
- [ ] `feat_2_26` | Performance attribution analysis (stock picking vs. allocation)
- [ ] `feat_2_27` | Contribution to portfolio volatility per holding
- [ ] `feat_2_28` | Rolling performance windows (1yr, 3yr, 5yr, YTD)
- [ ] `feat_2_29` | Factor exposure analysis (market, size, value, momentum)

---

## Phase 3: Wealth Planning & Advisors (Q3-Q4 2027)

### Multi-Client & Advisor Tools
- [ ] `feat_3_01` | Multi-client portfolio dashboard (aggregate view)
- [ ] `feat_3_02` | Client performance benchmarking & comparison
- [ ] `feat_3_03` | Advisor access controls (view-only, approve trades, etc.)
- [ ] `feat_3_04` | Audit trail / activity logs (who changed what, when)
- [ ] `feat_3_05` | Bulk portfolio updates (apply allocation change to multiple clients)

### Compliance & Reporting
- [ ] `feat_3_06` | Suitability documentation (record of recommendations)
- [ ] `feat_3_07` | GIPS compliance reporting (if applicable)
- [ ] `feat_3_08` | Regulatory reporting templates (FORM ADV, etc.)
- [ ] `feat_3_09` | Document storage & versioning (compliance archive)
- [ ] `feat_3_10` | Regulatory jurisdiction templates (US, EU, APAC)

### Client Reporting
- [ ] `feat_3_11` | Customizable client report generation (PDF)
- [ ] `feat_3_12` | Quarterly/annual performance summaries
- [ ] `feat_3_13` | Fee tracking & billing integration
- [ ] `feat_3_14` | Contribution/withdrawal history view
- [ ] `feat_3_15` | Client portal (login, view statements, approve rebalancing)

### Goal-Based Planning
- [ ] `feat_3_16` | Create financial goals (retirement, education, purchase)
- [ ] `feat_3_17` | Goal progress tracking (% to target)
- [ ] `feat_3_18` | Retirement income planning (withdrawal strategies)
- [ ] `feat_3_19` | College savings planning (529 optimization)
- [ ] `feat_3_20` | Major purchase planning (timeline, cash flow needs)

### Tax Optimization (Advanced)
- [ ] `feat_3_21` | Tax-loss harvesting automation (execute trades)
- [ ] `feat_3_22` | Charitable giving planning (donor-advised funds)
- [ ] `feat_3_23` | Estate planning integration (beneficiary tracking)
- [ ] `feat_3_24` | Roth conversion analysis (benefits calculation)
- [ ] `feat_3_25` | Income acceleration/deferral modeling

### Integration & APIs
- [ ] `feat_3_26` | Custodian integrations (Fidelity, Schwab, E*TRADE APIs)
- [ ] `feat_3_27` | Trade execution API (paper trading → real trades)
- [ ] `feat_3_28` | Accounting software integration (QuickBooks, Xero)
- [ ] `feat_3_29` | CRM integration (Salesforce, HubSpot for advisors)
- [ ] `feat_3_30` | Webhook support (third-party alerts, automations)

---

## Phase 4: Advanced Features (2028+)

### Advanced Analytics & AI
- [ ] `feat_4_01` | ML-powered anomaly detection (unusual portfolio moves)
- [ ] `feat_4_02` | Predictive return modeling (ML regression, ARIMA forecasts)
- [ ] `feat_4_03` | Sentiment analysis on holdings (news, social media)
- [ ] `feat_4_04` | Portfolio recommendation engine (based on financial goals)
- [ ] `feat_4_05` | Natural language query interface (e.g., "show me dividend yield by sector")

### Market Connectivity
- [ ] `feat_4_06` | Real-time data feeds (Bloomberg terminal, Refinitiv)
- [ ] `feat_4_07` | Alternative data sources (satellite imagery, credit card data)
- [ ] `feat_4_08` | Fixed income analytics (bond duration, convexity, credit spreads)
- [ ] `feat_4_09` | Derivatives market data (volatility indices, options chains)

### International & Multi-Currency
- [ ] `feat_4_10` | Multi-currency portfolio support (base currency selection)
- [ ] `feat_4_11` | Forex hedging recommendations
- [ ] `feat_4_12` | International tax compliance (FATCA, CRS, local reporting)
- [ ] `feat_4_13` | Country risk exposure tracking
- [ ] `feat_4_14` | Currency overlay strategies

### ESG & Impact
- [ ] `feat_4_15` | ESG scoring per holding (integrated from providers)
- [ ] `feat_4_16` | Carbon footprint analysis (scope 1, 2, 3)
- [ ] `feat_4_17` | Impact reporting (SDG alignment, impact metrics)
- [ ] `feat_4_18` | Values-based portfolio constraints
- [ ] `feat_4_19` | ESG factor exposure analysis

### White-Label & Enterprise
- [ ] `feat_4_20` | White-label platform for advisors/firms
- [ ] `feat_4_21` | Custom branding (logo, colors, domain)
- [ ] `feat_4_22` | Admin controls (user management, pricing, feature toggles)
- [ ] `feat_4_23` | SLA & enterprise support (24/7 support, dedicated account manager)
- [ ] `feat_4_24` | Enterprise SSO (SAML, OAuth2)

### Mobile & Offline
- [ ] `feat_4_25` | Native mobile app (iOS/Android)
- [ ] `feat_4_26` | Offline mode (cached data, sync when online)
- [ ] `feat_4_27` | Mobile push notifications (price alerts, rebalancing reminders)
- [ ] `feat_4_28` | Mobile widgets (portfolio snapshot on home screen)

---

## Feature Priority Matrix

### High Priority, High Impact (Phase 1)
- Multi-asset support (`feat_1_01`)
- Cost basis & tax lots (`feat_1_06`, `feat_1_16`)
- Performance benchmarking (`feat_1_12`)
- Cloud sync & authentication (`feat_1_20`, `feat_1_21`)

### High Impact, Medium Priority (Phase 2)
- Risk metrics (`feat_2_01` - `feat_2_06`)
- Optimization recommendations (`feat_2_11` - `feat_2_15`)
- Automated rebalancing (`feat_2_16` - `feat_2_20`)

### Medium Priority, High Impact (Phase 3)
- Multi-client advisor tools (`feat_3_01` - `feat_3_05`)
- Client portal (`feat_3_11` - `feat_3_15`)
- Compliance reporting (`feat_3_06` - `feat_3_10`)

### Nice-to-Have (Phase 4)
- ML/AI features (`feat_4_01` - `feat_4_05`)
- White-label (`feat_4_20` - `feat_4_24`)
- Mobile app (`feat_4_25` - `feat_4_28`)

---

## Dependency Map
```
Phase 0 ✅
  ↓
Phase 1 (Multi-asset, User Mgmt)
  ├→ Phase 2 (Risk Metrics, Optimization)
  │   ├→ Phase 3 (Advisor Tools, Planning)
  │   │   ├→ Phase 4 (ML, White-label)
  │   │
  │   └→ (Alternative: Advanced Analytics)
  │
  └→ Phase 2 (Tax-aware rebalancing) ← Phase 1 (Cost basis)
```
