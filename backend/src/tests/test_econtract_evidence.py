import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from demo_econtracts import active_release, approved_identity, canonical, digest, evidence_valid, bound_evidence, DECLARATION, seal_for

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
                              pdf_bytes=b"%PDF-fixture",pdf_sha256=digest(b"%PDF-fixture"),
                              acceptance_id=1,owner_account_id=1,approval_id=2,version="v",seal_key_id="ci")
        with patch.dict(os.environ, {"TT_ECONTRACT_EVIDENCE_KEYS_JSON":'{"ci":"'+"a"*64+'"}'}):
            row.seal_hmac=seal_for(row)
            self.assertTrue(evidence_valid(row))
            self.assertFalse(bound_evidence(row,None,None,None,None))
            row.pdf_bytes=b"%PDF-different"
            self.assertFalse(evidence_valid(row))
            row.pdf_sha256=digest(row.pdf_bytes)
            self.assertFalse(evidence_valid(row))


    def test_operator_identity_change_blocks_new_signing(self):
        from demo_econtracts import operator_matches
        identity = {"operator_name": "Test operator", "operator_ico": "12345679", "operator_address": "Test address"}
        env = {"TT_ECONTRACT_OPERATOR_NAME": identity["operator_name"],
               "TT_ECONTRACT_OPERATOR_ICO": identity["operator_ico"],
               "TT_ECONTRACT_OPERATOR_ADDRESS": identity["operator_address"]}
        with patch.dict(os.environ, env, clear=True):
            self.assertTrue(operator_matches(identity))
            os.environ["TT_ECONTRACT_OPERATOR_ICO"] = "00000000"
            self.assertFalse(operator_matches(identity))

    def test_encrypted_contract_archive_roundtrip_and_wrong_recipient(self):
        import base64
        import hashlib
        import json
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from demo_econtract_archive import encrypt_record
        private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        public = private.public_key()
        pem = public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        fingerprint = hashlib.sha256(der).hexdigest()
        body = canonical({"synthetic": "test only"})
        pdf = b"%PDF-fixture"
        row = SimpleNamespace(id=1, acceptance_id=1, owner_account_id=1, approval_id=2,
                              version="v", evidence_json=body, evidence_sha256=digest(body),
                              pdf_bytes=pdf, pdf_sha256=digest(pdf), seal_key_id="ci")
        with patch.dict(os.environ, {"TT_ECONTRACT_EVIDENCE_KEYS_JSON":'{"ci":"'+"a"*64+'"}'}):
            row.seal_hmac = seal_for(row)
            with self.assertRaises(ValueError):
                encrypt_record(row, pem, "0"*64)
            envelope = json.loads(encrypt_record(row, pem, fingerprint))
            key = private.decrypt(base64.b64decode(envelope["wrapped_key"]),
                                  padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
            restored = json.loads(AESGCM(key).decrypt(base64.b64decode(envelope["nonce"]),
                                  base64.b64decode(envelope["ciphertext"]), envelope["header"].encode("utf-8")))
            self.assertEqual(restored["evidence_json"], body)
            self.assertEqual(base64.b64decode(restored["pdf_base64"]), pdf)
            self.assertEqual(restored["seal_hmac"], row.seal_hmac)
            row.pdf_bytes = b"%PDF-modified"
            with self.assertRaises(ValueError):
                encrypt_record(row, pem, fingerprint)
