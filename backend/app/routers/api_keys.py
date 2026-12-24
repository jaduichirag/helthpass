"""Hospital integration API keys (hospital admin only).

A hospital's own software (HIS / EMR / lab system) authenticates to the FHIR API
with one of these keys. The key is shown exactly once; only its hash is kept.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import CurrentUser, get_current_hospital, require_roles, write_audit
from ..hospital_setup import needs_feature
from ..models import Hospital, HospitalApiKey

router = APIRouter(prefix="/api/v1/hospitals/api-keys", tags=["integration"], dependencies=[Depends(needs_feature("api"))])

KEY_PREFIX = "hp_live_"
VALID_SCOPES = ("read", "write")


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _out(k: HospitalApiKey) -> dict:
    return {
        "id": k.id, "name": k.name, "key_prefix": k.key_prefix, "scopes": k.scopes.split(),
        "created_date": k.created_date, "last_used": k.last_used, "revoked_date": k.revoked_date,
        "active": k.revoked_date is None,
    }


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str] = ["read", "write"]


@router.get("")
def list_keys(
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
):
    keys = (db.query(HospitalApiKey).filter(HospitalApiKey.hospital_id == hospital.id)
            .order_by(HospitalApiKey.created_date.desc()).all())
    return [_out(k) for k in keys]


@router.post("")
def create_key(
    body: ApiKeyCreate,
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    if hospital.status != "approved":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "API keys are available once the hospital is approved")
    scopes = sorted(set(body.scopes))
    if not scopes or any(s not in VALID_SCOPES for s in scopes):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "scopes must be 'read' and/or 'write'")
    active = db.query(HospitalApiKey).filter(HospitalApiKey.hospital_id == hospital.id,
                                             HospitalApiKey.revoked_date.is_(None)).count()
    if active >= 10:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "At most 10 active keys; revoke one first")
    raw = KEY_PREFIX + secrets.token_urlsafe(32)
    key = HospitalApiKey(hospital_id=hospital.id, name=body.name.strip(), key_prefix=raw[:14],
                         key_hash=hash_key(raw), scopes=" ".join(scopes), created_by_user_id=current.id)
    db.add(key)
    db.commit()
    db.refresh(key)
    write_audit(db, user_id=current.id, role=current.role, action="api_key.created", request=request)
    return {**_out(key), "key": raw}


@router.delete("/{key_id}")
def revoke_key(
    key_id: str,
    current: CurrentUser = Depends(require_roles("hospital_admin")),
    hospital: Hospital = Depends(get_current_hospital),
    db: Session = Depends(get_db),
    request: Request = None,
):
    key = db.get(HospitalApiKey, key_id)
    if not key or key.hospital_id != hospital.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Key not found")
    if key.revoked_date is None:
        key.revoked_date = datetime.now(timezone.utc)
        db.commit()
        write_audit(db, user_id=current.id, role=current.role, action="api_key.revoked", request=request)
    return _out(key)
