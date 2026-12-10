"""Egyszerű, memóriabeli bejelentkezési korlátozó.

Miért nem valami külső komponens (Redis, slowapi)? Egyetlen backend-példány fut,
a cél pedig kizárólag a jelszó-próbálgatás lassítása. A számláló folyamat-
memóriában él, tehát újraindításnál nullázódik — ez elfogadható kompromisszum,
és a viselkedés dokumentálva van.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

WINDOW_SECONDS = 300          # ennyi idő alatt számoljuk a hibákat
MAX_FAILURES = 5              # ennyi hiba után zárolunk
LOCKOUT_SECONDS = 900         # 15 perc zárolás


@dataclass
class _Bucket:
    failures: list[float] = field(default_factory=list)
    locked_until: float = 0.0


_buckets: dict[str, _Bucket] = {}


def _now() -> float:
    return time.monotonic()


def _bucket(key: str) -> _Bucket:
    bucket = _buckets.get(key)
    if bucket is None:
        bucket = _Bucket()
        _buckets[key] = bucket
    return bucket


def retry_after(key: str) -> int:
    """Hány másodperc múlva próbálkozhat újra; 0, ha nem zárolt."""
    bucket = _bucket(key)
    remaining = bucket.locked_until - _now()
    return int(remaining) if remaining > 0 else 0


def register_failure(key: str) -> None:
    now = _now()
    bucket = _bucket(key)
    bucket.failures = [t for t in bucket.failures if now - t < WINDOW_SECONDS]
    bucket.failures.append(now)
    if len(bucket.failures) >= MAX_FAILURES:
        bucket.locked_until = now + LOCKOUT_SECONDS
        bucket.failures.clear()


def reset(key: str) -> None:
    _buckets.pop(key, None)


def key_for(ip: str | None, email: str | None) -> str:
    return f"{(ip or 'unknown')}|{(email or '').strip().lower()}"
