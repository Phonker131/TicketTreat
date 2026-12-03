"""Read-only Stripe financial statement: no keys, DB or live transactions."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from demo_stripe_reconciliation import (fetch_balance_statement,
                                        fetch_payout_statement, payout_totals,
                                        normalize_balance_transaction,
                                        statement_totals, MAX_PAGES)
from demo_stripe_sandbox import StripeSandboxError


ACCOUNT = "acct_sellerTest0123456789"
START = datetime(2026, 11, 1, tzinfo=timezone.utc)
END = datetime(2026, 12, 1, tzinfo=timezone.utc)


def stripe_row(n=1, *, category="charge", amount=12900, fee=365, live=False):
    return {"id": "txn_test_%08d" % n, "object":"balance_transaction", "reporting_category": category,
            "amount": amount, "fee": fee, "net": amount-fee,
            "currency": "czk", "created": int(START.timestamp())+60,
            "source": "ch_test_1234567", "livemode": live}


class StripeReconciliationTests(TestCase):
    def test_payout_status_verified_in_same_seller_and_mode(self):
        payout = {"id": "po_test_1234567", "amount": 8500, "currency": "czk",
                  "created": int(START.timestamp())+45, "status": "paid", "livemode": False}
        with patch("demo_stripe_reconciliation._request", return_value={
                "data": [payout], "has_more": False}) as get, \
             patch("demo_stripe_reconciliation.mode", return_value="test"):
            rows, complete = fetch_payout_statement(ACCOUNT, START, END)
            self.assertTrue(complete)
            self.assertEqual(payout_totals(rows, "CZK")["payout_stripe_paid_minor"], 8500)
            self.assertEqual(get.call_args.kwargs["account"], ACCOUNT)
            self.assertIn("/v1/payouts?", get.call_args.args[1])
        with patch("demo_stripe_reconciliation._request", return_value={
                "data": [payout | {"livemode": True}], "has_more": False}), \
             patch("demo_stripe_reconciliation.mode", return_value="test"):
            with self.assertRaises(StripeSandboxError):
                fetch_payout_statement(ACCOUNT, START, END)

    def test_provider_amount_net_and_mode_are_independently_validated(self):
        normalized = normalize_balance_transaction(stripe_row(), live=False)
        self.assertEqual(normalized["net_minor"], 12535)
        official_shape = stripe_row()
        del official_shape["livemode"]
        self.assertEqual(normalize_balance_transaction(official_shape,live=False)["net_minor"],12535)
        for wrong in ({"amount": True}, {"net": 1}, {"currency": "usd"},
                      {"livemode": True}, {"object":"charge"}, {"source": "=HYPERLINK()"},
                      {"created": "2026"}, {"reporting_category": "<script>"}):
            with self.subTest(wrong=wrong), self.assertRaises(StripeSandboxError):
                normalize_balance_transaction({**stripe_row(), **wrong}, live=False)

    def test_account_header_and_bounded_pagination(self):
        pages = [{"has_more": True, "data": [stripe_row(1)]},
                 {"has_more": False, "data": [stripe_row(2)]}]
        with patch("demo_stripe_reconciliation._request", side_effect=pages) as fetch, \
             patch("demo_stripe_reconciliation.mode", return_value="test"):
            rows, complete = fetch_balance_statement(ACCOUNT, START, END)
        self.assertTrue(complete)
        self.assertEqual(len(rows), 2)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(fetch.call_args_list[0].kwargs["account"], ACCOUNT)
        self.assertIn("starting_after=txn_test_00000001", fetch.call_args_list[1].args[1])

    def test_duplicate_and_wrong_scope_fail_closed(self):
        with patch("demo_stripe_reconciliation._request", return_value={
                 "has_more": True, "data": [stripe_row(1)]}), \
             patch("demo_stripe_reconciliation.mode", return_value="test"):
            with self.assertRaises(StripeSandboxError):
                fetch_balance_statement(ACCOUNT, START, END)
        for account, start, end in (("acct_bad/../../", START, END),
                                    (ACCOUNT, START, START),
                                    (ACCOUNT, START, END + timedelta(days=50))):
            with self.subTest(account=account), self.assertRaises(StripeSandboxError):
                fetch_balance_statement(account, start, end)

    def test_page_limit_returns_explicit_partial_state(self):
        pages = [{"has_more": True, "data": [stripe_row(i)]}
                 for i in range(MAX_PAGES)]
        with patch("demo_stripe_reconciliation._request", side_effect=pages), \
             patch("demo_stripe_reconciliation.mode", return_value="test"):
            rows, complete = fetch_balance_statement(ACCOUNT, START, END)
        self.assertFalse(complete)
        self.assertEqual(len(rows), MAX_PAGES)

    def test_accounting_distinguishes_cash_outflows_and_processing_fees(self):
        rows = [normalize_balance_transaction(stripe_row(), live=False),
                normalize_balance_transaction(stripe_row(2, category="refund", amount=-2000, fee=0), live=False),
                normalize_balance_transaction(stripe_row(3, category="payout", amount=-10000, fee=0), live=False),
                normalize_balance_transaction(stripe_row(4, category="stripe_fee", amount=-100, fee=0), live=False)]
        result = statement_totals(rows, "CZK")
        self.assertEqual(result["provider_charge_minor"], 12900)
        self.assertEqual(result["provider_refund_minor"], 2000)
        self.assertEqual(result["provider_fee_minor"], 465)
        self.assertEqual(result["provider_payout_outflow_minor"], 10000)
        self.assertEqual(result["provider_balance_net_minor"], 12900-365-2000-10000-100)
