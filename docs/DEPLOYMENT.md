# WinterBridge Deployment & Verification Commands

## Prerequisites
- Python 3.13 (or 3.10+ locally for unit tests)
- AWS CLI v2 (or AWS CloudShell in `ap-southeast-2`)
- AWS SAM CLI (`sam --version`)
- Node LTS + npm

## 1. Validate & Build
```bash
sam validate --lint
sam build
```

## 2. Deploy (`ap-southeast-2`)
```bash
sam deploy --stack-name winterbridge-dev --region ap-southeast-2 --capabilities CAPABILITY_IAM --resolve-s3 \
  --parameter-overrides WebOrigin=https://winterbridge.amplify.app DevOrigin=http://localhost:5173
```

## 3. Create Cognito Users
Set `COORD_PW`, `VOLUNTEER1_PW`, `VOLUNTEER2_PW`, and `VIEWER_PW` in your shell environment (never commit them), then run:
```bash
bash scripts/create_users.sh
```

## 4. Smoke Test & Seed Synthetic Data
Export `API_URL`, `USER_POOL_ID`, `WEB_CLIENT_ID`, `TEST_CLIENT_ID`, and user passwords from stack outputs, then run:
```bash
python3 scripts/smoke.py
python3 scripts/seed.py
```

## 5. Live Concurrency, Soak, Metrics & Chaos Verification
```bash
python3 scripts/race.py
python3 scripts/soak.py
python3 scripts/metrics.py
bash scripts/chaos.sh
```

## 6. Clean Reset Before Final Demo Recording (Never Run During Judging)
```bash
python3 scripts/reset.py --stack winterbridge-dev --region ap-southeast-2 --confirm
python3 scripts/seed.py
```
