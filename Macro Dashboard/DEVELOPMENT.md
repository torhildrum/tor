# Portfolio Tracker - Development Guide

## Quick Start (Local Development)

### Prerequisites
- Python 3.10+
- PostgreSQL 12+
- Redis 6.0+ (optional for Phase 1, required Phase 2+)
- Git, Docker (optional)

### Clone & Setup

```bash
git clone <repo>
cd portfolio_tracker

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
pip install -r requirements-dev.txt  # dev: pytest, black, flake8, etc.
```

### Database Setup

```bash
# Create PostgreSQL database
createdb portfolio_tracker

# Run migrations (using Alembic)
alembic upgrade head

# Load seed data (optional)
python scripts/seed_db.py
```

### Environment Configuration

Create `.env` file:
```
DATABASE_URL=postgresql://user:password@localhost/portfolio_tracker
JWT_SECRET=your-secret-key-change-in-production
REDIS_URL=redis://localhost:6379/0
ENVIRONMENT=development
LOG_LEVEL=DEBUG
YFINANCE_TIMEOUT=10
```

### Run Locally

**Terminal 1: FastAPI Backend**
```bash
cd backend/
uvicorn app.main:app --reload --port 8000
```

**Terminal 2: Streamlit Frontend**
```bash
streamlit run frontend/app.py --server.port 8501
```

**Terminal 3: Background Jobs (optional)**
```bash
celery -A backend.tasks worker --loglevel=info
```

Navigate to:
- Frontend: `http://localhost:8501`
- API Docs: `http://localhost:8000/docs`

---

## Project Structure

```
portfolio_tracker/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app
│   │   ├── models.py             # Pydantic schemas
│   │   ├── database.py           # SQLAlchemy setup
│   │   ├── auth.py               # JWT + bcrypt
│   │   ├── routers/
│   │   │   ├── auth.py           # /auth endpoints
│   │   │   ├── portfolios.py     # /portfolios endpoints
│   │   │   ├── holdings.py       # /holdings endpoints
│   │   │   ├── prices.py         # /prices endpoints
│   │   │   └── performance.py    # /performance endpoints
│   │   ├── crud/
│   │   │   ├── portfolio.py      # DB queries
│   │   │   ├── holding.py
│   │   │   └── dividend.py
│   │   ├── schemas/
│   │   │   ├── portfolio.py      # Pydantic models
│   │   │   ├── holding.py
│   │   │   └── user.py
│   │   └── services/
│   │       ├── portfolio_service.py
│   │       ├── price_service.py
│   │       └── allocation_service.py
│   ├── tests/
│   │   ├── test_auth.py
│   │   ├── test_portfolios.py
│   │   ├── test_holdings.py
│   │   └── conftest.py           # pytest fixtures
│   ├── alembic/
│   │   ├── versions/             # migration files
│   │   └── env.py
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── pyproject.toml
├── frontend/
│   ├── app.py                    # Streamlit main
│   ├── pages/
│   │   ├── portfolio.py
│   │   ├── performance.py
│   │   ├── rebalancing.py
│   │   └── settings.py
│   ├── components/
│   │   ├── portfolio_table.py
│   │   ├── charts.py
│   │   └── forms.py
│   ├── api_client.py             # FastAPI client
│   ├── config.py
│   └── requirements.txt
├── portfolio_utils.py            # Shared math functions
├── portfolio_roadmap.md          # Product roadmap
├── product_features.md           # Feature list
├── product_requirements.md       # Feature specs
├── development_roadmap.md        # Dev roadmap (this)
├── DEVELOPMENT.md                # Dev guide (this)
├── README.md
├── docker-compose.yml            # Local dev environment
├── Dockerfile
└── .github/
    └── workflows/
        └── ci.yml                # GitHub Actions CI/CD
```

---

## Architecture Decisions

### Backend: FastAPI + SQLAlchemy

**Why FastAPI?**
- Fast, async by default, great for real-time data
- Automatic OpenAPI docs (Swagger)
- Built-in dependency injection
- Strong typing with Pydantic

**Why SQLAlchemy?**
- ORM abstracts DB, makes migrations easier
- Works with Alembic for version control
- Relationship management (portfolios → holdings → tax_lots)

### Frontend: Streamlit (Phase 1), React Dashboard (Phase 2+)

**Phase 1**: Streamlit remains frontend (rapid iteration, Python-only)
**Phase 2**: Add React dashboard for advisor multi-client views (separate tier)

### Database: PostgreSQL

**Why PostgreSQL?**
- JSONB for flexible audit logs
- Array types for price history
- Full-text search (future)
- Transactions, foreign keys (data integrity)

### Async & Background Jobs

**Phase 1**: APScheduler for price fetches (simple, built-in)
**Phase 2+**: Celery + RabbitMQ for complex workflows (tax-loss harvesting, rebalancing, ML training)

### Caching Strategy

**Redis (Phase 1):**
- Ticker prices (1hr TTL)
- User portfolio summary (5min TTL)
- Benchmark data (1day TTL)

**Database (Phase 1):**
- Holdings (user edits)
- Cost basis, tax lots (persistent)
- Dividends, transactions (immutable)

---

## API Design Principles

### RESTful Endpoints

```
# Portfolios
GET    /api/v1/portfolios                 # List user's portfolios
POST   /api/v1/portfolios                 # Create portfolio
GET    /api/v1/portfolios/{id}            # Get portfolio details
PUT    /api/v1/portfolios/{id}            # Update portfolio
DELETE /api/v1/portfolios/{id}            # Delete portfolio

# Holdings
GET    /api/v1/portfolios/{pid}/holdings                # List holdings
POST   /api/v1/portfolios/{pid}/holdings                # Add holding
PUT    /api/v1/portfolios/{pid}/holdings/{hid}          # Update holding
DELETE /api/v1/portfolios/{pid}/holdings/{hid}          # Remove holding

# Performance & Analytics
GET    /api/v1/portfolios/{id}/performance              # Portfolio returns vs. benchmark
GET    /api/v1/portfolios/{id}/allocation               # Current allocation %
GET    /api/v1/portfolios/{id}/dividends                # Dividend history & estimates
GET    /api/v1/portfolios/{id}/gains                    # Realized/unrealized gains

# Prices & Market Data
GET    /api/v1/prices?tickers=VGIT,SHY,TLT             # Fetch latest prices
GET    /api/v1/prices/{ticker}/history?period=6mo      # Historical prices
```

### Request/Response Format

```json
{
  "status": "success",
  "data": {
    "id": "uuid",
    "name": "My Portfolio",
    ...
  },
  "metadata": {
    "timestamp": "2026-07-03T12:00:00Z",
    "version": "1.0"
  }
}
```

### Error Handling

```json
{
  "status": "error",
  "error": {
    "code": "PORTFOLIO_NOT_FOUND",
    "message": "Portfolio with ID 'xyz' not found",
    "details": {"portfolio_id": "xyz"},
    "timestamp": "2026-07-03T12:00:00Z"
  }
}
```

---

## Testing Strategy

### Unit Tests (Backend)

```python
# tests/test_auth.py
def test_signup_creates_user(client):
    response = client.post("/api/v1/auth/signup", json={
        "email": "test@example.com",
        "password": "securepass123"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "test@example.com"

def test_login_returns_token(client, user):
    response = client.post("/api/v1/auth/login", json={
        "email": user.email,
        "password": "securepass123"
    })
    assert response.status_code == 200
    assert "access_token" in response.json()
```

### Integration Tests

```python
# tests/test_portfolios_integration.py
def test_create_portfolio_and_add_holding(client, auth_headers):
    # Create portfolio
    portfolio_resp = client.post(
        "/api/v1/portfolios",
        json={"name": "My Portfolio"},
        headers=auth_headers
    )
    pid = portfolio_resp.json()["id"]
    
    # Add holding
    holding_resp = client.post(
        f"/api/v1/portfolios/{pid}/holdings",
        json={"ticker": "VGIT", "shares": 100, "asset_class": "Fixed Income"},
        headers=auth_headers
    )
    assert holding_resp.status_code == 201
```

### Test Coverage Goals

- **Unit Tests**: >85% coverage for services, schemas, CRUD
- **Integration Tests**: Happy path for all major workflows
- **E2E Tests** (Streamlit): Future (Phase 2+)

### Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app --cov-report=html

# Run specific test
pytest tests/test_auth.py::test_signup_creates_user

# Run with markers
pytest -m "not slow"
```

---

## Code Quality

### Linting & Formatting

```bash
# Black (code formatting)
black backend/ frontend/

# Flake8 (style)
flake8 backend/ --max-line-length=100

# MyPy (type checking)
mypy backend/ --strict

# Bandit (security)
bandit -r backend/
```

### Pre-commit Hook

```bash
# Install
pre-commit install

# Manual run
pre-commit run --all-files
```

### Code Review Checklist

- [ ] Follows PEP 8 (Black formatted)
- [ ] Type hints on all functions/methods
- [ ] Docstrings (Google style) for public APIs
- [ ] Tests written (>80% coverage)
- [ ] No hardcoded secrets
- [ ] No SQL injection vulnerabilities
- [ ] Error handling (try/except with logging)
- [ ] Performance benchmarks (if applicable)

---

## Database Migrations

### Creating a Migration

```bash
# Generate migration
alembic revision --autogenerate -m "Add asset_class to holdings"

# Review alembic/versions/*.py, then apply
alembic upgrade head

# Rollback (if needed)
alembic downgrade -1
```

### Migration Best Practices

- Always test migrations on staging before production
- Keep migrations small & focused
- Include rollback plan (downgrade revision)
- Document any manual steps in commit message
- Never modify production data directly; use migrations

---

## Deployment

### Local Docker Compose

```bash
docker-compose up
# Starts: PostgreSQL, Redis, FastAPI, Streamlit
```

### Staging Deployment (AWS)

```bash
# Build Docker image
docker build -t portfolio-tracker:latest .

# Push to ECR
aws ecr get-login-password | docker login --username AWS --password-stdin <ecr-url>
docker tag portfolio-tracker:latest <ecr-url>/portfolio-tracker:latest
docker push <ecr-url>/portfolio-tracker:latest

# Deploy to ECS
# (see GitHub Actions workflow for automated CI/CD)
```

### Production Deployment

```
GitHub main branch → GitHub Actions CI/CD → Run tests/security checks → Build Docker → Push to ECR → Deploy to ECS + RDS
```

---

## Monitoring & Logging

### Application Logging

```python
# Use structured logging
import logging

logger = logging.getLogger(__name__)

logger.info("portfolio_created", extra={
    "user_id": user_id,
    "portfolio_name": portfolio_name
})

logger.error("price_fetch_failed", extra={
    "ticker": ticker,
    "error": str(e)
}, exc_info=True)
```

### Metrics & Alerts

- **Datadog** (Phase 2+): APM, infrastructure, custom dashboards
- **New Relic**: Alternative option
- **Alert on**: High error rate (>5%), slow API (p95 >2s), DB connection issues

### Log Aggregation

- **ELK Stack** (Phase 2+): Elasticsearch, Logstash, Kibana
- **CloudWatch**: AWS native option (Phase 1 OK)

---

## Security Checklist

- [ ] All passwords hashed (bcrypt, not MD5)
- [ ] JWT tokens signed with strong secret (>32 chars)
- [ ] HTTPS enforced in production
- [ ] CORS configured (whitelist allowed origins)
- [ ] Rate limiting on auth endpoints (prevent brute force)
- [ ] SQL injection prevention (use ORM, parameterized queries)
- [ ] XSS prevention (sanitize user input, CSP headers)
- [ ] CSRF protection (SameSite cookies)
- [ ] Dependency scan (Snyk, GitHub Dependabot)
- [ ] Secrets NOT in code (use .env, environment variables)
- [ ] Data encryption at rest (RDS encryption, Redis TLS)

---

## Troubleshooting

### Database Connection Issues

```bash
# Check PostgreSQL running
psql -U postgres -c "SELECT 1"

# Reset migrations
alembic downgrade base
alembic upgrade head

# Seed fresh data
python scripts/seed_db.py
```

### API Port Conflicts

```bash
# Find process using port 8000
lsof -i :8000
kill -9 <PID>

# Or use different port
uvicorn app.main:app --port 8001
```

### Streamlit Session Issues

```bash
# Clear Streamlit cache
rm -rf ~/.streamlit/

# Restart Streamlit with cache disabled
streamlit run frontend/app.py --logger.level=debug --client.showErrorDetails=true
```

---

## Contributing Guidelines

1. Fork repo, create feature branch: `git checkout -b feat/new-feature`
2. Commit: `git commit -m "feat: add new feature"`
3. Push: `git push origin feat/new-feature`
4. Open PR with description
5. CI checks pass, code review approved
6. Merge to main (auto-deploy to staging)

### Commit Message Format

```
<type>(<scope>): <subject>

<body>

<footer>
```

Examples:
```
feat(auth): add JWT refresh token endpoint
fix(holdings): correct asset class calculation bug
refactor(schema): simplify portfolio model
test(portfolios): add integration test for multi-portfolio support
docs: update API docs for Phase 1 release
```

---

## Performance Optimization Tips

### Backend

- Use `SELECT *` only for debugging; specify columns
- Add database indexes on frequently-queried fields
- Cache expensive calculations (prices, allocations)
- Use async/await for I/O operations
- Batch operations (bulk insert, bulk update)

### Frontend

- Minimize Streamlit reruns (use `@st.cache_data`, `@st.cache_resource`)
- Lazy-load charts (render only when visible)
- Reduce DataFrame size (select relevant columns only)
- Use `st.session_state` for form data persistence

### Example: Optimized Query

```python
# ❌ Slow: SELECT *, N+1 queries
portfolios = db.query(Portfolio).filter(Portfolio.user_id == user_id).all()
for p in portfolios:
    holdings = db.query(Holding).filter(Holding.portfolio_id == p.id).all()  # N+1!

# ✅ Fast: Join, single query
portfolios = db.query(Portfolio).options(
    joinedload(Portfolio.holdings)
).filter(Portfolio.user_id == user_id).all()
```

---

## Links & Resources

- [FastAPI Docs](https://fastapi.tiangolo.com/)
- [SQLAlchemy Docs](https://docs.sqlalchemy.org/)
- [Streamlit Docs](https://docs.streamlit.io/)
- [PostgreSQL Docs](https://www.postgresql.org/docs/)
- [Alembic Docs](https://alembic.sqlalchemy.org/)
- [Pytest Docs](https://docs.pytest.org/)

---

## Support & Questions

- Slack: #portfolio-tracker-dev
- Weekly Standup: Thursday 10am PT
- Issues: GitHub Issues (with `help wanted` label)
