"""Offline only. Run python -m unittest tests.test_stage03_pilot -v."""
import csv
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch, Mock
from urllib.error import HTTPError
from models.stage03_client import ChatClient, masked_chars, valid_key, Reply, NoRedirect
from scripts.run_stage03_pilot import run_batch, FIELDS


class PilotTests(unittest.TestCase):
    def test_mask(self):
        out = io.StringIO()
        with redirect_stdout(out):
            key = masked_chars(iter("ABC\bD\r").__next__, windows=True)
        self.assertEqual(key, "ABD")
        self.assertNotIn("A", out.getvalue())
        self.assertEqual(out.getvalue().count("*"), 4)
        self.assertFalse(valid_key("sk-****"))

    def test_services(self):
        for provider, host in (("kimi", "api.moonshot.cn"), ("deepseek", "api.deepseek.com")):
            client = ChatClient(provider, "fake-test")
            with patch.object(client._client, "open") as op:
                resp = op.return_value.__enter__.return_value
                resp.status = 200
                resp.read.return_value = json.dumps({"choices": [{"message": {"content": "42"}}],
                                                     "usage": {"total_tokens": 19}}).encode()
                reply = client.ask("test")
                self.assertEqual(op.call_args.args[0].host, host)
                self.assertEqual((reply.status, reply.text, reply.total_tokens), ("ok", "42", 19))
        self.assertIsNone(NoRedirect().redirect_request())

    def test_http_error(self):
        client = ChatClient("kimi", "fake-test")
        with patch.object(client._client, "open", side_effect=HTTPError("url", 401, "error", {}, None)):
            self.assertEqual(client.ask("test").http, 401)

    def test_network(self):
        client = ChatClient("deepseek", "fake-test")
        with patch.object(client._client, "open", side_effect=TimeoutError()):
            self.assertEqual(client.ask("test").status, "network_error")

    def test_invalid(self):
        client = ChatClient("kimi", "fake-test")
        with patch.object(client._client, "open") as op:
            resp = op.return_value.__enter__.return_value
            resp.status = 200
            for data, status in [(b'{}', "invalid_response"),
                                 (b'{"choices":[{"message":{"content":""}}]}', "empty"),
                                 (b'{"choices":[{"message":{"content":"4"},"finish_reason":"length"}]}', "truncated")]:
                resp.read.return_value = data
                self.assertEqual(client.ask("test").status, status)

    def test_denominator_and_stop(self):
        client = Mock()
        client.ask.side_effect = [Reply("ok", 200, "PRIVATE_ANSWER"), Reply("http_error", 429)]
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run_batch("deepseek", client, writer, out), (2, 1, 0))
        self.assertEqual(client.ask.call_count, 2)
        self.assertNotIn("PRIVATE_ANSWER", out.getvalue())
        self.assertEqual(list(csv.DictReader(io.StringIO(out.getvalue())))[1]["exact_match"], "")


if __name__ == "__main__":
    unittest.main()
