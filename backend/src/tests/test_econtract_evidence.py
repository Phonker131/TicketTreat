import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from demo_econtracts import active_release, approved_identity, canonical, digest, evidence_valid, bound_evidence, DECLARATION

class ContractEvidenceTests(unittest.TestCase):
    def test_release_is_fail_closed(self):
        cs = SimpleNamespace(version="v", body="č", sha256=digest("č"))
        en = SimpleNamespace(version="v", body="e", sha256=digest("e"))
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(active_release(cs, en))
        with patch.dict(os.environ, {"TT_ECONTRACT_SIGNING_ENABLED":"YES",
            "TT_ECONTRACT_APPROVED_VERSION":"v","TT_ECONTRACT_CS_SHA256":cs.sha256,
            "TT_ECONTRACT_EN_SHA256":en.sha256}):
            self.assertTrue(active_release(cs, en))
            self.assertFalse(active_release(cs, None))
            en.body = "tampered"
            self.assertFalse(active_release(cs, en))

    def test_missing_approval(self):
        self.assertIsNone(approved_identity(None, None, None, None, None))

    def test_canonical_unicode(self):
        self.assertEqual(canonical({"b":1,"a":"č"}), '{"a":"č","b":1}')

    def test_evidence_tamper(self):
        data = canonical({"a":1})
        row = SimpleNamespace(evidence_json=data,evidence_sha256=digest(data),
                              pdf_bytes=b"%PDF-fixture",pdf_sha256=digest(b"%PDF-fixture"))
        self.assertTrue(evidence_valid(row))
        self.assertFalse(bound_evidence(row,None,None,None,None))
        row.pdf_bytes=b"%PDF-different"
        self.assertFalse(evidence_valid(row))
