from types import SimpleNamespace
from demo_econtracts import active_release, approved_identity, canonical, digest

def test_release_is_fail_closed(monkeypatch):
    cs = SimpleNamespace(version="v", body="č", sha256=digest("č"))
    en = SimpleNamespace(version="v", body="e", sha256=digest("e"))
    for name in ("TT_ECONTRACT_SIGNING_ENABLED", "TT_ECONTRACT_APPROVED_VERSION", "TT_ECONTRACT_CS_SHA256", "TT_ECONTRACT_EN_SHA256"):
        monkeypatch.delenv(name, raising=False)
    assert not active_release(cs, en)
    monkeypatch.setenv("TT_ECONTRACT_SIGNING_ENABLED", "YES")
    monkeypatch.setenv("TT_ECONTRACT_APPROVED_VERSION", "v")
    monkeypatch.setenv("TT_ECONTRACT_CS_SHA256", cs.sha256)
    monkeypatch.setenv("TT_ECONTRACT_EN_SHA256", en.sha256)
    assert active_release(cs, en)
    en.body = "tampered"
    assert not active_release(cs, en)

def test_identity_rejects_missing_approval():
    assert approved_identity(None, None, None, None, None) is None

def test_canonical_unicode():
    assert canonical({"b":1,"a":"č"}) == '{"a":"č","b":1}'
