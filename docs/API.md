# WinterBridge REST API Contract

All data routes require a valid Cognito access token (`Authorization: Bearer <token>`).
Success envelope: `{"data": ...}`
Error envelope: `{"error": {"code": "...", "message": "...", "requestId": "..."}}`

| Method & Path | Role | Behavior |
|---|---|---|
| `GET /health` | public | Service status |
| `GET /overview` | C, V | Totals, per-centre ledger, plan status, urgent requests |
| `GET /centers` | C, V | Centres with stock |
| `POST /centers` | C | Create centre (`name`, `lat`, `lon`) |
| `POST /centers/{id}/stock` | C | Increment stock (`item`, `quantity`) |
| `GET /shelters` | C, V | Shelters with requests and cached weather |
| `POST /shelters` | C | Create shelter (`name`, `lat`, `lon`) |
| `PUT /shelters/{id}/requests/{item}` | C | Create/edit request (`requested`, `priority`, `expectedVersion`); releases `CLAIMED` or returns `NEEDS_REDIRECT` / `BELOW_DELIVERED` |
| `GET /plan` | C, V | Current plan with `READY` / `UPDATING` / `EMPTY` status |
| `POST /plan/refresh` | C | Synchronous plan recompute |
| `POST /deliveries/claim` | V | Atomic claim (`rowId`, `qty`, `Idempotency-Key` header) |
| `GET /deliveries` | C, V | Coordinator sees all; volunteer sees own |
| `POST /deliveries/{id}/pickup` | owner V | `CLAIMED -> PICKED_UP` |
| `POST /deliveries/{id}/complete` | owner V | `PICKED_UP -> DELIVERED` |
| `POST /deliveries/{id}/cancel` | owner V | `CLAIMED -> CANCELLED` |
| `POST /deliveries/{id}/redirect` | C | Redirect `PICKED_UP` delivery (`toShelterId`) |
| `POST /weather/refresh` | C | Fetch Open-Meteo forecast lows per shelter |
| `GET /events` | C | Descending audit events (`limit`, `cursor`, `type`) |
