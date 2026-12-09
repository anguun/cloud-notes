# Cloud Notes

A serverless note taking web app on AWS. Sign up, log in, then create, edit, tag, search, and delete notes. Everything is provisioned with Terraform and checked by a GitHub Actions pipeline.

IT 3200 Cloud Computing Final Project (option 10, cloud-hosted web application).

## Problem it solves

Notes should be available from any browser, private to each person, and cheap to run. This app keeps each user's notes in the cloud behind real authentication, with no servers to patch or babysit.

## Cloud provider and services (AWS, us-west-2)

| Service | Role |
| --- | --- |
| S3 + CloudFront | Hosts the web page over HTTPS. The bucket is private; only CloudFront can read it. |
| Cognito | Sign up, email verification, login, and JWT tokens. |
| API Gateway (HTTP API) | REST endpoints, with a JWT authorizer that rejects anyone not signed in. |
| Lambda (Python 3.12) | Note logic: create, list, update, delete, search. |
| DynamoDB | Stores notes, keyed by user so people only see their own. |
| CloudWatch | Logs, an error alarm, and a health dashboard. |
| IAM | A least-privilege role for the Lambda. |

## Architecture

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| CF[CloudFront]
    CF -->|OAC, private| S3[(S3 site bucket)]
    U -->|sign up / log in| COG[Cognito user pool]
    U -->|HTTPS + JWT| APIGW[API Gateway HTTP API]
    APIGW -->|verify JWT| COG
    APIGW --> L[Lambda: notes API]
    L --> DDB[(DynamoDB notes table)]
    L --> CW[CloudWatch logs]
    CW --> AL[Error alarm + dashboard]
```

How a request flows: the browser loads the page from CloudFront. It logs in directly with Cognito and receives a token. Every call to `/notes` sends that token; API Gateway verifies it before the Lambda ever runs. The Lambda reads the user's ID from the verified token and only touches rows for that ID.

## Repository layout

```
terraform/   infrastructure as code for the app (one file per concern)
bootstrap/   one-time setup: remote state bucket, lock table, GitHub deploy role
scripts/     post-deploy smoke test
src/lambda/  Lambda handler (Python)
frontend/    static web page
tests/       pytest unit tests (DynamoDB mocked with moto)
.github/     CI workflow
docs/        screenshots
```

## Prerequisites

- An AWS account and the AWS CLI configured (`aws configure`), with permission to create the resources above
- [Terraform](https://developer.hashicorp.com/terraform/install) 1.5 or newer
- Python 3.12 (only needed to run tests locally)
- Git

## Deploy

Deployment has two parts: a one-time bootstrap you run yourself, then the app stack, which GitHub Actions deploys on every push to `main`. You can also deploy the app stack from your own machine.

### 1. One-time bootstrap (run locally, with admin credentials)

This creates the remote state bucket and lock table, plus an IAM role that GitHub Actions assumes through OIDC (no AWS keys stored anywhere).

```bash
cd bootstrap
terraform init
terraform apply
```

If `github_repo` is not `anguun/cloud-notes`, pass `-var="github_repo=owner/name"`. If your AWS account already has a GitHub OIDC provider, the apply will say so; import it or remove that resource.

Keep `bootstrap/terraform.tfstate`. It is gitignored and is the only record of these resources.

### 2. Add two GitHub repository secrets

Settings, then Secrets and variables, then Actions:

| Secret | Value |
| --- | --- |
| `AWS_ROLE_ARN` | `github_actions_role_arn` output from the bootstrap |
| `TF_STATE_BUCKET` | `state_bucket` output from the bootstrap |

These are identifiers, not credentials. The role can only be assumed by workflows on `main` of this repo.

### 3. Deploy the app

Push to `main`. The pipeline tests, scans, then runs `terraform apply` and a live smoke test. Open the Actions tab to watch it.

To deploy from your own machine instead:

```bash
cd terraform
cp backend.hcl.example backend.hcl     # then fill in the bucket name
terraform init -backend-config=backend.hcl
terraform fmt -recursive
terraform validate
terraform plan
terraform apply
```

Terraform prints `site_url`. Open it, select **Create an account**, enter an email and a password (10+ characters, upper and lower case, a number), then enter the code Cognito emails you.

If you already applied once with local state, run `terraform init -backend-config=backend.hcl -migrate-state` to move it to S3.

### Tear down

```bash
cd terraform && terraform destroy
cd ../bootstrap && terraform destroy   # empty the state bucket first
```

The page is served with caching disabled, so changes to `frontend/index.html` show up after the next deploy.

## Identity management and permissions

| Identity | Permissions |
| --- | --- |
| Lambda execution role (`cloud-notes-lambda-role`) | DynamoDB `PutItem`, `UpdateItem`, `DeleteItem`, `Query` on the notes table only. CloudWatch `CreateLogStream` and `PutLogEvents` on its own log group only. |
| GitHub Actions deploy role (`cloud-notes-github-deploy`) | Assumed through OIDC, only by workflows on `main` of this repo, for one hour at a time. Scoped to `cloud-notes-*` resources wherever AWS supports resource level permissions (DynamoDB, Lambda, log group, IAM role, alarms, dashboards, site bucket, state bucket and lock table). CloudFront and Cognito use `*` because AWS does not support resource level permissions for creating those. Cognito is limited to the deploy region. |
| CloudFront (origin access control) | `s3:GetObject` on the site bucket, restricted to this one distribution. |
| API Gateway | Allowed to invoke this one Lambda only. |
| End users (Cognito) | Can call the API with a valid token and only ever read or change notes stored under their own user ID. |

No Owner or Administrator roles are used. The deploy role cannot attach managed policies or touch any IAM role except the Lambda role.

## Security practices

- No credentials, keys, or secrets in the repo. The pipeline uses GitHub OIDC for short-lived AWS credentials; no AWS keys are stored in GitHub.
- The Cognito app client has no secret (browser app), and `config.js` holds only public identifiers.
- Automated secret scanning (gitleaks) runs on every push and pull request.
- Automated infrastructure scanning (tfsec) fails the build on any HIGH or CRITICAL finding.
- Terraform state is in a private, encrypted, versioned S3 bucket with locking.
- S3 public access fully blocked, encryption on, versioning on
- HTTPS only, with CloudFront security headers
- JWT required on every API route, plus throttling on the API stage
- DynamoDB encryption and point-in-time recovery on
- Input validation in the Lambda (length limits, types, tag limits)
- `.gitignore` excludes state files, `.tfvars`, `backend.hcl`, and keys

### Accepted risks (documented tfsec exceptions)

| Finding | Why it is accepted |
| --- | --- |
| CloudFront has no WAF | A web ACL has a monthly fee, which is out of scope for a demo project. |
| CloudFront minimum TLS policy | Cannot be set on the default `*.cloudfront.net` certificate. Needs a custom domain and ACM certificate. |
| S3 uses AWS managed keys, not a customer managed KMS key | Adds key cost and key policy complexity for CloudFront access. Data is still encrypted at rest. |
| Wildcard on log streams in the Lambda log policy | Log stream names are generated at runtime. The wildcard is limited to streams inside one log group. |

MEDIUM and LOW findings (access logging, X-Ray tracing, customer managed keys for DynamoDB and log groups) are reported by tfsec but do not fail the build. They are the next hardening steps for a production version.

## Testing

**Unit tests (run in CI on every push):**

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest -v
```

They run against a mocked DynamoDB and cover create, list, update, delete, search, tag filtering, input validation, missing login, and the key security scenario: **one user cannot see, edit, or delete another user's notes**.

**Live integration test (runs in CI after every deploy):** `scripts/smoke_test.py` runs against the real deployed stack. It checks that:

1. The website is served over HTTPS
2. The API rejects a request with no token and a request with a bad token (401)
3. A temporary Cognito user can sign in, create a note, see it in the list, edit it, get a 400 for an empty title, delete it, and see it gone
4. The temporary user is deleted afterward

**Edge cases worth screenshotting:** wrong password on the login page, an API call with no token (401), a validation error, and the Lambda error alarm.

## CI/CD pipeline

`.github/workflows/ci.yml` runs on every push to `main` and on every pull request. Pull requests run the checks only. Pushes to `main` also deploy.

```mermaid
flowchart LR
    P[Push or pull request] --> T[Unit tests]
    P --> F[Terraform fmt + validate]
    P --> S[tfsec scan]
    P --> G[gitleaks secret scan]
    T --> D{Push to main?}
    F --> D
    S --> D
    G --> D
    D -->|yes| O[Assume AWS role via OIDC]
    O --> A[terraform plan + apply]
    A --> M[Live smoke test]
```

1. **Unit tests:** pytest.
2. **Terraform format and validate:** `fmt -check`, `init -backend=false`, `validate`, for both `terraform/` and `bootstrap/`.
3. **tfsec:** fails on HIGH or CRITICAL findings.
4. **gitleaks:** scans the full git history for secrets.
5. **Deploy (main only, after all four pass):** GitHub mints a short-lived OIDC token, AWS exchanges it for temporary credentials on the deploy role, Terraform plans and applies against the remote state, and the smoke test runs against the live stack. Deploys run one at a time so two applies never overlap.

## Monitoring and troubleshooting

- **Logs:** CloudWatch log group `/aws/lambda/cloud-notes-api` (structured entries per request, no note content logged)
- **Alarm:** `cloud-notes-lambda-errors` fires when the Lambda throws an error
- **Dashboard:** `cloud-notes-health` shows API requests, 4xx and 5xx, Lambda invocations, errors, and duration

To see it work, sign in, then in the browser dev tools (Network tab) watch the `/notes` calls, and check the dashboard and log group in the AWS console.

## Screenshots

Add these to `docs/screenshots/` and link them here:

- `terraform apply` output (bootstrap and app)
- Resources in the AWS console (S3, Lambda, DynamoDB, Cognito, API Gateway, CloudFront)
- The Lambda IAM role and policy, and the GitHub deploy role with its trust policy
- The remote state bucket
- The running app with a few notes
- Edge cases: wrong password, request with no token (401), validation error
- pytest passing locally
- GitHub Actions run with all jobs green, including deploy and smoke test
- The smoke test output in the Actions log
- CloudWatch dashboard, logs, and the error alarm
