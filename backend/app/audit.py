"""Audit trail for every state-changing action.

A könyvelési rendszerben nem elég, hogy „valami történt”: vissza kell tudni
keresni, ki, mikor, melyik ügyfél/számla kapcsán módosított. Az írás
szándékosan hibátűrő: egy audit-hiba soha nem buktathat el egy üzleti műveletet,
de a hívást minden fontos helyen el kell helyezni.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    *,
    action: str,
    actor: Optional[str] = None,
    object_type: Optional[str] = None,
    object_id: Optional[str] = None,
    detail: Optional[dict[str, Any]] = None,
    ip: Optional[str] = None,
) -> None:
    """Egy audit sor írása; hiba esetén csendben továbbmegy."""
    try:
        row = AuditLog(
            action=action[:64],
            actor=(actor or "system")[:255],
            object_type=(object_type or "")[:64] or None,
            object_id=str(object_id)[:64] if object_id is not None else None,
            detail=json.dumps(detail, ensure_ascii=False, default=str) if detail else None,
            ip=(ip or "")[:64] or None,
        )
        db.add(row)
        db.commit()
    except Exception:  # noqa: BLE001 - az audit nem állíthatja meg az üzleti folyamatot
        try:
            db.rollback()
        except Exception:
            pass
