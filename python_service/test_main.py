import asyncio
import json
import os
import unittest
from contextlib import nullcontext
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from starlette.requests import Request

from main import normalize_customer, require_internal_user, update_order, validate_uuid


class InternalAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.previous_secret = os.environ.get("PYTHON_API_SECRET")
        os.environ["PYTHON_API_SECRET"] = "unit-test-secret"

    def tearDown(self):
        if self.previous_secret is None:
            os.environ.pop("PYTHON_API_SECRET", None)
        else:
            os.environ["PYTHON_API_SECRET"] = self.previous_secret

    def test_requires_shared_secret_and_user_id(self):
        self.assertEqual(
            require_internal_user("unit-test-secret", "authenticated-user"),
            "authenticated-user",
        )
        for token, user_id in (("wrong", "authenticated-user"), ("unit-test-secret", None)):
            with self.subTest(token=token, user_id=user_id):
                with self.assertRaises(HTTPException) as raised:
                    require_internal_user(token, user_id)
                self.assertEqual(raised.exception.status_code, 401)


class BusinessInputValidationTests(unittest.TestCase):
    def test_normalizes_customer_and_rejects_invalid_total(self):
        result = normalize_customer({"name": "  Ada Lovelace ", "totalPurchase": 12.5})
        self.assertEqual(result["name"], "Ada Lovelace")
        self.assertEqual(result["email"], None)
        self.assertEqual(str(result["totalPurchase"]), "12.5")
        with self.assertRaises(HTTPException):
            normalize_customer({"name": "Ada", "totalPurchase": -1})

    def test_rejects_non_uuid_record_ids(self):
        with self.assertRaises(HTTPException) as raised:
            validate_uuid("not-a-uuid", "invalid")
        self.assertEqual(raised.exception.status_code, 400)


class FakeCursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeOrderConnection:
    def __init__(self, previous_status):
        self.previous_status = previous_status
        self.status = previous_status
        self.notifications = []
        self.order_id = uuid4()
        self.customer_id = uuid4()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def transaction(self):
        return nullcontext()

    def execute(self, query, params=()):
        if "FOR UPDATE OF o" in query:
            return FakeCursor({
                "status": self.previous_status,
                "delivery_code": "SHIP-123",
                "customer_name": "Ada",
            })
        if query.startswith("UPDATE orders SET status"):
            self.status = params[0]
            return FakeCursor()
        if query.startswith("INSERT INTO order_status_notifications"):
            self.notifications.append(params)
            return FakeCursor()
        if query.lstrip().startswith("SELECT o.id"):
            return FakeCursor({
                "id": self.order_id,
                "customerId": self.customer_id,
                "customerName": "Ada",
                "customerPhone": "05551234567",
                "itemName": "Test item",
                "amount": Decimal("12.50"),
                "deliveryCode": "SHIP-123",
                "status": self.status,
                "estimatedDeliveryDays": 3,
                "estimatedDelivery": None,
                "createdAt": datetime.now(timezone.utc),
                "updatedAt": datetime.now(timezone.utc),
            })
        return FakeCursor()


def json_request(body):
    payload = json.dumps(body).encode()
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": payload, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "PATCH",
            "path": "/api/v1/orders/test",
            "headers": [(b"content-type", b"application/json")],
            "query_string": b"",
            "server": ("test", 80),
            "client": ("test", 1),
            "scheme": "http",
            "http_version": "1.1",
        },
        receive,
    )


class OrderNotificationTests(unittest.TestCase):
    def call_update(self, previous_status, next_status):
        connection = FakeOrderConnection(previous_status)
        with patch("main.database_url", return_value="postgresql://test"), patch(
            "main.psycopg.connect", return_value=connection
        ):
            result = asyncio.run(
                update_order(
                    str(connection.order_id),
                    json_request({"status": next_status}),
                    "authenticated-user",
                )
            )
        return result, connection

    def test_notification_is_logged_only_when_status_changes(self):
        changed, changed_connection = self.call_update("order_received", "preparing")
        unchanged, unchanged_connection = self.call_update("preparing", "preparing")

        self.assertEqual(changed["notification"], {"logged": True, "simulation": True})
        self.assertEqual(len(changed_connection.notifications), 1)
        self.assertEqual(changed_connection.notifications[0][0], "authenticated-user")
        self.assertIsNone(unchanged["notification"])
        self.assertEqual(unchanged_connection.notifications, [])


if __name__ == "__main__":
    unittest.main()
