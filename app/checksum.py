"""Booking checksum recovered from Vinhomes Resident 1.6.0 (Dart AOT).

UtilityRepository.cs sums four integer values across bookingRequests, appends
the app's constant, then returns the SHA-256 digest of the UTF-8 text.
See docs/apk-analysis.md for addresses and an independent captured test vector.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence


_SUFFIX = "tqVtg9GqwUiKbHqkSG4BpMyXPu3BbpUHmzOqgEQa1KYJZ1Ckv8@@@"
_FIELDS = ("utilityId", "placeId", "bookingDate", "timeConstraintId")


def booking_checksum(requests: Sequence[Mapping[str, object]] | None) -> str:
    total = 0
    for request in requests or ():
        for name in _FIELDS:
            value = request.get(name)
            if value is None:
                value = 0
            if type(value) is not int:
                raise ValueError(f"{name} must be an integer or null")
            total += value
    # Dart's int arithmetic on a native target wraps at signed 64 bits.
    total = (total + (1 << 63)) % (1 << 64) - (1 << 63)
    return hashlib.sha256(f"{total}{_SUFFIX}".encode("utf-8")).hexdigest()
