import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from api import app
from review_assistant.hosted import Budget


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.dict(os.environ, RENDER="true", GROQ_API_KEY="fake"))
        self.enterContext(patch("api.limits", {"/review/ai": Budget(3)}))
        self.enterContext(patch("review_assistant.hosted.daily", Budget(1)))
        self.post = self.enterContext(patch("review_assistant.hosted.httpx.post"))
        self.payload = {"code": "print(1)", "allow_cloud": True}

    def review(self):
        return self.client.post("/review/ai", json=self.payload)

    def test_no_key(self):
        del os.environ["GROQ_API_KEY"]
        self.assertEqual(self.client.get("/config").json(), {"provider": "disabled"})
        self.assertEqual(self.review().status_code, 503)
        self.post.assert_not_called()

    def test_consent(self):
        del self.payload["allow_cloud"]
        self.assertEqual(self.review().status_code, 403)
        self.post.assert_not_called()

    def test_size(self):
        self.payload["code"] = "é" * 2049
        self.assertEqual(self.review().status_code, 413)
        self.post.assert_not_called()

    def test_budget(self):
        self.post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        self.assertEqual(self.review().json(), {"ai_review": "ok"})
        self.assertEqual(self.review().status_code, 429)
        self.post.assert_called_once()

    def test_timeout(self):
        self.post.side_effect = httpx.TimeoutException("private data")
        response = self.review()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private data", response.text)

    def test_minute_limit(self):
        with patch("review_assistant.hosted.monotonic", return_value=10) as clock:
            for _ in range(3):
                self.client.post("/review/ai", json={})
            self.assertEqual(self.review().headers["retry-after"], "60")
            clock.return_value = 71
            self.assertEqual(self.client.post("/review/ai", json={}).status_code, 422)
