import unittest
from unittest.mock import patch
from demo_stripe_wallets import wallet_domain_status
from demo_stripe_sandbox import StripeSandboxError

ACCOUNT="acct_1234567890123456"
DOMAIN="tickettreat.eu"
ROW={"object":"payment_method_domain","domain_name":DOMAIN,"livemode":True,"enabled":True,
     "apple_pay":{"status":"active"},"google_pay":{"status":"active"}}
PAGE={"object":"list","has_more":False,"data":[ROW]}

class WalletDomainTests(unittest.TestCase):
    def test_exact_live_seller_and_domain(self):
        with patch.dict("os.environ",{"STRIPE_PILOT_CONNECTED_ACCOUNT":ACCOUNT}), \
             patch("demo_stripe_wallets.mode",return_value="live"), \
             patch("demo_stripe_wallets._request",return_value=PAGE) as request:
            self.assertEqual(wallet_domain_status(ACCOUNT,DOMAIN),
                             {"registered":True,"enabled":True,"apple_pay":True,"google_pay":True})
            request.assert_called_once_with("GET","/v1/payment_method_domains",account=ACCOUNT,
                                            params={"domain_name":DOMAIN,"limit":100})
            for account,domain in (("acct_other1234567890",DOMAIN),(ACCOUNT,"other.example"),(ACCOUNT,"https://tickettreat.eu")):
                with self.assertRaises(StripeSandboxError):
                    wallet_domain_status(account,domain)
            self.assertEqual(request.call_count,1)
            for changed in ({"livemode":False},{"domain_name":"other.example"},{"apple_pay":{}},{"enabled":"true"}):
                request.return_value=PAGE|{"data":[ROW|changed]}
                with self.assertRaises(StripeSandboxError):
                    wallet_domain_status(ACCOUNT,DOMAIN)
            request.return_value=PAGE|{"data":[]}
            self.assertFalse(wallet_domain_status(ACCOUNT,DOMAIN)["registered"])
            request.return_value=PAGE|{"data":[ROW|{"enabled":False}]}
            self.assertFalse(wallet_domain_status(ACCOUNT,DOMAIN)["apple_pay"])
            request.return_value=PAGE|{"data":[ROW|{"google_pay":{"status":"inactive"}}]}
            self.assertFalse(wallet_domain_status(ACCOUNT,DOMAIN)["google_pay"])
            request.return_value=PAGE|{"has_more":True}
            with self.assertRaises(StripeSandboxError):
                wallet_domain_status(ACCOUNT,DOMAIN)

    def test_test_mode_never_claims_live_eligibility(self):
        with patch("demo_stripe_wallets.mode",return_value="test"), \
             patch("demo_stripe_wallets._request",return_value=PAGE):
            with self.assertRaises(StripeSandboxError):
                wallet_domain_status(ACCOUNT,DOMAIN)
