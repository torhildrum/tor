# Portfolio Tracker TODO

## Completed Tasks

- [x] Create development roadmap
- [x] Create `DEVELOPMENT.md` setup guide
- [x] Create FastAPI backend foundation (Phase 0)
- [x] Create SQLAlchemy models (User, Portfolio, Holding, TaxLot, Dividend)
- [x] Create auth system (JWT + bcrypt)
- [x] Create CRUD routers (auth, portfolios, holdings)
- [x] Set up PostgreSQL & run migrations (Alembic)
- [x] Test backend endpoints locally
- [x] Integrate FastAPI backend with Streamlit frontend
- [x] Add backend analytics endpoints for allocation and performance
- [x] Add Streamlit backend sync and analytics display
- [x] Validate code syntax for updated backend and frontend modules

## Next Task List

### Phase 1: Finish product foundation

- [ ] Deploy backend and frontend to a staging environment
- [x] Add multi-portfolio support in the frontend sidebar
- [x] Add frontend CRUD for holdings (create, update, delete)
- [x] Persist portfolio/holdings state in the backend database
- [x] Add portfolio naming, descriptions, and benchmark selection UI

### Phase 2: Improve analytics and data management

- [ ] Add performance benchmark chart and attribution analysis
- [ ] Add dividend history import and actual vs projected income view
- [ ] Add tax lot support (FIFO/LIFO/Avg cost) for cost basis tracking
- [ ] Add export/import JSON backup and full portfolio restore
- [ ] Add user settings and profile management

### Phase 3: Production readiness

- [ ] Add automated tests for backend routers and frontend sync workflows
- [ ] Add CI/CD pipeline for staging and production deployments
- [ ] Harden auth and API security (rate limiting, token expiry handling)
- [ ] Add deployment documentation and `.env` examples for staging
- [ ] Add real-time sync or periodic refresh to support multi-device updates
