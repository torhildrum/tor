# Portfolio Tracker - Development Roadmap

## Overview
This document outlines the sprint-based development plan for Phases 1-3 of the portfolio tracker. It includes task breakdown, dependencies, team structure, and delivery milestones.

---

## Development Phases & Timeline

### Phase 0 → Phase 1 Transition (July 2026)
**Duration**: 2 weeks (architecture & setup)
- Migrate from Streamlit-only to FastAPI + Streamlit frontend
- Set up PostgreSQL database
- Implement user authentication system
- Code review & testing framework setup

### Phase 1 (Aug - Oct 2026)
**Duration**: 12 weeks (4 sprints × 3 weeks)
- Sprint 1.1: Multi-portfolio support + DB schema
- Sprint 1.2: Multi-asset support + benchmarking
- Sprint 1.3: Cost basis & tax lot tracking
- Sprint 1.4: Cloud sync, polish, testing

### Phase 2 (Nov 2026 - Mar 2027)
**Duration**: 16 weeks (5 sprints)
- Risk metrics & volatility analysis
- Mean-variance optimization
- Stress testing framework
- ML-powered anomaly detection prep

### Phase 3 (Apr - Oct 2027)
**Duration**: 20 weeks (6 sprints)
- Multi-client advisor dashboard
- Client portal & reporting
- Compliance & audit trails
- Integration testing with custodians (prep)

---

## Technical Architecture

### Current Stack
- **Frontend**: Streamlit (Python)
- **Backend**: None (session state)
- **Database**: Local JSON + Streamlit session
- **Auth**: None

### New Stack (Phase 1+)
- **Frontend**: Streamlit (remains) + React dashboard (Phase 2+)
- **Backend**: FastAPI (Python) + async workers
- **Database**: PostgreSQL (12.x)
- **Auth**: JWT + OAuth2
- **Caching**: Redis (1hr TTL for prices, allocations)
- **Data Pipeline**: Celery (background jobs) or APScheduler
- **ML**: scikit-learn, pandas, numpy
- **Deployment**: Docker + Kubernetes (Phase 2+) or AWS ECS
- **Monitoring**: Prometheus + Grafana, ELK stack

### Database Schema (Phase 1)

```sql
-- Users
CREATE TABLE users (
  id UUID PRIMARY KEY,
  email VARCHAR(255) UNIQUE NOT NULL,
  password_hash VARCHAR(255),
  created_at TIMESTAMP DEFAULT NOW(),
  updated_at TIMESTAMP DEFAULT NOW()
);

-- Portfolios
CREATE TABLE portfolios (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES users(id),
  name VARCHAR(255),
  description TEXT,
  created_at TIMESTAMP,
  updated_at TIMESTAMP
);

-- Holdings
CREATE TABLE holdings (
  id UUID PRIMARY KEY,
  portfolio_id UUID NOT NULL REFERENCES portfolios(id),
  ticker VARCHAR(10),
  shares DECIMAL(18,4),
  asset_class VARCHAR(50),
  cost_basis_total DECIMAL(18,2),
  cost_basis_per_share DECIMAL(18,2),
  purchase_date DATE,
  created_at TIMESTAMP,
  updated_at TIMESTAMP
);

-- Tax Lots (for FIFO/LIFO tracking)
CREATE TABLE tax_lots (
  id UUID PRIMARY KEY,
  holding_id UUID NOT NULL REFERENCES holdings(id),
  shares DECIMAL(18,4),
  cost_per_share DECIMAL(18,2),
  purchase_date DATE,
  lot_sequence INT
);

-- Price Cache (for performance)
CREATE TABLE price_cache (
  id UUID PRIMARY KEY,
  ticker VARCHAR(10),
  price DECIMAL(18,4),
  timestamp TIMESTAMP,
  source VARCHAR(50)
);

-- Dividends
CREATE TABLE dividends (
  id UUID PRIMARY KEY,
  portfolio_id UUID,
  ticker VARCHAR(10),
  ex_date DATE,
  payment_date DATE,
  amount_per_share DECIMAL(18,4),
  total_amount DECIMAL(18,2),
  created_at TIMESTAMP
);

-- Audit Log
CREATE TABLE audit_log (
  id UUID PRIMARY KEY,
  user_id UUID,
  action VARCHAR(50),
  object_type VARCHAR(50),
  object_id UUID,
  timestamp TIMESTAMP,
  details JSONB
);

CREATE INDEX idx_portfolio_user ON portfolios(user_id);
CREATE INDEX idx_holding_portfolio ON holdings(portfolio_id);
CREATE INDEX idx_dividend_ticker ON dividends(ticker);
CREATE INDEX idx_audit_user ON audit_log(user_id);
CREATE INDEX idx_price_ticker_timestamp ON price_cache(ticker, timestamp DESC);
```

---

## Sprint Breakdown

### Pre-Phase 1: Architecture & Setup (2 weeks)

**Sprint 0 (Week 1-2): Backend Foundation**

**Tasks**
- [ ] `dev_0_01` | Set up FastAPI project structure, requirements, Docker, CI/CD (GitHub Actions)
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: None
- [ ] `dev_0_02` | PostgreSQL setup, schema migration (Alembic), seeds
  - **Owner**: Senior Dev | **Effort**: 2pt | **Deps**: `dev_0_01`
- [ ] `dev_0_03` | User authentication (JWT + bcrypt), endpoints: `/auth/signup`, `/auth/login`, `/auth/refresh`
  - **Owner**: Senior Dev | **Effort**: 4pt | **Deps**: `dev_0_02`
- [ ] `dev_0_04` | Test framework setup (pytest, fixtures), GitHub Actions CI
  - **Owner**: QA Contractor | **Effort**: 2pt | **Deps**: `dev_0_01`
- [ ] `dev_0_05` | API docs (Swagger/OpenAPI), postman collection
  - **Owner**: Product Manager | **Effort**: 1pt | **Deps**: `dev_0_01`

**Deliverables**
- FastAPI repo live with CI/CD pipeline
- PostgreSQL instance populated with schema
- Auth system tested end-to-end (signup → login → JWT token)
- API documentation published

---

### Phase 1: Core Portfolio Features (12 weeks)

#### Sprint 1.1: Multi-Portfolio Support & DB Foundation (Week 3-5)

**Tasks**
- [ ] `dev_1_1_01` | Portfolio CRUD endpoints: `POST /portfolios`, `GET /portfolios`, `PUT /portfolios/{id}`, `DELETE /portfolios/{id}`
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_0_03`
- [ ] `dev_1_1_02` | Migrate `portfolio_tracker.py` to use FastAPI backend instead of session state
  - **Owner**: Senior Dev | **Effort**: 5pt | **Deps**: `dev_1_1_01`
- [ ] `dev_1_1_03` | Holdings CRUD endpoints: `POST /portfolios/{id}/holdings`, `GET /portfolios/{id}/holdings`
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_1_01`
- [ ] `dev_1_1_04` | Price fetch service (Celery background job, cache to Redis)
  - **Owner**: Senior Dev | **Effort**: 4pt | **Deps**: `dev_0_02`
- [ ] `dev_1_1_05` | Unit tests for portfolio/holdings CRUD (>80% coverage)
  - **Owner**: QA Contractor | **Effort**: 3pt | **Deps**: `dev_1_1_03`
- [ ] `dev_1_1_06` | Integration tests: create portfolio → add holdings → fetch prices
  - **Owner**: QA Contractor | **Effort**: 2pt | **Deps**: `dev_1_1_04`

**Deliverables**
- Streamlit app connects to FastAPI backend
- Multi-portfolio UI working (create, switch, list portfolios)
- Prices cached, auto-refreshed hourly
- Test coverage >80%

---

#### Sprint 1.2: Asset Classes & Benchmarking (Week 6-8)

**Tasks**
- [ ] `dev_1_2_01` | Add `asset_class` field to holdings schema & API
  - **Owner**: Senior Dev | **Effort**: 2pt | **Deps**: `dev_1_1_03`
- [ ] `dev_1_2_02` | Asset class allocation calculation (`compute_asset_allocation()`)
  - **Owner**: Senior Dev | **Effort**: 2pt | **Deps**: `dev_1_2_01`
- [ ] `dev_1_2_03` | Benchmark support: add `benchmark_ticker` to portfolio, endpoint: `GET /portfolios/{id}/performance`
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_1_04`
- [ ] `dev_1_2_04` | Performance vs. benchmark calculation (Plotly chart in Streamlit)
  - **Owner**: Senior Dev | **Effort**: 2pt | **Deps**: `dev_1_2_03`
- [ ] `dev_1_2_05` | Attribution analysis: identify top contributors to outperformance
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_2_04`
- [ ] `dev_1_2_06` | Tests for asset allocation & benchmarking (>80% coverage)
  - **Owner**: QA Contractor | **Effort**: 2pt | **Deps**: `dev_1_2_05`

**Deliverables**
- Asset class tagging live in UI
- Benchmarking dashboard showing portfolio vs. index
- Attribution analysis per holding
- All tests passing

---

#### Sprint 1.3: Cost Basis & Tax Tracking (Week 9-11)

**Tasks**
- [ ] `dev_1_3_01` | Add tax lot schema, `POST /holdings/{id}/tax-lots` endpoint
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_1_03`
- [ ] `dev_1_3_02` | Implement FIFO, LIFO, average-cost methods in `portfolio_utils.py`
  - **Owner**: Senior Dev | **Effort**: 4pt | **Deps**: `dev_1_3_01`
- [ ] `dev_1_3_03` | Realized/unrealized gains calculation endpoint: `GET /portfolios/{id}/gains`
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_3_02`
- [ ] `dev_1_3_04` | Tax year view (filter by calendar year), unrealized gains per holding
  - **Owner**: Senior Dev | **Effort**: 2pt | **Deps**: `dev_1_3_03`
- [ ] `dev_1_3_05` | CSV import for tax lots (parser + validation)
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_3_01`
- [ ] `dev_1_3_06` | Comprehensive tests: FIFO/LIFO/avg-cost calculations (>90% coverage)
  - **Owner**: QA Contractor | **Effort**: 3pt | **Deps**: `dev_1_3_05`

**Deliverables**
- Tax lot tracking UI with FIFO/LIFO/avg-cost selection
- Realized/unrealized gains dashboard
- CSV import functional
- Tests covering all edge cases (partial sales, splits, etc.)

---

#### Sprint 1.4: Polish, Testing, Deployment (Week 12-14)

**Tasks**
- [ ] `dev_1_4_01` | UI Polish: responsive design, error handling, loading states
  - **Owner**: Senior Dev | **Effort**: 2pt | **Deps**: None
- [ ] `dev_1_4_02` | Documentation: dev setup guide, API docs, deployment runbook
  - **Owner**: Product Manager | **Effort**: 2pt | **Deps**: None
- [ ] `dev_1_4_03` | Performance optimization: query optimization, cache strategy review
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_1_04`
- [ ] `dev_1_4_04` | Security audit: dependency scan (Snyk), OWASP checks, auth testing
  - **Owner**: QA Contractor | **Effort**: 2pt | **Deps**: None
- [ ] `dev_1_4_05` | Staging deployment (AWS RDS + EC2 or Heroku)
  - **Owner**: Senior Dev | **Effort**: 2pt | **Deps**: `dev_1_1_02`
- [ ] `dev_1_4_06` | UAT & bug fixes (5-7 day buffer)
  - **Owner**: Senior Dev + QA | **Effort**: 3pt | **Deps**: `dev_1_4_05`

---

### Phase 2: Analytics, Optimization, and Risk (Nov 2026 - Mar 2027)

**Goals**
- Build advanced analytics for portfolio risk and optimization
- Add scenario analysis and stress testing
- Prepare the product for advisor-grade reporting

**Tasks**
- [ ] `dev_2_01` | Risk metrics endpoint: volatility, beta, drawdown
  - **Owner**: Senior Dev | **Effort**: 4pt | **Deps**: `dev_1_2_03`
- [ ] `dev_2_02` | Mean-variance optimization service and efficient frontier support
  - **Owner**: Senior Dev | **Effort**: 5pt | **Deps**: `dev_2_01`
- [ ] `dev_2_03` | Scenario/stress test engine for interest-rate and market-shock scenarios
  - **Owner**: Senior Dev | **Effort**: 4pt | **Deps**: `dev_2_01`
- [ ] `dev_2_04` | Historical correlation matrix and diversification heatmap
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_2_04`
- [ ] `dev_2_05` | Data pipeline for model-ready datasets (price history, holdings, cash flows)
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_1_1_04`
- [ ] `dev_2_06` | Analytics unit tests & validation scenarios
  - **Owner**: QA Contractor | **Effort**: 3pt | **Deps**: `dev_2_01`

**Deliverables**
- Risk dashboard with volatility and drawdown measures
- Portfolio optimization view
- Scenario analysis dashboard
- Analytics test coverage

---

### Phase 3: Advisor Platform & Client Portal (Apr 2027 - Oct 2027)

**Goals**
- Support multiple client portfolios and advisor workflows
- Add reporting, permissions, and audit trails
- Scale to production-grade deployment

**Tasks**
- [ ] `dev_3_01` | Multi-client support: separate advisor and client user roles
  - **Owner**: Senior Dev | **Effort**: 4pt | **Deps**: `dev_1_1_01`
- [ ] `dev_3_02` | Client portal views: portfolio summary, holdings, performance
  - **Owner**: Frontend Dev | **Effort**: 4pt | **Deps**: `dev_1_2_04`
- [ ] `dev_3_03` | Reporting engine: PDF/export and scheduled client reports
  - **Owner**: Senior Dev | **Effort**: 4pt | **Deps**: `dev_2_05`
- [ ] `dev_3_04` | Audit logging for compliance: actions, changes, and access records
  - **Owner**: Senior Dev | **Effort**: 3pt | **Deps**: `dev_0_02`
- [ ] `dev_3_05` | Production deployment architecture: Docker, Terraform, monitoring
  - **Owner**: DevOps | **Effort**: 4pt | **Deps**: `dev_1_4_05`
- [ ] `dev_3_06` | End-to-end acceptance tests for advisor/client workflows
  - **Owner**: QA Contractor | **Effort**: 3pt | **Deps**: `dev_3_01`

**Deliverables**
- Advisor/client role support
- Client-facing reporting suite
- Audit trail and compliance readiness
- Production-ready deployment plan

---

### Phase 2 Sprint Examples (16 weeks)

#### Sprint 2.1: Risk Metrics Foundation (Week 15-17)
- Risk metrics API: volatility, Sharpe, max drawdown
- Tests: edge cases (short data, no returns, etc.)

#### Sprint 2.2: Optimization Engine (Week 18-20)
- Mean-variance optimization endpoint
- Efficient frontier visualization
- Constraint handling (min/max allocations)

#### Sprint 2.3: Stress Testing (Week 21-23)
- Historical scenario replay
- Custom shock scenario input
- Monte Carlo simulation framework

#### Sprint 2.4: Automated Rebalancing (Week 24-26)
- Scheduler for rebalancing triggers
- Email/notification alerts
- One-click trade execution (mock)

#### Sprint 2.5: ML Prep & Testing (Week 27-29)
- Data pipeline for historical returns + macro indicators
- ML model training infrastructure
- Prediction API framework

---

## Team Structure

### Phase 1 Team
- **1x Senior Backend Dev** (2-3 yrs+ FastAPI/Python): lead architecture, API, optimization
- **1x Mid-level Dev** (1-2 yrs): front-end integration, features
- **1x QA Contractor** (0.5 FTE): tests, security, UAT
- **1x Product Manager** (0.5 FTE): docs, roadmap refinement, stakeholder management

### Phase 2 Team (add)
- **+1x Data Scientist** (ML models, risk metrics)
- **+1x QA Engineer** (full-time)

### Phase 3 Team (add)
- **+1x Frontend Dev** (React dashboard for advisors)
- **+1x Compliance Officer** (1 FTE)

---

## Dependency Graph

```
dev_0_01 (FastAPI setup)
  ├→ dev_0_02 (PostgreSQL)
  │   ├→ dev_0_03 (Auth) ✓
  │   │   └→ dev_1_1_01 (Portfolio CRUD) ✓
  │   │       ├→ dev_1_1_02 (Migrate Streamlit) ✓
  │   │       ├→ dev_1_1_03 (Holdings CRUD) ✓
  │   │       │   ├→ dev_1_2_01 (Asset class) ✓
  │   │       │   ├→ dev_1_3_01 (Tax lots) ✓
  │   │       │   └→ dev_1_1_05 (Tests)
  │   │       └→ dev_1_1_04 (Price fetch cache) ✓
  │   │           ├→ dev_1_2_03 (Benchmarking)
  │   │           └→ dev_1_4_03 (Performance opt)
  │   └→ dev_0_04 (Tests)
  └→ dev_0_05 (API docs)

(Green = completed in Phase 0 transition)
```

---

## Risk & Mitigation

| Risk | Impact | Probability | Mitigation |
|------|--------|-------------|-----------|
| yfinance API rate limits / outages | High | Medium | Implement fallback data providers (Polygon.io, IEX), cache aggressively |
| Database migration complexity | High | Low | Automated migration scripts, staging environment validation |
| Performance degradation at scale (1k+ portfolios) | Medium | Medium | Load testing every sprint, query optimization, Redis caching |
| Scope creep (features added mid-sprint) | Medium | High | Strict sprint planning, backlog discipline, weekly standup review |
| Key person dependency (senior dev) | High | Low | Code reviews, documentation, knowledge sharing sessions |

---

## Success Metrics (Delivery Gates)

### Phase 1 Completion Gate
- ✅ All sprints delivered on time
- ✅ Test coverage >80% for all new code
- ✅ Zero P0 bugs in production
- ✅ 500+ active users (30-day DAU)
- ✅ Feature adoption >70% (rebalancing, benchmarking, export)
- ✅ NPS ≥40
- ✅ Performance: dashboard <2s load, API p95 <500ms

### Release Criteria (Each Sprint)
- ✅ Code review approved by senior dev
- ✅ CI/CD pipeline passes (linting, tests, security)
- ✅ Manual QA sign-off
- ✅ Staging deployment successful
- ✅ Rollback plan documented

---

## Budget & Resource Allocation

### Phase 1 Cost Estimate
- **Personnel**: $45K (1 Sr. Dev × 3mo + 0.5 PM + 0.5 QA)
- **Infrastructure**: $2K (RDS, EC2/Heroku, Redis)
- **Tools**: $500 (GitHub Pro, Datadog, etc.)
- **Contingency (15%)**: $7K
- **Total**: ~$55K

### Phase 2 Cost Estimate
- **Personnel**: $65K (1 Sr. Dev + 1 Mid Dev + 1 Data Scientist + 1 QA)
- **Infrastructure**: $3K
- **Tools**: $1K
- **Total**: ~$70K

### Phase 3 Cost Estimate
- **Personnel**: $95K (team expands)
- **Infrastructure**: $5K
- **Compliance/Legal**: $10K
- **Total**: ~$110K

---

## Deployment Strategy

### Phase 1: Simple Stack
```
GitHub → GitHub Actions CI/CD → AWS RDS (PostgreSQL) + AWS EC2 (FastAPI) + Streamlit Cloud
```

### Phase 2: Scalable Stack
```
Docker containers → Kubernetes (EKS) or AWS ECS
Load balancer → multiple API instances
RDS Multi-AZ → automated backups
ElastiCache (Redis) → distributed caching
Lambda → background jobs (price fetches, rebalance checks)
```

### Phase 3: Enterprise Stack
```
Multi-region deployment
Separate API, frontend, background job tiers
Rate limiting, DDoS protection (CloudFlare)
CDN for static assets (CloudFront)
WAF (Web Application Firewall)
```

---

## Communication & Cadence

- **Daily Standup**: 15 min (async Slack or 9am sync for blockers)
- **Sprint Planning**: Monday 10am, 1 hour (every 3 weeks)
- **Sprint Review/Demo**: Friday 3pm, 1 hour
- **Retro**: Friday 4pm, 30 min
- **Weekly Stakeholder Update**: Thursday EOD (email + slides)

---

## Definition of Done (Per Task)

- ✅ Code written and committed
- ✅ Unit tests written (>80% coverage for new code)
- ✅ Integration tests passing
- ✅ Code review approved (2 reviewers for Phase 1 backend)
- ✅ Documentation updated (README, API docs, inline comments)
- ✅ Deployed to staging, QA sign-off
- ✅ Zero known bugs (P0-P1)
- ✅ Performance benchmarks met (if applicable)

---

## Next Steps

1. **Week 1 (July 7-13)**: Kickoff, team onboarding, repo setup
2. **Week 2 (July 14-20)**: Dev environment ready, first PR submitted
3. **Week 3-5 (July 21 - Aug 10)**: Sprint 1.1 execution
4. **Weekly**: Standup + progress tracking in GitHub Projects

---

## Links & References
- GitHub Repo: TBD
- Architecture Docs: `DEVELOPMENT.md`
- Feature Specs: `product_features.md`
- Product Requirements: `product_requirements.md`
- Roadmap: `product_roadmap.md`
