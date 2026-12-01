"""Pure allocation logic; not wired to checkout or Stripe."""
from collections.abc import Mapping

def allocate_minor_units(amount: int, shares: Mapping[int, int]) -> dict[int, int]:
    """Allocate an integer amount using approved basis-point shares.
    
    Largest remainder rounding, with stable organization ID tie-break.
    Approval and authorization must be enforced by the calling service.
    """
    if type(amount) is not int or amount < 0:
        raise ValueError("Invalid amount")
    if len(shares) < 2 or any(type(k) is not int or k <= 0 or type(v) is not int or not 0 <= v <= 10000 for k, v in shares.items()):
        raise ValueError("Invalid shares")
    if sum(shares.values()) != 10000:
        raise ValueError("Shares must total 10000 basis points")
    result = {k: amount * v // 10000 for k, v in shares.items()}
    remaining = amount - sum(result.values())
    order = sorted(shares, key=lambda k: (-(amount * shares[k] % 10000), k))
    for k in order[:remaining]:
        result[k] += 1
    return result
