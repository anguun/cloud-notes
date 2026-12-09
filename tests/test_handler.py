import json
import os

import boto3
import pytest
from moto import mock_aws

os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ["TABLE_NAME"] = "notes-test"

import handler  # noqa: E402


@pytest.fixture(autouse=True)
def table():
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="notes-test",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "note_id", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "user_id", "KeyType": "HASH"},
                {"AttributeName": "note_id", "KeyType": "RANGE"},
            ],
        )
        yield


def call(route, user="user-a", body=None, note_id=None, query=None):
    event = {
        "routeKey": route,
        "requestContext": {"authorizer": {"jwt": {"claims": {"sub": user}}}} if user else {},
        "pathParameters": {"id": note_id} if note_id else None,
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
    }
    resp = handler.lambda_handler(event, None)
    data = json.loads(resp["body"]) if resp["body"] else None
    return resp["statusCode"], data


def test_create_then_list():
    status, note = call("POST /notes", body={"title": "Groceries", "body": "milk", "tags": ["Home", "home"]})
    assert status == 201
    assert note["tags"] == ["home"]  # lowercased and de-duplicated

    status, data = call("GET /notes")
    assert status == 200
    assert [n["title"] for n in data["notes"]] == ["Groceries"]


def test_users_cannot_see_each_others_notes():
    call("POST /notes", user="user-a", body={"title": "Private"})
    status, data = call("GET /notes", user="user-b")
    assert status == 200
    assert data["notes"] == []


def test_user_cannot_edit_or_delete_another_users_note():
    _, note = call("POST /notes", user="user-a", body={"title": "Mine"})
    status, _ = call("PUT /notes/{id}", user="user-b", note_id=note["note_id"], body={"title": "Hacked"})
    assert status == 404
    status, _ = call("DELETE /notes/{id}", user="user-b", note_id=note["note_id"])
    assert status == 404


def test_update_note():
    _, note = call("POST /notes", body={"title": "Old", "body": "x"})
    status, updated = call("PUT /notes/{id}", note_id=note["note_id"], body={"title": "New", "body": "y", "tags": ["a"]})
    assert status == 200
    assert updated["title"] == "New"
    assert updated["tags"] == ["a"]


def test_delete_note():
    _, note = call("POST /notes", body={"title": "Temp"})
    status, _ = call("DELETE /notes/{id}", note_id=note["note_id"])
    assert status == 204
    _, data = call("GET /notes")
    assert data["notes"] == []


def test_search_and_tag_filter():
    call("POST /notes", body={"title": "Linux notes", "body": "systemd", "tags": ["school"]})
    call("POST /notes", body={"title": "Dinner", "body": "pasta", "tags": ["home"]})
    _, data = call("GET /notes", query={"q": "systemd"})
    assert [n["title"] for n in data["notes"]] == ["Linux notes"]
    _, data = call("GET /notes", query={"tag": "home"})
    assert [n["title"] for n in data["notes"]] == ["Dinner"]


@pytest.mark.parametrize("payload", [
    {"title": ""},
    {"title": "   "},
    {"body": "no title"},
    {"title": "x" * 201},
    {"title": "ok", "tags": "not-a-list"},
    {"title": "ok", "tags": [str(i) for i in range(11)]},
])
def test_validation_errors(payload):
    status, data = call("POST /notes", body=payload)
    assert status == 400
    assert "error" in data


def test_missing_auth_is_rejected():
    status, _ = call("GET /notes", user=None)
    assert status == 401


def test_unknown_route():
    status, _ = call("PATCH /notes")
    assert status == 404
