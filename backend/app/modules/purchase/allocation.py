"""Deterministic allocation of a merged order quantity across requests."""

from __future__ import annotations


def proportional_allocations(amount: int, entries: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Split *amount* (fixed-point units) proportionally across capacities.

    The result uses integer units at the part's current quantity scale and sums
    exactly to *amount*.  Largest remainders receive the final units, with the
    selection order as a stable tie-breaker.
    """
    if amount < 0:
        raise ValueError("amount must not be negative")
    capacities = [(key, capacity) for key, capacity in entries if capacity > 0]
    total = sum(capacity for _, capacity in capacities)
    if amount > total:
        raise ValueError("amount exceeds total allocatable capacity")
    if amount == 0:
        return []
    if amount == total:
        return [(key, capacity) for key, capacity in capacities]

    shares: list[list[int]] = []
    remainders: list[tuple[int, int, int]] = []
    allocated = 0
    for index, (_, capacity) in enumerate(capacities):
        numerator = amount * capacity
        share, remainder = divmod(numerator, total)
        shares.append([share, capacity])
        allocated += share
        remainders.append((remainder, index, capacity))
    leftover = amount - allocated
    for _, index, _ in sorted(remainders, key=lambda row: (-row[0], row[1])):
        if leftover <= 0:
            break
        shares[index][0] += 1
        leftover -= 1
    if leftover != 0:
        raise RuntimeError("allocation rounding did not converge")
    return [
        (key, share) for (key, _), (share, _) in zip(capacities, shares, strict=True) if share > 0
    ]
