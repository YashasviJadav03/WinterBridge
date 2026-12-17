# WinterBridge Test Results

> **Honesty notice**: Only locally executed automated tests are recorded below. Live AWS deployment, `scripts/race.py`, `scripts/chaos.sh`, and `scripts/metrics.py` benchmarks are **pending AWS account activation** and will be recorded once deployed.

## Measured Local Automated Tests (2026-12-17 IST)

- **Backend unit tests** (`pytest backend/tests/unit -v`): **26 passed, 0 failed**
  - Phase 1 (`test_phase1_auth_and_routes.py`): 6 passed (public `/health`, JWT claims/groups extraction, 401/403/404, stream skeleton)
  - Phase 2 (`test_phase2_planner_and_domain.py`): 6 passed (planner no-supply/no-demand, seed scenario 80/20/25 + 30 unmet, determinism, FCFS baseline, multi-centre split + item segregation, validation/role guards, `add_stock` `TransactWriteItems` Stubber)
  - Phase 3 (`test_phase3_recovery.py`): 4 passed (stream filtering, bracketed event counts, conditional `PLAN#CURRENT` put, partial batch failure on count drift, `GET /plan` freshness & `POST /plan/refresh`)
  - Phase 4 (`test_phase4_concurrency.py`): 5 passed (cancellation-reason classification & precedence, `TransactionConflict` bounded retry, business conflict no-retry 409, idempotent replay & mismatch, pickup/complete/cancel lifecycle & ownership)
  - Phase 5 (`test_phase5_demand_and_redirect.py`): 3 passed (demand cut release with per-item stock aggregation, `BELOW_DELIVERED` & `NEEDS_REDIRECT`, `PICKED_UP` redirect)
  - Phase 6 (`test_phase6_ops_and_weather.py`): 2 passed (CloudWatch EMF stdout format, Open-Meteo weather advisory caching)
- **Frontend unit tests** (`npm --prefix frontend test`): **2 passed, 0 failed** (`src/api/client.test.ts`: error message mapping, Cognito role extraction)
- **Frontend production build** (`npm --prefix frontend run build`): `tsc -b && vite build` succeeded (`dist/assets/index-Khtqdefa.js`, `dist/assets/index-Bncdvwt7.css`, `dist/index.html`)

## Pending Live AWS Measurements
- Live 2-way and 20-way `scripts/race.py` results (region, trials, conflicts, retries, oversell count, p50/p95 latency)
- Stream recovery latency and `scripts/chaos.sh` catch-up time
- Live `scripts/metrics.py` planner vs FCFS snapshot comparison
- `sam validate --lint` and `sam deploy` output
