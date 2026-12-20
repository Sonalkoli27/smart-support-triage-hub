import json
import unittest
import os
import tempfile
from unittest.mock import patch

import requests

from app import create_app
from app.services.ai_service import (
    DEFAULT_GEMINI_MODEL,
    FALLBACK,
    _parse_triage,
    triage_inquiry,
)
from app.services.database import (
    DatabaseError,
    create_inquiry,
    get_inquiries,
    update_inquiry_status,
)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE_URL": "postgresql://test",
                "GEMINI_API_KEY": "",
            }
        )
        self.client = self.app.test_client()

    @patch("app.routes.api.create_inquiry")
    def test_submit_with_phone_saves_fallback_when_ai_key_missing(self, create):
        create.return_value = {"id": "test-id", "status": "New", **FALLBACK}
        response = self.client.post(
            "/api/inquiries",
            json={"name": "Alex", "phone": "555-0100", "message": "Need help"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["data"]["category"], "Needs Manual Review")
        create.assert_called_once()

    def test_rejects_empty_or_contactless_inquiry(self):
        self.assertEqual(self.client.post("/api/inquiries", json={}).status_code, 400)
        self.assertEqual(
            self.client.post(
                "/api/inquiries",
                json={"name": "Alex", "message": "Hello"},
            ).status_code,
            400,
        )

    @patch("app.routes.api.create_inquiry")
    def test_submit_with_email_only(self, create):
        create.return_value = {"id": "test-id", "status": "New", **FALLBACK}
        response = self.client.post(
            "/api/inquiries",
            json={"name": "Alex", "email": "alex@example.com", "message": "Hello"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(create.call_args.args[1]["phone"])

    def test_rejects_invalid_email(self):
        response = self.client.post(
            "/api/inquiries",
            json={"name": "Alex", "email": "not-an-email", "message": "Hello"},
        )
        self.assertEqual(response.status_code, 400)

    def test_rejects_invalid_phone_and_name(self):
        invalid_phone = self.client.post(
            "/api/inquiries",
            json={"name": "Alex Morgan", "phone": "call-me", "message": "Hello there"},
        )
        invalid_name = self.client.post(
            "/api/inquiries",
            json={"name": "A1ex", "email": "alex@example.com", "message": "Hello there"},
        )
        self.assertEqual(invalid_phone.status_code, 400)
        self.assertEqual(invalid_name.status_code, 400)

    def test_rejects_too_short_message(self):
        response = self.client.post(
            "/api/inquiries",
            json={"name": "Alex", "email": "alex@example.com", "message": "Hi"},
        )
        self.assertEqual(response.status_code, 400)

    def test_customer_and_dashboard_pages_render(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

    @patch("app.routes.api.update_inquiry_status")
    def test_rejects_invalid_status(self, update):
        response = self.client.patch(
            "/api/inquiries/00000000-0000-0000-0000-000000000001",
            json={"status": "Archived"},
        )
        self.assertEqual(response.status_code, 400)
        update.assert_not_called()

    def test_rejects_non_string_status(self):
        response = self.client.patch(
            "/api/inquiries/00000000-0000-0000-0000-000000000001",
            json={"status": ["Reviewed"]},
        )
        self.assertEqual(response.status_code, 400)

    def test_parses_fenced_json_and_rejects_invalid_values(self):
        response = (
            'The structured result is:\n```json\n{"category":"Appointment",'
            '"urgency":"High","summary":"Booking request.",'
            '"suggested_reply":"We can help."}\n```\n'
        )
        self.assertEqual(_parse_triage(response)["category"], "Appointment")
        with self.assertRaises((ValueError, TypeError)):
            _parse_triage('{"category":"Other","urgency":"High"}')

    def test_rejects_invalid_triage_fields(self):
        valid = {
            "category": "Support",
            "urgency": "Medium",
            "summary": "The customer needs account help.",
            "suggested_reply": "We can help with that.",
        }
        for field, value in (
            ("category", "Other"),
            ("urgency", "Critical"),
            ("summary", " "),
            ("suggested_reply", None),
        ):
            with self.subTest(field=field):
                result = {**valid, field: value}
                with self.assertRaises(ValueError):
                    _parse_triage(json.dumps(result))

    @patch("app.services.ai_service.requests.post")
    def test_valid_gemini_json_is_returned(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": (
                                    '```json\n{"category":"Billing","urgency":"High",'
                                    '"summary":"The customer was charged twice.",'
                                    '"suggested_reply":"We will review the duplicate '
                                    'charge promptly."}\n```'
                                )
                            }
                        ]
                    }
                }
            ]
        }

        with self.assertLogs("app.services.ai_service", level="INFO") as logged:
            triage = triage_inquiry("I was charged twice.", "test-key")

        self.assertEqual(triage["category"], "Billing")
        self.assertEqual(triage["urgency"], "High")
        self.assertEqual(triage["summary"], "The customer was charged twice.")
        self.assertEqual(
            triage["suggested_reply"], "We will review the duplicate charge promptly."
        )
        self.assertIn(DEFAULT_GEMINI_MODEL.split(",")[0], post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["timeout"], (5, 20))
        self.assertIn(
            "responseSchema",
            post.call_args.kwargs["json"]["generationConfig"],
        )
        self.assertEqual(
            post.call_args.kwargs["json"]["generationConfig"]["responseMimeType"],
            "application/json",
        )
        self.assertNotIn("test-key", "\n".join(logged.output))
        self.assertNotIn("test-key", post.call_args.args[0])

    @patch("app.routes.api.get_inquiries", side_effect=DatabaseError("unexpected"))
    def test_database_failure_does_not_expose_internal_error(self, _get):
        response = self.client.get("/api/inquiries")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("unexpected", response.get_data(as_text=True))

    @patch("app.services.ai_service.requests.post", side_effect=requests.Timeout())
    def test_ai_network_failure_uses_safe_fallback(self, _post):
        self.assertEqual(triage_inquiry("Need help", "test-key"), FALLBACK)

    @patch("app.services.ai_service.requests.post")
    def test_malformed_ai_json_uses_safe_fallback(self, post):
        response = post.return_value
        response.status_code = 200
        response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "not-json"}]}}]
        }
        self.assertEqual(triage_inquiry("Need help", "test-key"), FALLBACK)

    @patch("app.services.ai_service.requests.post")
    def test_invalid_gemini_http_json_uses_safe_fallback(self, post):
        post.return_value.status_code = 200
        post.return_value.json.side_effect = requests.exceptions.JSONDecodeError(
            "invalid response", "", 0
        )
        self.assertEqual(triage_inquiry("Need help", "test-key"), FALLBACK)

    @patch("app.services.ai_service.requests.post")
    def test_rate_limit_uses_safe_fallback(self, post):
        post.return_value.status_code = 429
        http_response = requests.Response()
        http_response.status_code = 429
        post.return_value.raise_for_status.side_effect = requests.HTTPError(
            response=http_response
        )
        self.assertEqual(triage_inquiry("Need help", "test-key"), FALLBACK)


def _gemini_ok(text):
    class Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    return Resp()


def _http_error(status):
    class Resp:
        status_code = status

        def raise_for_status(self):
            r = requests.Response()
            r.status_code = status
            raise requests.HTTPError(response=r)

    return Resp()


GOOD_JSON = (
    '{"category":"Sales","urgency":"Low","summary":"Wants pricing.",'
    '"suggested_reply":"Happy to share pricing."}'
)


class ProviderFallbackTests(unittest.TestCase):
    @patch("app.services.ai_service.requests.post")
    def test_second_gemini_model_used_when_first_fails(self, post):
        post.side_effect = [_http_error(404), _gemini_ok(GOOD_JSON)]
        triage = triage_inquiry("Pricing?", "k", "model-a,model-b")
        self.assertEqual(triage["category"], "Sales")
        self.assertIn("model-b", post.call_args.args[0])

    @patch("app.services.ai_service.requests.post")
    def test_groq_used_when_gemini_rate_limited(self, post):
        class Groq:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"choices": [{"message": {"content": GOOD_JSON}}]}

        post.side_effect = [_http_error(429), Groq()]
        triage = triage_inquiry("Pricing?", "k", "only-model", groq_api_key="g")
        self.assertEqual(triage["urgency"], "Low")
        self.assertIn("groq", post.call_args.args[0])

    @patch("app.services.ai_service.requests.post")
    def test_everything_failing_returns_fallback(self, post):
        post.side_effect = [_http_error(500), requests.Timeout()]
        self.assertEqual(triage_inquiry("Hi there", "k", "m", groq_api_key="g"), FALLBACK)


class SQLitePersistenceTests(unittest.TestCase):
    @patch("app.services.ai_service.requests.post")
    def test_valid_gemini_triage_is_persisted_without_fallback(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": (
                                    '{"category":"Support","urgency":"High",'
                                    '"summary":"The customer cannot access their account.",'
                                    '"suggested_reply":"We will help restore your access."}'
                                )
                            }
                        ]
                    }
                }
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(
                os.environ,
                {
                    "SQLITE_PATH": os.path.join(directory, "ai.sqlite3"),
                    "RENDER_SERVICE_ID": "",
                },
            ):
                app = create_app(
                    {
                        "TESTING": True,
                        "DATABASE_URL": None,
                        "GEMINI_API_KEY": "test-key",
                    }
                )
                response = app.test_client().post(
                    "/api/inquiries",
                    json={
                        "name": "Jamie Park",
                        "email": "jamie@example.com",
                        "message": "I cannot log into my account.",
                    },
                )
                self.assertEqual(response.status_code, 201)
                inquiry_id = response.get_json()["data"]["id"]
                saved = get_inquiries(None, {})[0]
                self.assertEqual(saved["id"], inquiry_id)
                self.assertEqual(saved["category"], "Support")
                self.assertEqual(saved["urgency"], "High")
                self.assertEqual(
                    saved["summary"], "The customer cannot access their account."
                )
                self.assertEqual(
                    saved["suggested_reply"], "We will help restore your access."
                )

    def test_inquiry_persists_and_status_can_be_updated(self):
        with tempfile.TemporaryDirectory() as directory:
            database_file = os.path.join(directory, "inquiries.sqlite3")
            with patch.dict(
                os.environ,
                {"SQLITE_PATH": database_file, "RENDER_SERVICE_ID": ""},
            ):
                saved = create_inquiry(
                    None,
                    {
                        "name": "Jordan Lee",
                        "email": "jordan@example.com",
                        "phone": None,
                        "message": "Please help with my booking.",
                    },
                    FALLBACK,
                )
                self.assertEqual(saved["status"], "New")
                self.assertEqual(len(get_inquiries(None, {})), 1)

                updated = update_inquiry_status(None, saved["id"], "Reviewed")
                self.assertEqual(updated["status"], "Reviewed")
                self.assertEqual(
                    get_inquiries(None, {"status": "Reviewed"})[0]["id"],
                    saved["id"],
                )

    @patch("app.routes.api.triage_inquiry", return_value=FALLBACK)
    def test_api_submission_persists_and_status_changes(self, _triage):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(
                os.environ,
                {
                    "SQLITE_PATH": os.path.join(directory, "api.sqlite3"),
                    "RENDER_SERVICE_ID": "",
                },
            ):
                app = create_app(
                    {"TESTING": True, "DATABASE_URL": None, "GEMINI_API_KEY": ""}
                )
                client = app.test_client()
                submitted = client.post(
                    "/api/inquiries",
                    json={
                        "name": "Jamie Park",
                        "phone": "+1 (555) 123-4567",
                        "message": "I need help with an upcoming booking.",
                    },
                )
                self.assertEqual(submitted.status_code, 201)
                inquiry_id = submitted.get_json()["data"]["id"]
                self.assertEqual(client.get("/api/inquiries").get_json()["data"][0]["id"], inquiry_id)

                changed = client.patch(
                    f"/api/inquiries/{inquiry_id}", json={"status": "Reviewed"}
                )
                self.assertEqual(changed.status_code, 200)
                self.assertEqual(
                    client.get(f"/api/inquiries/{inquiry_id}").get_json()["data"]["status"],
                    "Reviewed",
                )


if __name__ == "__main__":
    unittest.main()
