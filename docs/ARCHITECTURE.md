# WinterBridge Architecture

```
Coordinator / Volunteer Browser          Cognito User Pool (WebClient + TestClient)
            |                                         | access token (JWT)
            +------- Amplify-hosted React UI ---------+
                             | HTTPS + Bearer token
                 API Gateway HTTP API (JWT authorizer, throttled)
                             |
                     API Lambda (Python 3.12)
                             | one TransactWriteItems per mutation
                             | (stock + request + delivery + event [+ idempotency])
              DynamoDB (single table, on-demand, Streams NEW_IMAGE)
                             | stream, filtered to INSERT of EVENT# items
              Planner Lambda (idempotent snapshot -> plan)
                             | conditional put
                       PLAN#CURRENT item        failure path: SQS queue
CloudWatch: logs (7-day retention), EMF metrics, dashboard, iterator-age alarm
```

## Why DynamoDB Streams + Lambda instead of EventBridge
Every mutation writes its state change and immutable `EVENT#<ULID>` item in a single `TransactWriteItems` call. DynamoDB Streams triggers the planner directly from that committed event with zero gap between state written and event published.
