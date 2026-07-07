# Portfolio Tracker - Product Requirements

## Legend
- **User Story**: "As a [user], I want [feature], so that [benefit]"
- **Acceptance Criteria**: Specific, testable conditions for acceptance
- **Priority**: P0 (blocking), P1 (high), P2 (medium), P3 (low)

---

## PHASE 1: CORE PORTFOLIO FEATURES

### PR-1.1 | Multi-Asset Support (≤50 Holdings)

**User Story**
- "As a diversified investor, I want to track stocks, bonds, REITs, and alternatives in one portfolio, so that I can see my full asset allocation"

**Requirements**
- Support arbitrary asset classes (stocks, bonds, ETFs, mutual funds, real estate, crypto, private equity)
- Allow tagging holdings by asset class
- Display asset class allocation pie chart
- Filter/sort by asset class
- Support both US and international holdings

**Acceptance Criteria**
1. Add ≥3 holdings of different asset classes (stock, bond, REIT) without errors
2. Portfolio summary shows all holdings with correct asset class label
3. Allocation pie chart groups by asset class and shows correct percentages
4. User can filter holdings by asset class and view only those

**Technical Specs**
- Extend `config` schema: `{"asset_class": str, "country": str}`
- Add `asset_class` dropdown in sidebar (Equities, Fixed Income, Real Estate, Commodities, Crypto, Other)
- New `get_asset_allocation()` function in `portfolio_utils.py`

**Effort**: 3 points | **Timeline**: 1 week | **Priority**: P1

---

### PR-1.2 | Multiple Portfolio Support

**User Story**
- "As a wealth manager with multiple accounts, I want to track separate portfolios (checking, retirement, taxable), so that I can optimize each independently"

**Requirements**
- Create/rename/delete portfolios
- Quick-switch between portfolios (sidebar dropdown)
- Store each portfolio separately in DB/local storage
- Dashboard view showing all portfolios summary

**Acceptance Criteria**
1. User creates portfolio "Retirement IRA" and portfolio "Taxable Brokerage"
2. Can switch between portfolios; sidebar shows correct holdings for active portfolio
3. Editing one portfolio does not affect another
4. Dashboard lists all portfolios with total value, allocation, and performance

**Technical Specs**
- Add `portfolio_id` to config schema
- Create `portfolio_manager.py` with CRUD operations
- Extend database schema: `portfolios (id, name, user_id, created_at, updated_at)`
- Add sidebar dropdown for portfolio selection + "New Portfolio" button

**Effort**: 5 points | **Timeline**: 2 weeks | **Priority**: P1

---

### PR-1.3 | Cost Basis & Tax Lot Tracking (FIFO/LIFO/Avg-Cost)

**User Story**
- "As a tax-conscious investor, I want to track cost basis per holding and choose accounting methods (FIFO, LIFO, avg-cost), so that I can optimize capital gains"

**Requirements**
- Record purchase price, date, quantity for each lot
- Calculate unrealized gains/losses per lot
- Support FIFO, LIFO, and average-cost lot selection for sales
- Show realized vs. unrealized gains in portfolio view

**Acceptance Criteria**
1. Add holding with 100 shares at $50 and 100 shares at $60 (different dates)
2. FIFO method sells $50 lot first when user sells 100 shares
3. LIFO method sells $60 lot first when user sells 100 shares
4. Average-cost method uses weighted average purchase price
5. Portfolio shows unrealized gain/loss per holding based on current price

**Technical Specs**
- Extend schema: `holdings (id, ticker, shares, cost_basis_total, cost_basis_per_share, purchase_date, method: enum[FIFO, LIFO, AVG_COST])`
- Create `tax_lot.py` module with methods `compute_fifo_cost()`, `compute_lifo_cost()`, `compute_avg_cost()`
- Add UI: "Add Tax Lot" form with date picker, quantity, purchase price
- Display: Realized/Unrealized gains columns in main table

**Effort**: 8 points | **Timeline**: 3 weeks | **Priority**: P1

---

### PR-1.4 | Cloud Sync & User Authentication

**User Story**
- "As a multi-device user, I want to log in and sync my portfolio across devices, so that I can view and edit from anywhere"

**Requirements**
- Email/password authentication (or OAuth2)
- Cloud storage for portfolios (PostgreSQL DB or Firebase)
- Real-time sync across devices
- Data encryption at rest and in transit
- Data backup & restore functionality

**Acceptance Criteria**
1. User signs up with email, sets password
2. User logs in on Device A, creates portfolio with holdings
3. User logs in on Device B, portfolio and holdings are synced
4. Edit on Device B; changes reflect on Device A within 5 seconds
5. User can export full backup as JSON

**Technical Specs**
- Migrate from Streamlit session state → FastAPI backend with JWT auth
- Database: PostgreSQL (user, portfolio, holdings tables)
- API endpoints: `/auth/signup`, `/auth/login`, `/portfolios`, `/holdings`
- Encryption: bcrypt for passwords, TLS for transport
- Backup: `/export` endpoint returns portfolio JSON with timestamp

**Effort**: 13 points | **Timeline**: 4 weeks | **Priority**: P1

---

### PR-1.5 | Performance Benchmarking

**User Story**
- "As an investor, I want to compare my portfolio performance against an index benchmark, so that I know if I'm beating the market"

**Requirements**
- Select benchmark (S&P 500, Bond Index, etc.)
- Calculate outperformance/underperformance vs. benchmark
- Show performance comparison chart (portfolio vs. benchmark)
- Attribution: show which holdings contributed most to outperformance

**Acceptance Criteria**
1. User selects "S&P 500" as benchmark
2. Chart shows portfolio return vs. S&P 500 return side-by-side for 6, 12, 36 months
3. Portfolio outperforms by X% — displayed prominently
4. Attribution table shows top contributors/detractors vs. benchmark

**Technical Specs**
- Add `benchmark_ticker` field to portfolio config (default: "^GSPC")
- Function: `compute_performance_vs_benchmark(portfolio, benchmark_ticker, period)`
- Chart: Plotly `bar` chart with portfolio vs. benchmark
- Attribution: holding-level return minus benchmark weight-adjusted return

**Effort**: 5 points | **Timeline**: 2 weeks | **Priority**: P1

---

### PR-1.6 | Dividend History & Income Tracking

**User Story**
- "As an income-focused investor, I want to track actual dividends received vs. estimated, so that I can validate my dividend projections"

**Requirements**
- Import dividend transaction history (from CSV or manual entry)
- Compare actual vs. projected dividends
- Track dividend income by source (ticker, asset class)
- Calculate yield-on-cost for each holding
- Show total annual income received

**Acceptance Criteria**
1. User imports CSV with dividend transactions (date, ticker, amount)
2. Portfolio shows "Actual YTD Dividends" vs. "Projected YTD Dividends"
3. Variance displayed (e.g., "5% below projection")
4. Breakdown by ticker and asset class
5. Yield-on-cost shown for each holding (actual annual dividend / cost basis)

**Technical Specs**
- Schema: `dividends (id, portfolio_id, ticker, ex_date, payment_date, amount_per_share, total_amount)`
- CSV import parser: parse date, ticker, amount
- Functions: `sum_dividends_by_period()`, `compute_yield_on_cost()`, `compare_actual_vs_projected()`
- UI: "Import Dividends" button → file upload → validation → confirmation

**Effort**: 6 points | **Timeline**: 2.5 weeks | **Priority**: P1

---

### PR-1.7 | Tax Reporting Form Generation (Preview)

**User Story**
- "As a taxpayer, I want to see a preview of my tax liability (realized gains/losses), so that I can estimate taxes and prepare filings"

**Requirements**
- Calculate realized gains/losses for tax year (Jan-Dec)
- Group by holding, asset class, holding period (long-term vs. short-term)
- Generate preview of IRS Schedule D (if US)
- Export tax summary as PDF or CSV for accountant

**Acceptance Criteria**
1. User selects tax year 2026
2. Portfolio shows realized gains/losses breakdown:
   - Long-term capital gains (>1yr holding)
   - Short-term capital gains (<1yr holding)
   - By ticker and asset class
3. Total tax liability estimate (using assumed tax rate)
4. PDF export includes all details

**Technical Specs**
- Function: `compute_realized_gains(portfolio, tax_year)` → returns dict with long-term, short-term, totals
- IRS Schedule D format: https://www.irs.gov/forms-pubs/about-schedule-d-capital-gains-and-losses
- PDF generation: use `reportlab` or `weasyprint`
- Disclaimer: "For informational purposes only. Consult tax professional."

**Effort**: 7 points | **Timeline**: 3 weeks | **Priority**: P2

---

## PHASE 2: RISK & OPTIMIZATION

### PR-2.1 | Risk Metrics: Volatility, Sharpe Ratio, Max Drawdown

**User Story**
- "As a risk-conscious investor, I want to see my portfolio's volatility and Sharpe ratio, so that I can understand risk-adjusted returns"

**Requirements**
- Calculate annualized volatility (standard deviation of returns)
- Compute Sharpe ratio (return above risk-free rate / volatility)
- Calculate maximum drawdown (largest peak-to-trough decline)
- Display risk metrics dashboard with historical trends

**Acceptance Criteria**
1. Risk metrics dashboard shows:
   - Annualized Volatility: 8.5%
   - Sharpe Ratio: 1.2 (using 2% risk-free rate)
   - Max Drawdown: -15.3% (date range)
   - Sortino Ratio (downside volatility focus)
2. Charts show trailing 12-month volatility trend
3. User can toggle between 1y, 3y, 5y lookback periods

**Technical Specs**
- Historical returns: retrieve daily prices, compute log returns
- Volatility: `numpy.std(returns) * sqrt(252)` (252 trading days/year)
- Sharpe: `(portfolio_return - risk_free_rate) / volatility`
- Max Drawdown: `min(cumulative_returns - running_max)`
- Functions in `portfolio_utils.py`: `compute_volatility()`, `compute_sharpe()`, `compute_max_drawdown()`

**Effort**: 6 points | **Timeline**: 2.5 weeks | **Priority**: P1

---

### PR-2.2 | Mean-Variance Optimization

**User Story**
- "As an optimizer, I want to see recommended allocations that minimize portfolio volatility for a given return target, so that I can find the efficient frontier"

**Requirements**
- Implement mean-variance optimization (Markowitz model)
- Generate efficient frontier (risk vs. return curve)
- Show optimal allocation for user-specified return target
- Constrain allocations (min/max per holding)

**Acceptance Criteria**
1. User sets return target: 6% annualized
2. Optimizer suggests allocation that achieves 6% with minimum volatility
3. Efficient frontier chart shows all feasible allocations
4. User can set min/max constraints (e.g., "VGIT max 70%", "TLT min 10%")
5. Comparison table: current allocation vs. recommended allocation

**Technical Specs**
- Library: `scipy.optimize.minimize` or `cvxpy`
- Inputs: expected returns (historical or user input), covariance matrix, constraints
- Outputs: optimal weights, expected return, expected volatility, Sharpe ratio
- UI: sliders for return target, constraints form, "Generate" button
- Visualization: Plotly scatter for efficient frontier + user portfolio marker

**Effort**: 10 points | **Timeline**: 4 weeks | **Priority**: P1

---

### PR-2.3 | Automated Rebalancing Triggers

**User Story**
- "As a busy investor, I want to set rebalancing rules (e.g., rebalance when allocation drifts >5%), so that I can automate my portfolio maintenance"

**Requirements**
- Set rebalancing frequency (quarterly, semi-annual, annual)
- Set drift tolerance (e.g., rebalance if current % vs. target % > 5%)
- Automatic alerts when trigger is met
- One-click execution (mock trades or real integration)

**Acceptance Criteria**
1. User sets: frequency = quarterly, drift = 5%
2. System checks weekly if any holding exceeds 5% drift
3. When triggered, user receives email alert + in-app notification
4. Alert includes recommended rebalancing trades
5. User clicks "Execute" to apply trades (mocked, or real if integrated)

**Technical Specs**
- Scheduler: `APScheduler` or serverless function (AWS Lambda)
- Check frequency: daily or weekly
- Trigger logic: `abs(current_pct - target_pct) > drift_tolerance`
- Notification: email + DB notification table (display in UI)
- Execution: calls `compute_rebalance_plan()`, stores trade records

**Effort**: 8 points | **Timeline**: 3 weeks | **Priority**: P1

---

### PR-2.4 | Tax-Loss Harvesting Opportunities

**User Story**
- "As a tax-optimizer, I want to see holdings with losses, so that I can harvest them to offset gains"

**Requirements**
- Identify holdings currently at a loss
- Calculate potential tax savings from harvesting
- Flag wash-sale risks (buying back similar security within 30 days)
- Suggest replacement securities (similar risk/return profile)

**Acceptance Criteria**
1. User's TLT holding is down 8% → flagged as harvest opportunity
2. Estimated tax savings: $2,500 (at 25% tax bracket)
3. Wash-sale warning: "Cannot buy US Bond Index within 30 days without triggering wash-sale"
4. Suggested replacement: "Consider Vanguard Total Bond Market (BND) with similar duration"
5. One-click to schedule harvest + replacement trade

**Technical Specs**
- Logic: `current_price < cost_basis` → harvest candidate
- Tax savings: `loss * tax_rate` (user configurable)
- Wash-sale rule: 30-day window, flag if holding similar security with same/similar holdings
- Replacement suggestions: screen by asset class, correlation, sector, duration (for bonds)
- Workflow: show harvest candidates table, select, "Execute" creates mock trade

**Effort**: 7 points | **Timeline**: 3 weeks | **Priority**: P2

---

### PR-2.5 | Stress Testing & Scenario Analysis

**User Story**
- "As a risk manager, I want to see how my portfolio performs under stress (e.g., 2008-style market crash), so that I can assess downside risk"

**Requirements**
- Pre-defined scenarios (2008 crisis, 2020 COVID, 2022 rate hike)
- User-defined shock scenarios (e.g., "-20% stocks, +2% bonds")
- Simulate portfolio performance under each scenario
- Show impact on portfolio value and allocation

**Acceptance Criteria**
1. User selects "2008 Financial Crisis" scenario
2. Portfolio is replayed with historical price movements from 2008
3. Result: Portfolio drops 35% over 12 months
4. Comparison: "Your portfolio would have declined more/less than market average"
5. User creates custom scenario: "-30% equity, +5% bond yields"
6. Result: Estimated new portfolio value and allocation shift

**Technical Specs**
- Scenarios: stored as JSON with asset class shocks + correlations
- Simulation: multiply historical returns by shocks, compound over period
- Monte Carlo: optional 10,000 path simulation for probabilistic outcomes
- Metrics: final portfolio value, max drawdown, recovery time
- UI: scenario picker dropdown, custom scenario form (shock % per asset class)

**Effort**: 8 points | **Timeline**: 3 weeks | **Priority**: P2

---

## PHASE 3: WEALTH PLANNING & ADVISORS

### PR-3.1 | Multi-Client Portfolio Dashboard (Advisors)

**User Story**
- "As a wealth advisor, I want to see all client portfolios in one dashboard, so that I can monitor and optimize across my book of business"

**Requirements**
- Aggregate view: total AUM, top holdings, performance, risk metrics
- Client list with filtering (by performance, risk level, asset class)
- Quick-view alerts (portfolios needing rebalancing, underperformers)
- Drill-down to individual client portfolio

**Acceptance Criteria**
1. Dashboard loads showing:
   - Total AUM: $50M
   - Number of clients: 12
   - Average return YTD: 6.3%
   - Average volatility: 9.2%
2. Client list sortable by name, AUM, return, last rebalance date
3. Alerts section: "3 clients need rebalancing", "2 clients underperforming benchmark"
4. Click client → view full portfolio, make recommendations, track changes

**Technical Specs**
- New role: `advisor` (vs. `investor`)
- Query: `SELECT SUM(value), AVG(return), ... FROM portfolios WHERE advisor_id = ?`
- Dashboard components: KPI cards, client list table, alerts list, charts
- Real-time aggregation via DB view or background job

**Effort**: 8 points | **Timeline**: 3 weeks | **Priority**: P1

---

### PR-3.2 | Client Portal & Reporting

**User Story**
- "As a client, I want to view my portfolio on a secure portal and see quarterly reports, so that I can stay informed without calling my advisor"

**Requirements**
- Read-only client portal with login
- Monthly/quarterly performance summaries (PDF download)
- Contribution/withdrawal history
- Advisor messages & announcements
- Rebalancing approval workflow (client can approve/decline suggestions)

**Acceptance Criteria**
1. Client logs in, sees portfolio snapshot and 1-year return
2. "Quarterly Reports" section shows 4 PDFs (Q1-Q4 2025)
3. "Transactions" tab shows all contributions, withdrawals, dividends
4. "Advisor Messages" shows latest recommendation to rebalance
5. Client clicks "Approve Rebalancing" → creates task for advisor

**Technical Specs**
- New role: `client` (read-only on advisor-managed portfolio)
- Client portal: separate UI section with limited features
- Report generation: Jinja2 templates + PDF rendering
- Message queue: DB table `advisor_messages` with client notification
- Approval workflow: `rebalancing_requests` table with status (pending, approved, declined)

**Effort**: 10 points | **Timeline**: 4 weeks | **Priority**: P1

---

### PR-3.3 | Goal-Based Planning Module

**User Story**
- "As a retiree, I want to set a goal (e.g., '$5M by age 70') and see my portfolio progress, so that I can know if I'm on track"

**Requirements**
- Create goals (retirement, education, purchase) with target amount and date
- Simulate portfolio growth to goal target date
- Show probability of success (Monte Carlo)
- Adjust allocation or savings rate to increase probability
- Track progress vs. goal

**Acceptance Criteria**
1. User creates goal: "Retire at 70 with $5M"
2. System projects portfolio to $4.2M by age 70 (based on current return expectations)
3. Probability of success: 68% (Monte Carlo 10k simulations)
4. Recommendation: "Increase annual contributions by $50k/year to reach 85% success probability"
5. Dashboard shows goal progress: currently 64% funded

**Technical Specs**
- Schema: `goals (id, user_id, name, target_amount, target_date, current_amount, status)`
- Simulation: compound portfolio growth + contributions, apply return distribution, count successful paths
- Adjustments: user can modify contribution rate, expected return, retirement spend
- Visualization: goal progress bar, success probability gauge, paths visualization

**Effort**: 12 points | **Timeline**: 4 weeks | **Priority**: P2

---

### PR-3.4 | Regulatory Compliance Reporting

**User Story**
- "As an RIA, I want to generate compliance reports (FORM ADV, suitability records), so that I can pass audits"

**Requirements**
- Store suitability documentation (why recommendation was made)
- Generate FORM ADV reports (RIA regulatory filing)
- Audit trail: who did what, when, why
- Export for compliance review

**Acceptance Criteria**
1. Advisor recommends portfolio → system auto-records suitability doc (return target, risk tolerance, investment objectives)
2. Annual: advisor runs "Compliance Report" → generates FORM ADV Part 2
3. Audit trail shows all actions: recommendations, approvals, executions, with timestamps and user info
4. Export to PDF for compliance department review

**Technical Specs**
- Audit table: `audit_log (id, user_id, action, object_type, object_id, timestamp, details_json)`
- Suitability: `suitability_records (id, recommendation_id, risk_profile, objectives, reasoning)`
- FORM ADV: template-based generation, pre-filled from firm data
- Compliance module: new tab in advisor dashboard

**Effort**: 9 points | **Timeline**: 3 weeks | **Priority**: P2

---

## PHASE 4: ADVANCED FEATURES

### PR-4.1 | ML-Powered Anomaly Detection

**User Story**
- "As an investor, I want to be alerted if my portfolio behaves unusually (e.g., price spike, unexpected correlation change), so that I can investigate quickly"

**Requirements**
- Train ML model on historical portfolio behavior (isolation forest or autoencoder)
- Detect anomalies: unusual price moves, correlation shifts, volatility spikes
- Alert user when anomaly detected (email + notification)
- Explainability: what was anomalous (which holding, what metric)

**Acceptance Criteria**
1. Portfolio has 6 months of historical data → model trained
2. Holding suddenly up 50% on earnings → flagged as anomaly
3. User receives alert: "VGIT price spiked 50% above normal range"
4. Investigation dashboard shows: price chart, volume, news, correlation changes

**Technical Specs**
- Library: `sklearn.ensemble.IsolationForest` or TensorFlow autoencoder
- Features: daily returns, volatility, correlation matrix flattened
- Training: daily historical data, retrain weekly
- Detection: anomaly score threshold (e.g., 0.9), trigger alert if score > threshold
- Explainability: feature importance, closest historical anomaly

**Effort**: 12 points | **Timeline**: 4 weeks | **Priority**: P3

---

### PR-4.2 | Predictive Return Modeling

**User Story**
- "As a planner, I want AI-driven return forecasts (not linear projections), so that I can model portfolio growth more accurately"

**Requirements**
- Train ML regression model on historical returns + macro indicators
- Predict forward returns (1yr, 3yr, 5yr horizons)
- Generate probabilistic forecasts (confidence intervals)
- Update predictions monthly as new data arrives

**Acceptance Criteria**
1. Model predicts S&P 500 returns next 12 months: 5-8% (80% confidence interval)
2. For fixed income: 2-4% (based on duration, yield curve)
3. User sets portfolio allocation → model projects portfolio return range
4. Comparison: model prediction vs. historical average vs. consensus forecast

**Technical Specs**
- Library: `sklearn.linear_model.LinearRegression`, `XGBoost`, or `LSTM`
- Features: historical returns (5-10yr), macro indicators (inflation, unemployment, yield curve, GDP growth)
- Data source: Fred API (macro data), Yahoo Finance (stock/bond returns)
- Retraining: monthly, add latest month of data
- Output: point forecast + confidence interval + model R² score

**Effort**: 14 points | **Timeline**: 5 weeks | **Priority**: P3

---

### PR-4.3 | Custodian Integration (Fidelity, Schwab APIs)

**User Story**
- "As a busy investor, I want my positions to auto-sync from Fidelity, so that I don't have to manually enter them"

**Requirements**
- Connect to custodian APIs (Fidelity, Schwab, E*TRADE)
- Auto-import holdings, prices, transactions, dividends
- Two-way sync: import positions, export rebalancing trades

**Acceptance Criteria**
1. User authorizes app to connect to Fidelity account (OAuth2)
2. Portfolio auto-populates with all holdings from Fidelity
3. Prices update daily from custodian feeds
4. Dividend income auto-imported
5. User approves rebalancing trade → order sent to Fidelity (mocked first)

**Technical Specs**
- Fidelity API: `https://developer.fidelity.com/` (account access, trading)
- Schwab API: Schwab Trader API
- OAuth2 flow: redirect → auth → callback → store token → refresh token
- Endpoints: `/accounts`, `/positions`, `/orders`, `/transactions`
- Error handling: rate limiting, auth failures, network timeouts

**Effort**: 16 points | **Timeline**: 6 weeks | **Priority**: P3

---

### PR-4.4 | White-Label Platform

**User Story**
- "As an RIA, I want to offer this platform to my clients under my brand, so that I can differentiate my service"

**Requirements**
- Customizable UI (logo, colors, branding, domain)
- Admin controls for feature toggles, pricing tiers, client limits
- Client onboarding workflow (white-labeled signup)
- Usage analytics & billing

**Acceptance Criteria**
1. RIA uploads logo + brand colors → platform rebranded
2. RIA sets pricing: "Basic $10/mo, Pro $50/mo"
3. Clients sign up with RIA's branding (no mention of white-label provider)
4. RIA sees analytics: 50 clients, 10% monthly growth, $8k MRR

**Technical Specs**
- Multi-tenancy: `firm_id` in all tables, tenant data isolation
- Branding config: `tenant_settings (firm_id, logo_url, primary_color, secondary_color, domain, name)`
- Feature toggles: `feature_flags (firm_id, feature_key, enabled)` (e.g., `goals_enabled`, `tax_harvesting_enabled`)
- Pricing: `pricing_tiers (firm_id, tier_name, monthly_price, max_clients, features_json)`
- Admin dashboard: new section for tenant admins

**Effort**: 18 points | **Timeline**: 7 weeks | **Priority**: P4

---

## Non-Functional Requirements (All Phases)

### Performance
- **Dashboard Load Time**: <2 seconds (portfolio with 50 holdings)
- **Chart Rendering**: <1 second (6-month chart with daily data)
- **API Response Time**: <500ms (p95)
- **Database Query Optimization**: index on `user_id`, `portfolio_id`, `ticker`

### Scalability
- **Peak Users**: 10,000 concurrent (Phase 2+)
- **Data Volume**: 1M portfolios, 50M holdings, 1B transactions
- **Horizontal Scaling**: Stateless API, load-balanced deployment
- **Caching**: Redis cache for prices, allocations (TTL 1 hour)

### Security
- **Authentication**: JWT with 24hr expiry, refresh token rotation
- **Authorization**: Role-based (investor, advisor, admin)
- **Data Encryption**: TLS in transit, AES-256 at rest
- **HTTPS Only**: all endpoints
- **API Rate Limiting**: 100 req/min per user, 10k req/min per IP
- **PII Compliance**: GDPR, CCPA ready (data export, deletion)

### Reliability
- **Uptime SLA**: 99.9% (Phase 2+), 99.5% (Phase 1)
- **Data Backup**: daily automated backups, RTO <1hr, RPO <1hr
- **Monitoring & Alerting**: real-time dashboard, PagerDuty integration
- **Disaster Recovery**: failover to standby region <5min

### Usability
- **Mobile Responsive**: works on mobile browsers (Phase 1), native app (Phase 4)
- **Accessibility**: WCAG 2.1 AA compliance (color contrast, keyboard nav, screen reader)
- **Localization**: support 5+ languages (Phase 3+)
- **Documentation**: in-app help, FAQ, video tutorials

### Compliance & Legal
- **Data Privacy**: SOC 2 Type II (Phase 2+), ISO 27001 (Phase 3+)
- **Financial Regulations**: Investment Advisers Act compliance (Phase 3+), suitability documentation
- **Tax Reporting**: support for multiple jurisdictions (US, EU initially)
- **Disclaimer**: clear disclosure that tool is informational, not investment advice

---

## Success Criteria (Acceptance Gates)

### Phase 1 Completion
- ✅ 100% of Phase 1 features coded, tested, deployed
- ✅ ≥500 active users (30-day)
- ✅ ≥70% feature adoption (rebalancing, benchmarking, export)
- ✅ NPS ≥40
- ✅ Zero critical production incidents

### Phase 2 Completion
- ✅ ≥5,000 active users
- ✅ Risk metrics dashboard <1s load time
- ✅ Optimization engine produces allocations with Sharpe >1.5
- ✅ Stress test feature used by >40% of users
- ✅ NPS ≥50

### Phase 3 Completion
- ✅ ≥100 advisor users, 1,000 client users
- ✅ Multi-client dashboard shows 100+ portfolios with <2s load time
- ✅ Compliance reports generation automated
- ✅ Client portal retention >85% (monthly)
- ✅ NPS ≥60

### Phase 4 Readiness
- ✅ White-label platform stable for ≥2 tenants
- ✅ ML models in production with >80% accuracy
- ✅ Custodian integrations tested end-to-end
- ✅ Ready for enterprise/institutional deployment
