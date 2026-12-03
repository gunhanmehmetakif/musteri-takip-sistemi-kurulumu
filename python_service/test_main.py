import asyncio
import hashlib
import json
import os
import unittest
from contextlib import nullcontext
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from routers.cron import daily_delivery_check
from services.alerts import delivery_delay_message
from routers.reports import get_reports
from security import hash_password, protect_browser_requests, require_internal_token, require_internal_user, verify_password
from validation import normalize_customer, validate_uuid
from routers.orders import update_order
from config import validate_runtime_config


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

    def test_internal_job_requires_only_the_shared_secret(self):
        require_internal_token("unit-test-secret")
        with self.assertRaises(HTTPException) as raised:
            require_internal_token("wrong")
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


class PythonAuthenticationTests(unittest.TestCase):
    def test_verifies_better_auth_scrypt_hashes_and_nfkc_passwords(self):
        salt = "0123456789abcdef0123456789abcdef"
        expected = hashlib.scrypt(
            "café".encode(),
            salt=salt.encode(),
            n=16384,
            r=16,
            p=1,
            dklen=64,
            maxmem=128 * 16384 * 16 * 2,
        ).hex()
        stored_hash = f"{salt}:{expected}"

        self.assertTrue(verify_password("cafe\u0301", stored_hash))
        self.assertFalse(verify_password("incorrect", stored_hash))
        generated = hash_password("new-password")
        self.assertTrue(verify_password("new-password", generated))
        self.assertFalse(verify_password("new-password!", generated))

    def test_login_form_is_csrf_and_origin_protected(self):
        class FakeBrowserRequest:
            method = "POST"
            url = SimpleNamespace(path="/login")
            cookies = {"musteri360_csrf": "valid-csrf-token"}
            state = SimpleNamespace()

            def __init__(self, headers, token):
                self.headers = headers
                self.token = token

            async def body(self):
                return b""

            async def form(self):
                return {"_csrf": self.token}

        async def unused_call_next(_):
            raise AssertionError("Invalid browser request reached the route.")

        with patch.dict(
            os.environ,
            {"APP_BASE_URL": "http://testserver", "COOKIE_SECURE": "false"},
        ):
            missing_origin = asyncio.run(
                protect_browser_requests(
                    FakeBrowserRequest({"content-type": "application/x-www-form-urlencoded"}, "valid-csrf-token"),
                    unused_call_next,
                )
            )
            bad_token = asyncio.run(
                protect_browser_requests(
                    FakeBrowserRequest(
                        {
                            "origin": "http://testserver",
                            "content-type": "application/x-www-form-urlencoded",
                        },
                        "wrong-token",
                    ),
                    unused_call_next,
                )
            )
        self.assertEqual(missing_origin.status_code, 403)
        self.assertEqual(bad_token.status_code, 403)

    def test_form_body_is_available_to_route_after_csrf_validation(self):
        body = b"_csrf=valid-csrf-token&email=test%40example.com&password="
        messages = [{"type": "http.request", "body": body, "more_body": False}]

        async def receive():
            if messages:
                return messages.pop(0)
            return {"type": "http.disconnect"}

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "https",
            "path": "/login",
            "raw_path": b"/login",
            "query_string": b"",
            "headers": [
                (b"host", b"crm.example.com"),
                (b"origin", b"https://crm.example.com"),
                (b"content-type", b"application/x-www-form-urlencoded"),
                (b"cookie", b"musteri360_csrf=valid-csrf-token"),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("crm.example.com", 443),
        }
        request = Request(scope, receive)

        async def downstream(original_request):
            route_request = Request(original_request.scope, original_request.receive)
            form = await route_request.form()
            return Response(str(form.get("email", "")))

        with patch.dict(
            os.environ,
            {"APP_BASE_URL": "https://crm.example.com", "COOKIE_SECURE": "true"},
        ):
            response = asyncio.run(protect_browser_requests(request, downstream))

        self.assertEqual(response.body, b"test@example.com")

    def test_https_origins_require_secure_cookies(self):
        with patch.dict(
            os.environ,
            {"APP_BASE_URL": "http://localhost:3000", "COOKIE_SECURE": "false"},
        ):
            validate_runtime_config()
        with patch.dict(
            os.environ,
            {"APP_BASE_URL": "https://crm.example.com", "COOKIE_SECURE": "false"},
        ):
            with self.assertRaises(RuntimeError):
                validate_runtime_config()


class FakeCursor:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class FakeOrderConnection:
    def __init__(self, previous_status):
        self.previous_status = previous_status
        self.status = previous_status
        self.delivery_code = "SHIP-123"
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
            self.delivery_code = params[1]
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


class FakeManyCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class FakeDeliveryConnection:
    def __init__(self, created_ids):
        self.created_ids = created_ids
        self.query = ""
        self.params = ()
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=()):
        self.queries.append(query)
        if query.startswith("DELETE FROM python_auth_sessions"):
            return SimpleNamespace(rowcount=2)
        if query.startswith("DELETE FROM python_auth_attempts"):
            return SimpleNamespace(rowcount=3)
        self.query = query
        self.params = params
        return FakeManyCursor([{"id": item} for item in self.created_ids])


class FakeReportConnection:
    def __init__(self):
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=()):
        self.queries.append((query, params))
        if "AS average_order_value" in query:
            return FakeCursor({
                "customer_count": 4,
                "order_count": 3,
                "order_value": Decimal("1250.50"),
                "average_order_value": Decimal("416.83"),
                "overdue_count": 1,
                "delivered_count": 1,
            })
        if "to_char(month_start" in query:
            return FakeCursor(rows=[{
                "month": "2026-04",
                "order_value": Decimal("1250.50"),
                "order_count": 3,
            }])
        if "SELECT status, count(*) AS order_count" in query:
            return FakeCursor(rows=[{"status": "delivered", "order_count": 1}])
        if "WITH order_activity AS" in query:
            return FakeCursor(rows=[{
                "id": uuid4(),
                "name": "Ada",
                "total_purchase": Decimal("12000"),
                "activity_count": 3,
                "last_activity": datetime.now(timezone.utc),
                "segment": "vip",
            }])
        if "WITH activity AS" in query:
            return FakeCursor(rows=[
                {"segment": "vip", "customer_count": 1},
                {"segment": "active", "customer_count": 1},
                {"segment": "at_risk", "customer_count": 1},
                {"segment": "new", "customer_count": 1},
            ])
        if "FROM order_delivery_alerts" in query:
            return FakeCursor(rows=[{
                "id": uuid4(),
                "message": "Demo alert",
                "estimatedDelivery": date.today(),
                "createdAt": datetime.now(timezone.utc),
                "customerName": "Ada",
                "itemName": "Test item",
            }])
        raise AssertionError(f"Unexpected report query: {query}")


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
    def call_update(self, previous_status, next_status, delivery_code=None):
        connection = FakeOrderConnection(previous_status)
        body = {"status": next_status}
        if delivery_code is not None:
            body["deliveryCode"] = delivery_code
        with patch("services.orders.database_url", return_value="postgresql://test"), patch(
            "db.psycopg.connect", return_value=connection
        ):
            result = asyncio.run(
                update_order(
                    str(connection.order_id),
                    json_request(body),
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

    def test_blank_delivery_code_preserves_existing_value(self):
        _, connection = self.call_update("order_received", "preparing", "")
        self.assertIsNone(connection.delivery_code)


class DeliveryAlertTests(unittest.TestCase):
    def test_delay_template_apologizes_and_promises_one_to_three_business_days(self):
        message = delivery_delay_message("Ada")
        self.assertIn("Sayın Ada", message)
        self.assertIn("Yaşanan gecikme için özür dileriz.", message)
        self.assertIn("1-3 iş günü içinde teslim edilecektir.", message)

    def test_daily_job_uses_idempotent_demo_alert_insert(self):
        connection = FakeDeliveryConnection(["new-alert"])
        with patch("services.alerts.database_url", return_value="postgresql://test"), patch(
            "db.psycopg.connect", return_value=connection
        ):
            result = daily_delivery_check(None)

        self.assertEqual(result, {"created": 1, "simulation": True, "expiredSessionsDeleted": 2, "authAttemptsDeleted": 3})
        self.assertIn("ON CONFLICT (order_id, estimated_delivery) DO NOTHING", connection.query)
        self.assertIn("o.estimated_delivery < CURRENT_DATE", connection.query)
        self.assertIn("o.status <> 'delivered'", connection.query)
        self.assertIn("'demo'", connection.query)
        self.assertIn("Yaşanan gecikme için özür dileriz.", connection.params)
        self.assertIn("Siparişiniz 1-3 iş günü içinde teslim edilecektir.", connection.params)


class ReportTests(unittest.TestCase):
    def test_reports_aggregate_values_and_apply_consistent_vip_rules(self):
        connection = FakeReportConnection()
        with patch("services.reports.database_url", return_value="postgresql://test"), patch(
            "db.psycopg.connect", return_value=connection
        ):
            result = get_reports("authenticated-user")

        self.assertEqual(result["overview"]["orderCount"], 3)
        self.assertEqual(result["overview"]["orderValue"], 1250.5)
        self.assertEqual(result["overview"]["deliveryRate"], 33.3)
        self.assertEqual(result["customerSegments"]["vip"], 1)
        self.assertEqual(result["customerSegments"]["at_risk"], 1)
        self.assertEqual(result["topCustomers"][0]["segment"], "vip")
        self.assertEqual(result["deliveryAlerts"][0]["customerName"], "Ada")

        segment_queries = [
            query for query, _ in connection.queries
            if "total_purchase >= 10000" in query
        ]
        self.assertEqual(len(segment_queries), 2)
        for query in segment_queries:
            self.assertIn("> 0", query)
            self.assertIn("now() - interval '90 days'", query)
        self.assertTrue(all("authenticated-user" in params for _, params in connection.queries))


if __name__ == "__main__":
    unittest.main()
