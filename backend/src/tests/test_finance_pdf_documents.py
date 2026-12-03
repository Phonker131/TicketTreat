"""Offline finance PDF snapshot, idempotency and integrity guarantees."""
from __future__ import annotations

import hashlib
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy import BigInteger, Column, Integer, MetaData, Table, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from db.base import Base
from demo_accounts import WebAccount
from demo_stripe_payments import StripeCheckoutAttempt
from demo_finance import (FinanceDocument, FinanceDocumentPayload,
                          OrganizerFinanceProfile)
from demo_finance_documents import (record_transaction_document,
                                    render_evidence_pdf, store_document,
                                    verified_document_bytes)


@compiles(BigInteger, "sqlite")
def _sqlite_bigint_as_integer(element, compiler, **kw):
    return "INTEGER"


class FinancialPdfTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine, tables=[
            WebAccount.__table__, OrganizerFinanceProfile.__table__,
            FinanceDocument.__table__, FinanceDocumentPayload.__table__,
        ])
        # Empty checkout table for legacy sandbox PDF tests. Separate metadata
        # avoids importing/starting the application merely to resolve FKs.
        fixture_meta = MetaData()
        for name in ("events","demo_guests","demo_web_accounts"):
            Table(name,fixture_meta,Column("id",Integer,primary_key=True))
        StripeCheckoutAttempt.__table__.to_metadata(fixture_meta).create(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        with self.sessions.begin() as db:
            db.add(WebAccount(id=17, first_name="Seller", last_name="PDF",
                              guest_id=777, password_hash="placeholder"))
            db.add(OrganizerFinanceProfile(owner_account_id=17,
                legal_name="Příliš žluťoučký s.r.o.", ico="00177041",
                vat_status="non_payer", verified_at=datetime.now(timezone.utc)))

    def tearDown(self):
        self.engine.dispose()

    def test_verified_event_pdf_is_immutable_and_idempotent(self):
        now = datetime.now(timezone.utc)
        with self.sessions.begin() as db:
            one = record_transaction_document(
                db, owner=17, kind="payment_confirmation", source_key="a"*32,
                attempt_id="a"*32, event_title="Koncert v Ostravě",
                amount_minor=12345, currency="CZK", occurred_at=now, test_mode=True)
            assert one is not None
            original_id, filename = one.id, one.document_number
        with self.sessions.begin() as db:
            repeated = record_transaction_document(
                db, owner=17, kind="payment_confirmation", source_key="a"*32,
                attempt_id="a"*32, event_title="Changed event later",
                amount_minor=12345, currency="CZK", occurred_at=now, test_mode=True)
            self.assertEqual(repeated.id, original_id)
            self.assertEqual(db.query(FinanceDocumentPayload).count(), 1)
            self.assertEqual(repeated.document_number, filename)
            payload = db.get(FinanceDocumentPayload, repeated.id)
            self.assertIn("Koncert v Ostravě", payload.snapshot_json)
            self.assertNotIn("Changed event", payload.snapshot_json)
            pdf = verified_document_bytes(db, repeated)
            self.assertTrue(pdf.startswith(b"%PDF-"))
            self.assertEqual(hashlib.sha256(pdf).hexdigest(), repeated.sha256)
            payload.pdf_bytes = pdf+b"tampering"
            with self.assertRaises(ValueError):
                verified_document_bytes(db, repeated)
            db.rollback()

    def test_missing_issuer_blocks_receipt_without_inventing_tax(self):
        with self.sessions.begin() as db:
            profile = db.get(OrganizerFinanceProfile, 17)
            profile.verified_at = None
        with self.sessions.begin() as db:
            self.assertIsNone(record_transaction_document(
                db, owner=17, kind="payment_confirmation", source_key="b"*32,
                attempt_id="b"*32, event_title="No legal identity",
                amount_minor=800, currency="CZK", occurred_at=datetime.now(timezone.utc),
                test_mode=True))
            self.assertEqual(db.query(FinanceDocument).count(),0)

    def test_qa_receipt_requires_seller_fields_but_not_local_approval(self):
        with self.sessions.begin() as db:
            db.get(OrganizerFinanceProfile, 17).verified_at=None
        with patch("demo_qa_access.qa_relaxed_auth", return_value=True):
            with self.sessions.begin() as db:
                result=record_transaction_document(
                    db, owner=17, kind="payment_confirmation", source_key="c"*32,
                    attempt_id="c"*32, event_title="QA Concert",
                    amount_minor=800, currency="CZK", occurred_at=datetime.now(timezone.utc),
                    test_mode=True)
                self.assertIsNotNone(result)
                self.assertTrue(verified_document_bytes(db,result).startswith(b"%PDF-"))
                db.get(OrganizerFinanceProfile,17).ico="00000000"
            with self.sessions.begin() as db:
                self.assertIsNone(record_transaction_document(
                    db, owner=17, kind="payment_confirmation", source_key="d"*32,
                    attempt_id="d"*32, event_title="Missing valid seller identity",
                    amount_minor=800, currency="CZK", occurred_at=datetime.now(timezone.utc),
                    test_mode=True))

    def test_monthly_packet_renders_with_unknown_fee_and_no_false_tax(self):
        snapshot = {"seller": {}, "month":"2026-11", "currency":"CZK", "test_mode":False,
                    "totals":{"sales":10000,"refunds":1000,"expenses":3000,
                              "provider_fees":None,"provisional_result":None,"matched":False},
                    "expenses":[{"date":"2026-11-18","category":"marketing",
                                 "reference":"<wrong> & =cmd", "amount_minor":3000}]}
        with self.sessions.begin() as db:
            doc = store_document(db, owner=17, kind="accounting_report",
                                 source_key="monthly:2026-11:CZK:test", snapshot=snapshot)
            pdf = verified_document_bytes(db, doc)
            self.assertGreater(len(pdf), 2000)
            self.assertNotIn(b"<wrong>",pdf)
        self.assertTrue(render_evidence_pdf({**snapshot,"kind":"accounting_report",
                          "number":"TT-ACC-TEST", "issued_at":datetime.now(timezone.utc).isoformat()}).startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
