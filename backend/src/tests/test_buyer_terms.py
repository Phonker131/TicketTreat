import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from demo_buyer_terms import release, quote, digest, accepted_snapshot, parse_snapshot, copy_text

class BuyerTermsTests(unittest.TestCase):
    def test_release_fails_closed_and_snapshot_is_bound(self):
        env={"TT_BUYER_TERMS_APPROVED":"YES","TT_BUYER_TERMS_DELIVERY_APPROVED":"YES",
             "TT_BUYER_TERMS_EVENT_ID":"1","TT_BUYER_TERMS_VERSION":"ci",
             "TT_BUYER_TERMS_CS_BODY":"Český test","TT_BUYER_TERMS_EN_BODY":"English test",
             "TT_BUYER_TERMS_CS_SHA256":digest("Český test"),"TT_BUYER_TERMS_EN_SHA256":digest("English test")}
        with patch.dict(os.environ,{},clear=True):
            self.assertIsNone(release("live",1))
        with patch.dict(os.environ,env,clear=True):
            self.assertIsNone(release("live",2))
            released=release("live",1)
            self.assertIsNotNone(released)
            self.assertIsNone(release("test",1))
            now=datetime.now(timezone.utc)
            event=SimpleNamespace(id=1,title="Test",location="Test venue")
            offer=quote(released,event,now,{"legal_name":"Test seller"},5000,"CZK")
            row=SimpleNamespace(attempt_id="a"*32,event_id=1,amount_minor=5000,currency="CZK",
                buyer_terms_snapshot_json=accepted_snapshot(offer,"cs","buyer@example.invalid",now))
            self.assertIn("Český test",copy_text(row))
            self.assertIsNotNone(parse_snapshot(row))
            row.amount_minor=100
            self.assertIsNone(parse_snapshot(row))
            os.environ["TT_BUYER_TERMS_CS_BODY"]="tampered"
            self.assertIsNone(release("live",1))
