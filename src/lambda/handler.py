"""Notes API Lambda behind an API Gateway HTTP API with a Cognito JWT authorizer.

Routes:
    GET    /notes          list the caller's notes (optional ?q= and ?tag=)
    POST   /notes          create a note
    PUT    /notes/{id}     update a note
    DELETE /notes/{id}     delete a note

Every note is stored under the caller's Cognito "sub", so users can only
ever see or change their own notes.
"""
import json
import logging
import os
import time
import uuid
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MAX_TITLE = 200
MAX_BODY = 10000
MAX_TAGS = 10
MAX_TAG_LEN = 30


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def get_table():
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _json_default(value):
    if isinstance(value, Decimal):
        return int(value) if value == int(value) else float(value)
    raise TypeError(f"Cannot serialize {type(value)}")


def respond(status, body=None):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": "" if body is None else json.dumps(body, default=_json_default),
    }


def get_user_id(event):
    try:
        sub = event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]
    except (KeyError, TypeError):
        sub = None
    if not sub:
        raise ApiError(401, "Not signed in.")
    return sub


def parse_payload(event):
    try:
        payload = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        raise ApiError(400, "Request body must be valid JSON.")
    if not isinstance(payload, dict):
        raise ApiError(400, "Request body must be a JSON object.")

    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ApiError(400, "A title is required.")
    title = title.strip()
    if len(title) > MAX_TITLE:
        raise ApiError(400, f"Title must be {MAX_TITLE} characters or fewer.")

    body = payload.get("body", "")
    if not isinstance(body, str):
        raise ApiError(400, "Body must be text.")
    if len(body) > MAX_BODY:
        raise ApiError(400, f"Body must be {MAX_BODY} characters or fewer.")

    tags = payload.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise ApiError(400, "Tags must be a list of text values.")
    clean_tags = []
    for tag in tags:
        tag = tag.strip().lower()
        if tag and tag not in clean_tags:
            clean_tags.append(tag[:MAX_TAG_LEN])
    if len(clean_tags) > MAX_TAGS:
        raise ApiError(400, f"Use {MAX_TAGS} tags or fewer.")

    return {"title": title, "body": body, "tags": clean_tags}


def list_notes(user_id, params):
    table = get_table()
    items, kwargs = [], {"KeyConditionExpression": Key("user_id").eq(user_id)}
    while True:
        result = table.query(**kwargs)
        items.extend(result.get("Items", []))
        if "LastEvaluatedKey" not in result:
            break
        kwargs["ExclusiveStartKey"] = result["LastEvaluatedKey"]

    q = (params.get("q") or "").strip().lower()
    tag = (params.get("tag") or "").strip().lower()
    if q:
        items = [
            n for n in items
            if q in n["title"].lower()
            or q in n.get("body", "").lower()
            or any(q in t for t in n.get("tags", []))
        ]
    if tag:
        items = [n for n in items if tag in n.get("tags", [])]

    items.sort(key=lambda n: n["updated_at"], reverse=True)
    return respond(200, {"notes": items})


def create_note(user_id, event):
    data = parse_payload(event)
    now = int(time.time())
    note = {
        "user_id": user_id,
        "note_id": uuid.uuid4().hex,
        "created_at": now,
        "updated_at": now,
        **data,
    }
    get_table().put_item(Item=note)
    return respond(201, note)


def update_note(user_id, note_id, event):
    data = parse_payload(event)
    try:
        result = get_table().update_item(
            Key={"user_id": user_id, "note_id": note_id},
            UpdateExpression="SET #t = :t, #b = :b, #g = :g, #u = :u",
            ConditionExpression="attribute_exists(note_id)",
            ExpressionAttributeNames={
                "#t": "title", "#b": "body", "#g": "tags", "#u": "updated_at",
            },
            ExpressionAttributeValues={
                ":t": data["title"], ":b": data["body"],
                ":g": data["tags"], ":u": int(time.time()),
            },
            ReturnValues="ALL_NEW",
        )
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ApiError(404, "Note not found.")
        raise
    return respond(200, result["Attributes"])


def delete_note(user_id, note_id):
    try:
        get_table().delete_item(
            Key={"user_id": user_id, "note_id": note_id},
            ConditionExpression="attribute_exists(note_id)",
        )
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ApiError(404, "Note not found.")
        raise
    return respond(204)


def lambda_handler(event, context):
    route = event.get("routeKey", "")
    try:
        user_id = get_user_id(event)
        note_id = (event.get("pathParameters") or {}).get("id")
        logger.info(json.dumps({"route": route, "user": user_id}))

        if route == "GET /notes":
            return list_notes(user_id, event.get("queryStringParameters") or {})
        if route == "POST /notes":
            return create_note(user_id, event)
        if route == "PUT /notes/{id}" and note_id:
            return update_note(user_id, note_id, event)
        if route == "DELETE /notes/{id}" and note_id:
            return delete_note(user_id, note_id)
        raise ApiError(404, "Route not found.")
    except ApiError as err:
        logger.warning(json.dumps({"route": route, "status": err.status, "error": err.message}))
        return respond(err.status, {"error": err.message})
    except Exception:
        logger.exception("Unhandled error on %s", route)
        return respond(500, {"error": "Something went wrong on our side. Try again."})
