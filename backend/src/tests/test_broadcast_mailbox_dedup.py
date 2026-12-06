"""Regression coverage for mailbox-level broadcast deduplication."""
import unittest
from demo_broadcast import _dedupe_email_accounts


class BroadcastMailboxTests(unittest.TestCase):
    def test_normalized_duplicates_use_one_address(self):
        rows = [(1, 10, "Person@example.com"), (2, 20, " person@EXAMPLE.com "),
                (3, 30, "other@example.com"), (4, 40, None)]
        self.assertEqual(_dedupe_email_accounts(rows),
                         [(1, 10, "person@example.com"), (3, 30, "other@example.com")])

    def test_provider_aliases_are_not_guessed(self):
        rows = [(1, 10, "person@example.com"), (2, 20, "person+tag@example.com")]
        self.assertEqual(_dedupe_email_accounts(rows), rows)

    def test_empty_audience(self):
        self.assertEqual(_dedupe_email_accounts([]), [])
