import unittest
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

import httpx

from review_assistant import github_review as gh


class ArchiveTests(unittest.TestCase):
    def scan(self, data, status=429):
        request = httpx.Request("GET", "https://api.github.com")
        with patch.object(httpx.Client, "get", return_value=httpx.Response(
                status, request=request)), patch.object(httpx, "stream") as stream:
            stream.return_value.__enter__.return_value.iter_bytes.return_value = [data]
            return gh.review_repository("https://github.com/example/demo")

    def test_select_and_analyze(self):
        data = BytesIO()
        with ZipFile(data, "w") as bundle:
            for i in range(11):
                bundle.writestr(f"demo-main/tests/{i}.py", "pass")
            bundle.writestr("demo-main/app.py", "def add(items=[]): pass")
            bundle.writestr("demo-main/big.py", " " * 65537)
            bundle.writestr("demo-main/broken.py", b"\xff")
        result = self.scan(data.getvalue(), 403)
        self.assertEqual(result["files_scanned"][0], "app.py")
        self.assertEqual(result["findings_count"], 1)
        self.assertEqual(result["files_scanned_count"], 9)
        self.assertEqual(len(result["skipped_files"]), 5)

    def test_oversize(self):
        with patch.object(gh, "MAX_ARCHIVE", 2):
            with self.assertRaisesRegex(gh.GitHubReviewError, "exceeds"):
                self.scan(b"123")

    def test_bad_zip(self):
        with self.assertRaisesRegex(gh.GitHubReviewError, "ZIP"):
            self.scan(b"invalid")

    def test_missing_repository(self):
        with self.assertRaisesRegex(gh.GitHubReviewError, "not found"):
            self.scan(b"", 404)
