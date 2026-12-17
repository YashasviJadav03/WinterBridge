# WinterBridge Design Notes & Known Limitations

## Concurrency & Contention
- **Idempotency**: Only `POST /deliveries/claim` uses a persistent `IDEMP#<sub>#<key>` item written inside the same `TransactWriteItems` call. Pickup, complete, and cancel are naturally idempotent via status conditions.
- **Cancellation Classification**: `TransactionCanceledException` is inspected by `CancellationReasons` index: `IDEMP` (`ConditionalCheckFailed`) replays, `DELIVERY` returns `409 ALREADY_CLAIMED`, `STOCK` returns `409 STOCK_CONFLICT`, `REQ` returns `409 DEMAND_CONFLICT`, and `TransactionConflict` / throttling retries up to 4 times with full-jitter backoff (25 ms base, 400 ms cap) before `503 RETRY_LATER`.
- **Shared-centre contention**: Concurrent claims on distinct rows from the same centre still contend on the shared `STOCK#` item in DynamoDB, which is why bounded retry exists.

## Known Limitations
1. **Single workspace & bounded dataset**: All items live under `PK = WS#demo` (capped at 20 centres, 20 shelters, 2 item types, 100 active proposals). Multi-tenant scaling would shard by workspace.
2. **Event count by Query**: `Select=COUNT` paginated Query is accurate at demo scale; production would maintain a per-partition sequence or counter.
3. **Straight-line distances**: Haversine distance (6371 km radius) is a straight-line proxy, not road routing or fleet optimization.
4. **Heuristic planner**: Greedy urgency-first nearest-centre heuristic (`O(R x C log C)`), not a global optimum.
5. **Advisory weather**: Open-Meteo forecast lows suggest an urgency level; priority is always set manually by the coordinator.
6. **Synthetic data**: All names, coordinates, and quantities are fictional.
