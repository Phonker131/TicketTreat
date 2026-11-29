"""Non-enumerable, human-readable check-in codes derived from random QR tokens.

The QR bearer credential contains 256 bits of CSPRNG entropy. Hashing it
gives an independent short printed code without a migration or a predictable
database ID. Reissuing a QR invalidates both prior credentials automatically.
"""
from __future__ import annotations

import hashlib
import re


def printed_ticket_code(qr_token: str) -> str:
    if not isinstance(qr_token, str) or not qr_token:
        raise ValueError("missing_ticket_qr_token")
    return "TT-" + hashlib.sha256(qr_token.encode("utf-8")).hexdigest()[:10].upper()


def normalized_printed_code(value: str) -> str | None:
    raw = re.sub(r"[\s-]+", "", value.strip().upper())
    if not raw.startswith("TT"):
        return None
    # The alphabet is hexadecimal. Accept common O/0 and I/1 typing mistakes.
    suffix = raw[2:].replace("O", "0").replace("I", "1")
    return "TT-" + suffix if re.fullmatch(r"[A-F0-9]{10}", suffix) else None
