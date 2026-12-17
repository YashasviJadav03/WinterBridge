# WinterBridge Deployment & Verification Commands

## Prerequisites
- Python 3.12 (or 3.10+ locally for unit tests)
- AWS CLI v2 configured (`aws sts get-caller-identity` and `aws configure get region` -> `ap-south-1`)
- AWS SAM CLI (`sam --version`)
- Node LTS + npm

## 1. Validate & Build
```bash
sam validate --lint
sam build
```

## 2. Deploy
```bash
sam deploy --guided --stack-name winterbridge-dev --region ap-south-1 --capabilities CAPABILITY_IAM
```
After creating the Amplify app, redeploy with `WebOrigin` set to the exact HTTPS Amplify URL:
```bash
sam deploy --stack-name winterbridge-dev --region ap-south-1 --capabilities CAPABILITY_IAM \
  --parameter-overrides WebOrigin=https://<your-amplify-domain> DevOrigin=http://localhost:5173
```

## 3. Create Cognito Users
Set `COORD_PW`, `VOLUNTEER1_PW`, `VOLUNTEER2_PW` in your shell environment (never commit them), then run:
```bash
bash scripts/create_users.sh
```

## 4. Run Phase 1 Smoke Test
Export `API_URL`, `USER_POOL_ID`, `TEST_CLIENT_ID`, `COORD_PW`, `VOLUNTEER1_PW` from stack outputs, then run:
```bash
python scripts/smoke.py
```
