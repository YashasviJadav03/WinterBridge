# WinterBridge Demo Runbook

1. Warm up `/health` and `/overview` 1 minute before recording.
2. Ensure the stack is freshly seeded via `python scripts/seed.py` (never reset during judging).
3. Follow the 2:50 storyboard:
   - **0:00–0:15**: Problem & app overview.
   - **0:15–0:35**: Command board (map, conservation ledger, synthetic data banner).
   - **0:35–1:00**: Dispatch (urgent 80, standard 20, 30 unmet, plain-language reasons).
   - **1:00–1:35**: Split screen: two volunteers + `python scripts/race.py` showing 1 winner, 409 conflict, balanced ledger.
   - **1:35–2:00**: Cancel returns stock & replans; shelter cuts demand releasing claimed delivery or redirecting in-transit goods.
   - **2:00–2:15**: Chaos drill (`bash scripts/chaos.sh`): pause planner, out-of-date notice, balances correct, restore & catch-up.
   - **2:15–2:35**: AWS Console evidence (Lambda, DynamoDB item, stream trigger, CloudWatch dashboard; hide account IDs/tokens).
   - **2:35–2:50**: Measured results from `docs/TEST_RESULTS.md`.
