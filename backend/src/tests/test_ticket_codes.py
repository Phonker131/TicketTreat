"""Printed check-in codes cannot be guessed from sequential ticket IDs."""
import re
import secrets
import unittest

from demo_ticket_codes import normalized_printed_code, printed_ticket_code


class TicketCodeTests(unittest.TestCase):
    def test_code_is_fixed_length_and_unrelated_to_ticket_id(self):
        code = printed_ticket_code(secrets.token_urlsafe(32))
        self.assertRegex(code, r"^TT-[A-F0-9]{10}$")
        self.assertNotRegex(code, r"CRD-\d+")

    def test_rescanning_reissued_qr_changes_printed_code(self):
        first = printed_ticket_code(secrets.token_urlsafe(32))
        second = printed_ticket_code(secrets.token_urlsafe(32))
        self.assertNotEqual(first, second)

    def test_manual_typing_normalization(self):
        self.assertEqual(normalized_printed_code("tt-ab12cd34ef"), "TT-AB12CD34EF")
        self.assertEqual(normalized_printed_code("tt ab12cd34ef"), "TT-AB12CD34EF")
        self.assertEqual(normalized_printed_code("TT-ABO2CD34EF"), "TT-AB02CD34EF")
        self.assertIsNone(normalized_printed_code("CRD-000123"))
        self.assertIsNone(normalized_printed_code("TT-WRONGCODE"))
