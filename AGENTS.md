# WinterBridge Agent Guidelines

- Single source of truth: `WinterBridge_Blueprint_v2.pdf`.
- Backend is pure Python 3.12 + runtime `boto3` (no Pydantic, no heavy dependencies).
- Every DynamoDB expression uses `ExpressionAttributeNames`. Never use floats for stock; use `Decimal` for coordinates.
- Quantities are non-negative integers; timestamps are UTC ISO-8601; IDs are server-generated.
- Never commit `.env`, AWS credentials, or user passwords.
- Never simulate AWS while claiming a live deployment. Report only measured test results.
