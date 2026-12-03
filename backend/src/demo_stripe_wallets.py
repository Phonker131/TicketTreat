"""Read-only, seller-scoped domain eligibility check. Never registers domains."""
import re
from demo_stripe_provider import _request, mode
from demo_stripe_sandbox import StripeSandboxError


def wallet_domain_status(account: str, domain: str) -> dict:
    if (not isinstance(account,str) or not re.fullmatch(r"acct_[A-Za-z0-9]{8,64}",account)
            or not isinstance(domain,str) or len(domain)>253
            or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",domain)):
        raise StripeSandboxError("stripe_wallet_scope_invalid")
    current=mode()
    if current not in {"test","live"}:
        raise StripeSandboxError("stripe_checkout_disabled")
    if current=="live" and domain!="tickettreat.eu":
        raise StripeSandboxError("stripe_wallet_scope_invalid")
    if current=="live":
        import os
        if account!=os.getenv("STRIPE_PILOT_CONNECTED_ACCOUNT"):
            raise StripeSandboxError("stripe_wallet_scope_invalid")
    page=_request("GET","/v1/payment_method_domains",account=account,
                  params={"domain_name":domain,"limit":100})
    data=page.get("data")
    if page.get("object")!="list" or page.get("has_more") is not False or not isinstance(data,list) or len(data)>1:
        raise StripeSandboxError("stripe_wallet_domain_response_invalid")
    result={"registered":False,"enabled":False,"apple_pay":False,"google_pay":False}
    if not data:
        return result
    row=data[0]
    if (not isinstance(row,dict) or row.get("object")!="payment_method_domain"
            or row.get("domain_name")!=domain or row.get("livemode") is not (current=="live")
            or type(row.get("enabled")) is not bool):
        raise StripeSandboxError("stripe_wallet_domain_response_invalid")
    result.update(registered=True,enabled=row["enabled"])
    for key in ("apple_pay","google_pay"):
        status=row.get(key)
        if not isinstance(status,dict) or status.get("status") not in {"active","inactive"}:
            raise StripeSandboxError("stripe_wallet_domain_response_invalid")
        result[key]=row["enabled"] and status["status"]=="active"
    return result
