"""Offline regression tests; never call Resend or use real recipients."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("privacy_reminder", Path(__file__).with_name("privacy_inbox_reminder.py"))
reminder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reminder)
INBOX = "10000000-0000-0000-0000-000000000001"
TEST = "10000000-0000-0000-0000-000000000002"
REAL = "10000000-0000-0000-0000-000000000003"
ENV = {"PRIVACY_INBOX_ID": INBOX, "PRIVACY_TEST_THREAD_IDS": TEST, "PRIVACY_INBOX_READ_KEY": "fake-read",
       "PRIVACY_REMINDER_SEND_KEY": "fake-send", "PRIVACY_REMINDER_TO": "controller@example.invalid"}


class ReminderTests(unittest.TestCase):
    def execute(self, pages, env=None, check=False):
        calls = []
        pages = iter(pages)
        def fake(method, path, key, payload=None, idempotency=None):
            calls.append((method, path, key, payload, idempotency))
            if method == "GET":
                return next(pages)
            return {"id": "synthetic"}
        result = reminder.run(env or ENV, check, fake, day="2026-12-02")
        return result, calls

    def test_open_read_thread_still_requires_reminder(self):
        result, calls = self.execute([{"data": [{"id": REAL, "folder": "inbox", "read": True,
                                                "subject": "SENSITIVE", "from": "PRIVATE"}], "has_more": False}])
        self.assertTrue(result)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][3]["to"], ["controller@example.invalid"])
        self.assertEqual(calls[1][4], "tt-privacy-inbox-daily-2026-12-02")
        self.assertNotIn("SENSITIVE", str(calls[1]))
        self.assertNotIn("PRIVATE", str(calls[1]))
        self.assertEqual(calls[0][2], "fake-read")
        self.assertEqual(calls[1][2], "fake-send")

    def test_excluded_and_closed_never_send(self):
        result, calls = self.execute([{"data": [{"id": TEST, "folder": "inbox"},
                                                {"id": REAL, "folder": "archive"}], "has_more": False}])
        self.assertFalse(result)
        self.assertEqual(len(calls), 1)

    def test_pagination(self):
        result, calls = self.execute([{"data": [{"id": TEST, "folder": "inbox"}], "has_more": True},
                                      {"data": [{"id": REAL, "folder": "inbox"}], "has_more": False}])
        self.assertTrue(result)
        self.assertIn("after=" + TEST, calls[1][1])
        self.assertEqual(len(calls), 3)

    def test_preflight_never_sends(self):
        result, calls = self.execute([{"data": [{"id": REAL, "folder": "inbox"}], "has_more": False}], check=True)
        self.assertTrue(result)
        self.assertEqual(len(calls), 1)

    def test_invalid_multi_recipient_fails_before_read(self):
        with self.assertRaises(reminder.ReminderError):
            self.execute([], {**ENV, "PRIVACY_REMINDER_TO": "a@example.invalid,b@example.invalid"})

    def test_bad_provider_response_fails_closed(self):
        with self.assertRaises(reminder.ReminderError):
            self.execute([{"data": [], "has_more": True}])

    def test_no_open_threads(self):
        result, calls = self.execute([{"data": [], "has_more": False}])
        self.assertFalse(result)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
