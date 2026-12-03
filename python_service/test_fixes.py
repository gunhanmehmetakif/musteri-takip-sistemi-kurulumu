import asyncio
import tempfile
import unittest
from contextlib import nullcontext
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from starlette.requests import Request

import db
from main import http_error_response, unexpected_error_response
from routers.customers import customer_delete_form
from services.alerts import create_delivery_alerts
from services.customers import get_customers_page_data
from security import protect_browser_requests
from validation import clamp_page


def request(path, method="GET", accept="text/html", body=b""):
    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    headers = [(b"accept", accept.encode())]
    if method == "POST":
        headers.append((b"content-type", b"application/x-www-form-urlencoded"))
    return Request({
        "type": "http", "method": method, "path": path, "headers": headers,
        "query_string": b"", "server": ("test", 80), "client": ("test", 1),
        "scheme": "http", "http_version": "1.1",
    }, receive)


class FixTests(unittest.TestCase):
    def test_delete_form_requires_server_confirmation(self):
        customer_id = "123"
        with patch("routers.customers.get_python_session", return_value={"id": "user"}), patch(
            "routers.customers.customer_services.delete_customer"
        ) as delete:
            response = asyncio.run(customer_delete_form(request(
                f"/customers/{customer_id}/delete", "POST", body=b"_csrf=token"
            ), customer_id))
        delete.assert_not_called()
        self.assertEqual(response.status_code, 303)
        self.assertIn("error=", response.headers["location"])

    def test_page_bounds(self):
        self.assertEqual(clamp_page("bad", 132), (1, 3))
        self.assertEqual(clamp_page("-2", 132), (1, 3))
        self.assertEqual(clamp_page("999", 132), (3, 3))
        self.assertEqual(clamp_page("2", 0), (1, 1))

    def test_customer_page_uses_filtered_count_and_bounded_offset(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.execute.side_effect = [
            SimpleNamespace(fetchone=lambda: {"total": 132}),
            SimpleNamespace(fetchall=lambda: []),
            SimpleNamespace(fetchone=lambda: {"total": 200, "value": 0, "sms_count": 0}),
        ]
        with patch("services.customers.database_url", return_value="test"), patch(
            "services.customers.connect", return_value=connection
        ):
            result = get_customers_page_data("user", "Ada", "vip", "name", "asc", "999")
        self.assertEqual((result["page"], result["page_count"]), (3, 3))
        count_call, list_call, _ = connection.execute.call_args_list
        self.assertIn("count(*)", count_call.args[0])
        self.assertEqual(tuple(count_call.args[1]), list_call.args[1][:-2])
        self.assertIn("LIMIT %s OFFSET %s", list_call.args[0])
        self.assertEqual(list_call.args[1][-2:], (50, 100))

    def test_error_format_and_internal_details(self):
        html = asyncio.run(http_error_response(request("/missing"), HTTPException(404, "Bulunamadı.")))
        api = asyncio.run(http_error_response(request("/api/missing"), HTTPException(404, "Bulunamadı.")))
        hidden = asyncio.run(unexpected_error_response(request("/broken"), RuntimeError("secret detail")))
        explicit_500 = asyncio.run(http_error_response(request("/broken"), HTTPException(500, "secret detail")))
        self.assertEqual(html.status_code, 404)
        self.assertIn(b"text/html", html.headers["content-type"].encode())
        self.assertIn("Bulunamadı", html.body.decode())
        self.assertEqual(api.headers["content-type"], "application/json")
        self.assertEqual(json.loads(api.body), {"error": "Bulunamadı."})
        self.assertNotIn("secret detail", hidden.body.decode())
        self.assertNotIn("secret detail", explicit_500.body.decode())

    def test_middleware_403_respects_html_and_api(self):
        async def next_response(_):
            raise AssertionError("Request should be rejected")

        html = asyncio.run(protect_browser_requests(
            request("/customers/create", "POST"), next_response
        ))
        api = asyncio.run(protect_browser_requests(
            request("/api/customers", "POST"), next_response
        ))
        self.assertEqual(html.status_code, 403)
        self.assertIn("text/html", html.headers["content-type"])
        self.assertEqual(api.headers["content-type"], "application/json")

    def test_cron_cleanup_counts(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.execute.side_effect = [
            SimpleNamespace(fetchall=lambda: [{"id": 1}]),
            SimpleNamespace(rowcount=2),
            SimpleNamespace(rowcount=3),
        ]
        with patch("services.alerts.database_url", return_value="test"), patch(
            "services.alerts.connect", return_value=connection
        ):
            result = create_delivery_alerts()
        self.assertEqual(result["expiredSessionsDeleted"], 2)
        self.assertEqual(result["authAttemptsDeleted"], 3)
        self.assertEqual(result["created"], 1)
        self.assertTrue(result["simulation"])

    def test_migration_executes_whole_file(self):
        with tempfile.TemporaryDirectory() as directory:
            migration = Path(directory) / "001_test.sql"
            migration.write_text("SELECT 1; SELECT 2;", encoding="utf-8")
            connection = MagicMock()
            connection.__enter__.return_value = connection
            connection.transaction.return_value = nullcontext()
            with patch("db.__file__", str(Path(directory) / "db.py")), patch(
                "db.database_url", return_value="test"
            ), patch("db.connect", return_value=connection), patch(
                "pathlib.Path.glob", return_value=[migration]
            ):
                db.apply_migrations()
            self.assertEqual(connection.execute.call_count, 2)
            self.assertEqual(connection.execute.call_args.args, ("SELECT 1; SELECT 2;",))


if __name__ == "__main__":
    unittest.main()
