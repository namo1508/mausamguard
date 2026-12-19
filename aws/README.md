# MausamGuard — AWS Serverless Integration (AWS SAM)

> **Status:** Prepared and unit-tested locally. **NOT yet deployed to AWS.**  
> Do not claim AWS integration is live until you have deployed this stack and verified the returned endpoint.

## Architecture

```text
Browser (frontend/)
   │  HTTPS GET /weather?city=Bhopal
   ▼
Amazon API Gateway (HTTP API v2, CORS configured)
   │  Lambda proxy integration (payload v2.0)
   ▼
AWS Lambda (Python 3.12 · 256 MB · 15s timeout)
   │  Reuses backend/weather_service.py, backend/risk.py, backend/conditions.py
   ▼
Open-Meteo Geocoding & Forecast APIs
   │
   ▼
Amazon CloudWatch Logs (7-day retention)
```

No business logic is duplicated. The root `Makefile` packages only:
- `aws/lambda_function.py` (renamed to `lambda_function.py` at the package root)
- `backend/weather_service.py`
- `backend/risk.py`
- `backend/conditions.py`
- Runtime dependencies from `aws/requirements.txt` (`requests==2.34.2`)

The existing local FastAPI app (`backend/main.py`) remains completely intact as your local development fallback.

---

## Prerequisites

1. An AWS account with billing alerts enabled.
2. **AWS CLI v2** installed locally.
3. **AWS SAM CLI** installed locally.
4. **Python 3.12** (or Docker with `--use-container`) for `sam build`.
5. **GNU `make`** (included with Xcode Command Line Tools on macOS).

*(At the time Stage 3 was prepared, neither `aws` nor `sam` was installed on this machine.)*

On macOS with Homebrew:
```bash
brew install awscli aws-sam-cli
```

---

## Security & IAM Permissions

**Never commit AWS access keys, secret keys, or `samconfig.toml` to Git** (`.gitignore` already excludes `.env*`, `*.pem`, `*.key`, `.aws-sam/`, and `samconfig.toml`).

Prefer temporary credentials via **AWS IAM Identity Center (SSO)**:
```bash
aws configure sso
aws sso login --profile mausamguard
```

### Runtime Role Permissions (Least Privilege)
- The deployed Lambda function needs only `AWSLambdaBasicExecutionRole` (write logs to its dedicated 7-day CloudWatch log group `/aws/lambda/<stack>-weather-api`).
- No S3 buckets, databases, VPCs, or API secrets are required because Open-Meteo is a public unauthenticated API.

### Deployer Permissions Required
The IAM user/role running `sam deploy` needs permission to manage only the resources in `template.yaml`:
- AWS CloudFormation (stack create/update/delete, change sets)
- AWS Lambda (create/update/delete function, logging config, invoke permission)
- Amazon API Gateway v2 (create/update/delete HTTP API, routes, integrations, stages)
- AWS IAM (create/attach/delete the Lambda execution role created by SAM)
- Amazon CloudWatch Logs (create/delete log group and set 7-day retention)
- Amazon S3 (read/write the SAM deployment artifact bucket managed by `sam deploy --guided`)

---

## Expected Costs (AWS Free Tier)

| Service | Configuration | Estimated Hackathon Cost |
| :--- | :--- | :--- |
| **AWS Lambda** | Python 3.12, 256 MB, 15s timeout | **$0.00/mo** within Free Tier (1M requests + 400,000 GB-sec/mo) |
| **API Gateway HTTP API v2** | 3 routes (`GET /`, `/health`, `/weather`) | **$0.00/mo** within Free Tier (1M requests/mo first 12 months; then ~$1.00/M) |
| **CloudWatch Logs** | 7-day retention | **$0.00/mo** within Free Tier (5 GB ingestion/mo) |
| **Open-Meteo API** | Public non-commercial tier | **$0.00/mo** |

> Tip: Always set a low AWS Budgets alert (e.g., \$1–\$5) before deploying to catch unexpected traffic.

---

## Validation & Build (No AWS Resources Created)

Run from the `MausamGuard/` project root:

```bash
# 1. Run all unit tests (including Lambda handler tests)
backend/.venv/bin/pytest -v tests

# 2. Validate SAM template syntax
sam validate --lint

# 3. Build deployment artifact locally (uses Makefile)
sam build
```

Optional local emulation (requires Docker):
```bash
sam local start-api --port 3001
curl "http://127.0.0.1:3001/weather?city=Bhopal"
```

---

## Deployment (Wait for Explicit Approval Before Running)

Deploy to `ap-south-1` (Mumbai) for lowest latency from India:

```bash
sam deploy --guided \
  --region ap-south-1 \
  --stack-name mausamguard-api
```

During the guided prompt:
- Confirm `CorsAllowOrigins` includes your exact frontend origin(s), e.g. `http://127.0.0.1:5500,http://localhost:5500` (plus any hosted frontend HTTPS origin you add later).
- Confirm changeset creation before deploying.
- Note the `ApiBaseUrl` printed in the stack `Outputs`.

---

## Live Verification

Replace `<API_BASE_URL>` with the `ApiBaseUrl` output from `sam deploy`:

```bash
# 1. Health check
curl -i "<API_BASE_URL>/health"

# 2. Valid city (Bhopal)
curl -s "<API_BASE_URL>/weather?city=Bhopal" | python3 -m json.tool

# 3. Missing query parameter (expects HTTP 400)
curl -i "<API_BASE_URL>/weather"

# 4. Invalid city (expects HTTP 404)
curl -i "<API_BASE_URL>/weather?city=InvalidCityXYZ"
```

### Connecting the Frontend (Only After Verification)
In `frontend/index.html`, set `window.MAUSAMGUARD_API_BASE` **before** loading `./js/config.js` (or update `DEFAULT_API_BASE` in `frontend/js/config.js`):

```html
<script>window.MAUSAMGUARD_API_BASE = "https://<api-id>.execute-api.ap-south-1.amazonaws.com";</script>
```

The footer badge automatically switches from `API: Local FastAPI` to `API: Remote Serverless`.

---

## Teardown (Clean Up All AWS Resources)

```bash
sam delete --stack-name mausamguard-api --region ap-south-1
```

Remove the managed SAM deployment S3 bucket afterwards if no longer needed.
