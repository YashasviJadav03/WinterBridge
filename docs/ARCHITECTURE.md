# WinterBridge Architecture

## System Architecture

```mermaid
flowchart TB
    Browser["Coordinator / Volunteer / Viewer Browser"] -->|SRP JWT| Cognito["Amazon Cognito User Pool\n(WebClient + TestClient\ncoordinator / volunteer / viewer)"]
    Browser -->|HTTPS| Amplify["AWS Amplify Hosting\n(React + Vite SPA)"]
    Browser -->|HTTPS + Bearer JWT| APIGW["Amazon API Gateway HTTP API\n(CognitoJwt Authorizer, 100 burst / 50 rps)"]
    APIGW --> ApiFn["API Lambda (Python 3.13)\napp.handler.handler"]
    ApiFn -->|TransactWriteItems\n(state + EVENT# + IDEMP#)| DDB[("Amazon DynamoDB\nReliefTable (PAY_PER_REQUEST)\nStreams NEW_IMAGE + PITR + TTL")]
    DDB -->|DynamoDB Stream\nFilter: INSERT SK prefix EVENT#| PlannerFn["Planner Lambda (Python 3.13)\napp.stream_handler.handler"]
    PlannerFn -->|Conditional Put\nPLAN#CURRENT| DDB
    PlannerFn -->|On exhausted retries| SQS["Amazon SQS\nPlannerFailureQueue"]
    ApiFn -->|EMF stdout| CW["Amazon CloudWatch\nLogs (7d) · OpsDashboard\nStreamLagAlarm (IteratorAge)"]
    PlannerFn -->|EMF stdout| CW
```

## Atomic Claim & Stream-Triggered Recovery Flow

```mermaid
sequenceDiagram
    autonumber
    participant V as Volunteer UI
    participant API as API Lambda
    participant DDB as DynamoDB (ReliefTable)
    participant STR as DynamoDB Stream
    participant PLN as Planner Lambda

    V->>API: POST /deliveries/claim (rowId, qty, Idempotency-Key)
    API->>DDB: GetItem IDEMP#sub#key (ConsistentRead)
    API->>DDB: GetItem PLAN#CURRENT (ConsistentRead)
    API->>DDB: TransactWriteItems [STOCK, REQ, DELIVERY, EVENT#, IDEMP#]
    alt First claimant
        DDB-->>API: Commit OK
        API-->>V: 201 CLAIMED
    else Concurrent claimant on same row
        DDB-->>API: TransactionCanceledException (DELIVERY / STOCK)
        API-->>V: 409 ALREADY_CLAIMED / STOCK_CONFLICT
    end
    DDB->>STR: INSERT EVENT#StockReserved
    STR->>PLN: Trigger batch (ReportBatchItemFailures)
    PLN->>DDB: Bracketed count + consistent snapshot (c1 == c2)
    PLN->>DDB: Conditional Put PLAN#CURRENT (basedOnEventCount < c1)
```

## Delivery State Machine

```mermaid
stateDiagram-v2
    [*] --> CLAIMED: POST /deliveries/claim (atomic 5-item tx)
    CLAIMED --> PICKED_UP: POST /deliveries/{id}/pickup
    PICKED_UP --> DELIVERED: POST /deliveries/{id}/complete
    CLAIMED --> CANCELLED: POST /deliveries/{id}/cancel
    CLAIMED --> CANCELLED_DEMAND: PUT /shelters/{id}/requests/{item}\n(DEMAND_REDUCED release)
    PICKED_UP --> PICKED_UP: POST /deliveries/{id}/redirect\n(toShelterId, redirectedFrom)
```

## Why DynamoDB Streams + Lambda instead of EventBridge
Every mutation writes its state change and immutable `EVENT#<ULID>` item in a single `TransactWriteItems` call. DynamoDB Streams triggers the planner directly from that committed event with zero gap between state written and event published.
