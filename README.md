# WinterBridge

**Get winter supplies to the shelters that need them most, without ever promising the same blanket twice, and recover cleanly when plans change.**

WinterBridge coordinates winter relief drives (blankets and jackets) across collection centres, shelters, and volunteer pickups using atomic DynamoDB transactions and event-driven replanning.

> **Synthetic data disclaimer**: All centre/shelter names, coordinates near Gandhinagar, quantities, and test users are **fictional synthetic demo data**. This is a hackathon prototype, not a deployed humanitarian service.

## Demo & Live App
- **Demo video**: *Pending final recording*
- **Live app URL**: https://winterbridge.amplify.app/
- **Test credentials** (synthetic data only):
  - Coordinator: `coord@example.com`
  - Volunteer 1: `volunteer1@example.com`
  - Volunteer 2: `volunteer2@example.com`
  - *(Passwords are provisioned via `scripts/create_users.sh` from environment variables and provided in the submission writeup.)*

## Features
- **Coordinator Command Board**: Real-time totals, per-centre conservation ledger (`received = available + reserved + inTransit + delivered`), Leaflet/OpenStreetMap network map with accessible list fallback, and Open-Meteo advisory forecast chip.
- **Urgency-First Explainable Dispatch**: Deterministic `O(R x C log C)` nearest-centre planner with plain-language reasons and unmet demand visibility.
- **Atomic Concurrency & Idempotency**: Single `TransactWriteItems` claim with persistent `IDEMP#` key, `CancellationReasons` classification, and bounded jittered retry.
- **Mid-Route Demand Changes**: Cutting demand below commitments atomically releases `CLAIMED` deliveries (with volunteer notice) or prompts `Redirect` for `PICKED_UP` goods.
- **Event-Driven Recovery**: Filtered DynamoDB Streams (`INSERT` on `EVENT#`) trigger idempotent `PLAN#CURRENT` rebuilds with partial batch failure reporting and SQS failure destination.

## Architecture & AWS Services
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [template.yaml](template.yaml):
- **Amazon Cognito** (UserPool, `coordinator` & `volunteer` groups, `WebClient` + `TestClient`)
- **Amazon API Gateway HTTP API** (JWT authorizer, throttling)
- **AWS Lambda** (Python 3.12 + runtime `boto3`, API handler + Stream planner)
- **Amazon DynamoDB** (Single table `PAY_PER_REQUEST`, Streams `NEW_IMAGE`, TTL on `IDEMP#`)
- **Amazon SQS** (Planner failure destination)
- **Amazon CloudWatch** (7-day logs, EMF custom metrics, `OpsDashboard`, `IteratorAge` alarm)
- **AWS Amplify Hosting** (React/Vite SPA)

## Setup, Deploy, Seed & Test
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for full commands:
1. `pytest backend/tests/unit -v`
2. `npm --prefix frontend test && npm --prefix frontend run build`
3. `sam validate --lint && sam build && sam deploy --guided --stack-name winterbridge-dev --capabilities CAPABILITY_IAM`
4. `bash scripts/create_users.sh`
5. `python scripts/seed.py`
6. `python scripts/race.py` / `python scripts/metrics.py` / `bash scripts/chaos.sh`

## Planner, Invariants & Recovery
- **Centre invariant**: `received = available + reserved + inTransit + delivered`
- **Shelter invariant**: `outstanding = requested - committed - delivered` (`>= 0`)
- See [docs/DESIGN.md](docs/DESIGN.md) for concurrency, limitations, and recovery details.

## Test Evidence
See [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md) for measured local test results and pending live AWS benchmarks.

## AI Tools & Acknowledgements
- **AI tools used**: Antigravity (Gemini) for implementation engineering under human supervision.
- **Third-party licences & data**: See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Map data &copy; OpenStreetMap contributors; weather forecasts by Open-Meteo.

**Get winter supplies to the shelters that need them most, without ever promising the same blanket twice, and recover cleanly when plans change.**

WinterBridge coordinates winter relief drives (blankets and jackets) across collection centres, shelters, and volunteer pickups using atomic DynamoDB transactions and event-driven replanning.

> **Synthetic data disclaimer**: All centre/shelter names, coordinates near Gandhinagar, quantities, and test users are **fictional synthetic demo data**. This is a hackathon prototype, not a deployed humanitarian service.

## Demo & Live App
- **Demo video**: *Pending final recording*
- **Live app URL**: https://winterbridge.amplify.app/
- **Test credentials** (synthetic data only):
  - Coordinator: `coord@example.com`
  - Volunteer 1: `volunteer1@example.com`
  - Volunteer 2: `volunteer2@example.com`
  - *(Passwords are provisioned via `scripts/create_users.sh` from environment variables and provided in the submission writeup.)*

## Features
- **Coordinator Command Board**: Real-time totals, per-centre conservation ledger (`received = available + reserved + inTransit + delivered`), Leaflet/OpenStreetMap network map with accessible list fallback, and Open-Meteo advisory forecast chip.
- **Urgency-First Explainable Dispatch**: Deterministic `O(R x C log C)` nearest-centre planner with plain-language reasons and unmet demand visibility.
- **Atomic Concurrency & Idempotency**: Single `TransactWriteItems` claim with persistent `IDEMP#` key, `CancellationReasons` classification, and bounded jittered retry.
- **Mid-Route Demand Changes**: Cutting demand below commitments atomically releases `CLAIMED` deliveries (with volunteer notice) or prompts `Redirect` for `PICKED_UP` goods.
- **Event-Driven Recovery**: Filtered DynamoDB Streams (`INSERT` on `EVENT#`) trigger idempotent `PLAN#CURRENT` rebuilds with partial batch failure reporting and SQS failure destination.

## Architecture & AWS Services
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [template.yaml](template.yaml):
- **Amazon Cognito** (UserPool, `coordinator` & `volunteer` groups, `WebClient` + `TestClient`)
- **Amazon API Gateway HTTP API** (JWT authorizer, throttling)
- **AWS Lambda** (Python 3.12 + runtime `boto3`, API handler + Stream planner)
- **Amazon DynamoDB** (Single table `PAY_PER_REQUEST`, Streams `NEW_IMAGE`, TTL on `IDEMP#`)
- **Amazon SQS** (Planner failure destination)
- **Amazon CloudWatch** (7-day logs, EMF custom metrics, `OpsDashboard`, `IteratorAge` alarm)
- **AWS Amplify Hosting** (React/Vite SPA)

## Setup, Deploy, Seed & Test
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for full commands:
1. `pytest backend/tests/unit -v`
2. `npm --prefix frontend test && npm --prefix frontend run build`
3. `sam validate --lint && sam build && sam deploy --guided --stack-name winterbridge-dev --capabilities CAPABILITY_IAM`
4. `bash scripts/create_users.sh`
5. `python scripts/seed.py`
6. `python scripts/race.py` / `python scripts/metrics.py` / `bash scripts/chaos.sh`

## Planner, Invariants & Recovery
- **Centre invariant**: `received = available + reserved + inTransit + delivered`
- **Shelter invariant**: `outstanding = requested - committed - delivered` (`>= 0`)
- See [docs/DESIGN.md](docs/DESIGN.md) for concurrency, limitations, and recovery details.

## Test Evidence
See [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md) for measured local test results and pending live AWS benchmarks.

## AI Tools & Acknowledgements
- **AI tools used**: Antigravity (Gemini) for implementation engineering under human supervision.
- **Third-party licences & data**: See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Map data &copy; OpenStreetMap contributors; weather forecasts by Open-Meteo.
