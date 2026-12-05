"""Offline transport behavior, rate limits and error handling."""

import unittest
from datetime import UTC, datetime, timedelta
from email.message import Message
from email.utils import format_datetime
from http.client import IncompleteRead
from io import BytesIO
from urllib.error import HTTPError, URLError

from qan_tools.core.client import Client
from qan_tools.core.errors import QanError, RetryLaterError


class ClientTests(unittest.TestCase):
    def client(self, effects):
        self.requests, self.sleeps = [], []

        def opener(request, **kwargs):
            self.requests.append((request, kwargs))
            effect = effects.pop(0)
            if isinstance(effect, Exception):
                raise effect
            return BytesIO(effect)

        return Client(opener=opener, sleep=self.sleeps.append)

    def http_error(self, code, retry_after=None):
        headers = Message()
        if retry_after is not None:
            headers["Retry-After"] = retry_after
        return HTTPError("https://example.invalid/", code, "test", headers, None)

    def test_verified_get_path(self):
        self.assertEqual(self.client([b'{"ChainId":"1121"}']).chain_id(), "1121")
        request, options = self.requests[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertTrue(request.full_url.endswith("/chainId/"))
        self.assertEqual(options["timeout"], 20)

    def test_retry_after_seconds(self):
        client = self.client([self.http_error(429, "3"), b'{"BlockNumber":"12"}'])
        self.assertEqual(client.latest_number(), "12")
        self.assertIn(3, self.sleeps)

    def test_retry_after_http_date(self):
        future = format_datetime(datetime.now(UTC) + timedelta(seconds=20), usegmt=True)
        client = self.client([self.http_error(503, future), b'{"ChainId":"1121"}'])
        client.chain_id()
        self.assertTrue(any(10 < value <= 20 for value in self.sleeps))

    def test_long_retry_after_aborts_without_retrying_early(self):
        client = self.client([self.http_error(429, "120")])
        with self.assertRaises(QanError):
            client.chain_id()
        self.assertEqual(len(self.requests), 1)

    def test_permanent_error_is_not_retried(self):
        client = self.client([self.http_error(404)])
        with self.assertRaises(QanError):
            client.chain_id()
        self.assertEqual(len(self.requests), 1)

    def test_transient_errors_have_bounded_retries(self):
        client = self.client([URLError("offline")] * 3)
        with self.assertRaises(QanError):
            client.chain_id()
        self.assertEqual(len(self.requests), 3)

    def test_invalid_and_error_json(self):
        for response in (b"not json", b"[]", b'{"status":500}', b'{"error":"test"}'):
            with self.subTest(response=response), self.assertRaises(QanError):
                self.client([response]).chain_id()

    def test_configuration_validation(self):
        for url in (
            "file:///tmp/test",
            "https://user:pass@example.org",
            "https://example.org/?token=x",
            "https://[",
            "https://example.org:invalid",
            "https://exa mple.org",
        ):
            with self.subTest(url=url), self.assertRaises(QanError):
                Client(url)
        for options in (
            {"timeout": 0},
            {"timeout": float("nan")},
            {"interval": -1},
            {"retries": 20},
        ):
            with self.subTest(options=options), self.assertRaises(QanError):
                Client(**options)

    def test_temporary_null_block_is_retried_within_shared_budget(self):
        client = self.client([b'{"Block":null}', b'{"Block":{"Number":"10"}}'])
        self.assertEqual(client.block(10), {"Number": "10"})
        self.assertEqual(len(self.requests), 2)

    def test_persistent_null_block_is_bounded(self):
        client = self.client([b'{"Block":null}'] * 3)
        with self.assertRaisesRegex(QanError, "unavailable Block"):
            client.block(10)
        self.assertEqual(len(self.requests), 3)

    def test_empty_receipts_are_valid_but_null_receipts_retry(self):
        client = self.client(
            [b'{"TransactionReceipts":null}', b'{"TransactionReceipts":[]}']
        )
        self.assertEqual(client.receipts(10), [])
        self.assertEqual(len(self.requests), 2)

    def test_malformed_block_schema_is_not_retried(self):
        for value in (b'{"Block":[]}', b'{"unrelated":1}'):
            client = self.client([value])
            with self.assertRaises(QanError):
                client.block(10)
            self.assertEqual(len(self.requests), 1)

    def test_truncated_transport_response_is_retried(self):
        client = self.client([IncompleteRead(b"{"), b'{"ChainId":"1121"}'])
        self.assertEqual(client.chain_id(), "1121")

    def test_exhausted_rate_limit_requires_later_collection(self):
        client = self.client([self.http_error(429)] * 3)
        with self.assertRaises(RetryLaterError):
            client.chain_id()
        self.assertEqual(len(self.requests), 3)

    def test_long_service_retry_after_stops_before_next_attempt(self):
        client = self.client([self.http_error(503, "120")])
        with self.assertRaises(RetryLaterError):
            client.chain_id()
        self.assertEqual(len(self.requests), 1)
