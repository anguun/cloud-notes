#!/usr/bin/env python3
"""Post-deploy smoke test against the live Cloud Notes stack.

Runs in the CI/CD pipeline right after `terraform apply`. It checks:
  1. The website is served over HTTPS.
  2. The API rejects requests with no token and with a bad token.
  3. A real signed-in user can create, list, update, and delete a note.

It creates a temporary Cognito user (no email is sent) and always deletes it.

Required environment variables:
  SITE_URL, API_URL, USER_POOL_ID, CLIENT_ID
Optional: AWS_REGION (default us-west-2). AWS credentials come from the
environment (the GitHub Actions OIDC role in CI).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

import boto3


def require_env(name):
    value = os.environ.get(name)
    if not value:
        sys.exit(f"Missing required environment variable: {name}")
    return value


SITE_URL = require_env("SITE_URL").rstrip("/")
API_URL = require_env("API_URL").rstrip("/")
USER_POOL_ID = require_env("USER_POOL_ID")
CLIENT_ID = require_env("CLIENT_ID")
REGION = os.environ.get("AWS_REGION", "us-west-2")

failures = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        failures.append(name)


def request(method, url, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", token)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as err:
        status, raw = err.code, err.read()
    try:
        parsed = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        parsed = None
    return status, parsed, raw


def check_site():
    # A brand new CloudFront distribution can take a moment to answer.
    for attempt in range(6):
        status, _, raw = request("GET", SITE_URL + "/")
        if status == 200:
            break
        time.sleep(10)
    check("Website returns 200", status == 200, f"status {status}")
    check("Website serves the app", b"Cloud Notes" in raw)
    status, _, raw = request("GET", SITE_URL + "/config.js")
    check("config.js is served", status == 200 and b"apiBaseUrl" in raw)


def check_api_rejects_unauthenticated():
    status, _, _ = request("GET", API_URL + "/notes")
    check("API rejects request with no token (401)", status == 401, f"status {status}")
    status, _, _ = request("GET", API_URL + "/notes", token="not-a-real-token")
    check("API rejects request with bad token (401)", status == 401, f"status {status}")


def check_note_lifecycle():
    idp = boto3.client("cognito-idp", region_name=REGION)
    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    password = f"Smoke-{uuid.uuid4().hex}A1"
    created = False
    try:
        idp.admin_create_user(
            UserPoolId=USER_POOL_ID,
            Username=email,
            UserAttributes=[
                {"Name": "email", "Value": email},
                {"Name": "email_verified", "Value": "true"},
            ],
            MessageAction="SUPPRESS",
        )
        created = True
        idp.admin_set_user_password(
            UserPoolId=USER_POOL_ID, Username=email, Password=password, Permanent=True
        )
        auth = idp.initiate_auth(
            ClientId=CLIENT_ID,
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": email, "PASSWORD": password},
        )
        token = auth["AuthenticationResult"]["IdToken"]
        check("Test user can sign in and get a token", True)

        status, note, _ = request(
            "POST", API_URL + "/notes", token,
            {"title": "Smoke test", "body": "hello from CI", "tags": ["ci"]},
        )
        check("Create note returns 201", status == 201, f"status {status}")
        note_id = (note or {}).get("note_id")

        status, data, _ = request("GET", API_URL + "/notes", token)
        titles = [n["title"] for n in (data or {}).get("notes", [])]
        check("Created note appears in list", status == 200 and "Smoke test" in titles)

        status, updated, _ = request(
            "PUT", f"{API_URL}/notes/{note_id}", token,
            {"title": "Smoke test (edited)", "body": "changed", "tags": ["ci"]},
        )
        check("Update note returns 200", status == 200 and (updated or {}).get("title") == "Smoke test (edited)",
              f"status {status}")

        status, _, _ = request("POST", API_URL + "/notes", token, {"title": ""})
        check("Empty title is rejected (400)", status == 400, f"status {status}")

        status, _, _ = request("DELETE", f"{API_URL}/notes/{note_id}", token)
        check("Delete note returns 204", status == 204, f"status {status}")

        status, data, _ = request("GET", API_URL + "/notes", token)
        check("Note is gone after delete", status == 200 and (data or {}).get("notes") == [])
    except Exception as err:  # report any unexpected failure as a test failure
        check("Authenticated note lifecycle ran without errors", False, repr(err))
    finally:
        if created:
            try:
                idp.admin_delete_user(UserPoolId=USER_POOL_ID, Username=email)
                print("Cleaned up temporary test user")
            except Exception as err:
                print(f"WARNING: could not delete test user {email}: {err!r}")


if __name__ == "__main__":
    check_site()
    check_api_rejects_unauthenticated()
    check_note_lifecycle()
    print()
    if failures:
        print(f"{len(failures)} check(s) failed: {', '.join(failures)}")
        sys.exit(1)
    print("All smoke tests passed.")
