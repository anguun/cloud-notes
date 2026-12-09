# Cloud Notes

A simple notes website on AWS. Sign up, log in, write notes, search them, delete them.

## Problem it solves

Your notes live in the cloud, so you can open them from any browser, and only you can see yours.

## AWS services used

- **S3 + CloudFront:** hosts the website
- **Cognito:** sign up and login
- **API Gateway:** the API
- **Lambda:** the code behind the API
- **DynamoDB:** stores the notes
- **CloudWatch:** logs, an error alarm, and a dashboard
- **IAM:** permissions

## Architecture

```mermaid
flowchart LR
    U[Browser] --> CF[CloudFront] --> S3[(S3 website)]
    U -->|login| COG[Cognito]
    U -->|token| API[API Gateway] --> L[Lambda] --> DB[(DynamoDB)]
    L --> CW[CloudWatch]
```

The browser loads the page from CloudFront and logs in with Cognito. Every API call carries the login token. API Gateway checks it, then Lambda reads and writes only that user's notes in DynamoDB.

## What you need

AWS account with the AWS CLI set up, Terraform, Python 3.12, Git.

## Deploy

**One time setup:**
```
cd bootstrap
terraform init
terraform apply
```
Then add two GitHub secrets (Settings, Secrets and variables, Actions): `AWS_ROLE_ARN` and `TF_STATE_BUCKET`, using the values the command above prints.

**Every deploy:** push to `main`. The pipeline deploys everything.

**Deploy by hand instead:**
```
cd terraform
copy backend.hcl.example backend.hcl    (fill in the bucket name)
terraform init -backend-config=backend.hcl
terraform apply
```

**Delete everything:** `terraform destroy` in the `terraform` folder.

## Permissions

- **Lambda role:** can only use the notes table and write its own logs.
- **GitHub deploy role:** only workflows on `main` of this repo can use it, and it only covers `cloud-notes` resources.
- **Users:** can only see their own notes.

No admin roles. No AWS keys stored anywhere.

## Run the tests

```
pip install -r requirements-dev.txt
python -m pytest -v
```

After every deploy, `scripts/smoke_test.py` also checks the live app: login, create, edit, and delete a note.

## How the pipeline works

Every push runs unit tests, a Terraform check, a security scan (tfsec), and a secret scan (gitleaks). Pushes to `main` then deploy with Terraform and run the smoke test.

## Security

No secrets in the repo. Known accepted risks: no WAF, default CloudFront certificate, AWS managed encryption keys.

## Screenshots

![Terraform apply](docs/screenshots/terraform-apply.png)
![AWS resources](docs/screenshots/aws-resources.png)
![IAM permissions](docs/screenshots/iam-permissions.png)
![The app](docs/screenshots/app.png)
![Tests passing](docs/screenshots/tests.png)
![Pipeline](docs/screenshots/pipeline.png)
![Monitoring](docs/screenshots/monitoring.png)
