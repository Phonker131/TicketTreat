"""Deterministic pure arithmetic for split plans; never initiates a payment."""
from collections.abc import Mapping


def allocate_minor_units(amount: int, shares: Mapping[int, int]) -> dict[int, int]:
    """Allocate an integer amount in basis points, conserving every minor unit.

    Largest-remainder rounding; ties go to the lowest organization account ID.
    Caller must independently authorize and verify the approved split version.
    """
    if type(amount) is not int or amount < 0:
        raise ValueError("Invalid amount")
    if (len(shares) < 2 or len(shares) > 5
            or any(type(k) is not int or k <= 0 or type(v) is not int
                   or not 0 < v <= 10000 for k, v in shares.items())):
        raise ValueError("Invalid shares")
    if sum(shares.values()) != 10000:
        raise ValueError("Shares must total 10000 basis points")
    result = {k: amount * v // 10000 for k, v in shares.items()}
    missing = amount - sum(result.values())
    ranking = sorted(shares, key=lambda k: (-(amount * shares[k] % 10000), k))
    for k in ranking[:missing]:
        result[k] += 1
    return result


def equal_shares(organization_ids: list[int]) -> dict[int, int]:
    """50/50 for two organizers; deterministic equal split for 3–5."""
    ids = sorted(organization_ids)
    if len(ids) != len(set(ids)) or not 2 <= len(ids) <= 5 or any(v <= 0 for v in ids):
        raise ValueError("Invalid organization set")
    base, remainder = divmod(10000, len(ids))
    return {account_id: base + (index < remainder) for index, account_id in enumerate(ids)}


def settlement_preview(*, gross_minor: int, refund_minor: int, fee_minor: int,
                       expense_minor: int, reserve_minor: int,
                       shares: Mapping[int, int], dispute_loss_minor: int = 0) -> dict:
    """Model A preview: beneficiaries fund the same proportional event risk.

    All inputs must refer to the same event, currency and period. Dispute loss
    excludes any amount already refunded; fees exclude amounts in expenses.
    The reserve is withheld liquidity, not an incurred cost. No money moves.
    """
    values = (gross_minor, refund_minor, fee_minor, expense_minor,
              reserve_minor, dispute_loss_minor)
    if any(type(value) is not int or not 0 <= value <= 100_000_000 for value in values):
        raise ValueError("Invalid settlement amount")
    if refund_minor + dispute_loss_minor > gross_minor:
        raise ValueError("Refund and dispute principal exceed gross")
    costs = refund_minor + dispute_loss_minor + fee_minor + expense_minor
    operating_net = gross_minor - costs
    net = operating_net - reserve_minor
    allocations = allocate_minor_units(max(0, net), shares)
    shortfalls = allocate_minor_units(max(0, -net), shares)
    operating_losses = allocate_minor_units(max(0, -operating_net), shares)
    return {
        "gross_minor": gross_minor, "refund_minor": refund_minor,
        "fee_minor": fee_minor, "expense_minor": expense_minor,
        "dispute_loss_minor": dispute_loss_minor, "reserve_minor": reserve_minor,
        "platform_fee_minor": 0, "platform_funding_minor": 0,
        "operating_net_minor": operating_net,
        "distributable_minor": max(0, net), "shortfall_minor": max(0, -net),
        "allocations": allocations,
        "beneficiary_funding_minor": shortfalls,
        "beneficiary_operating_loss_minor": operating_losses,
    }
