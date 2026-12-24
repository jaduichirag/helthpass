"""Hospital setup: templates, features on/off, and what each staff role may do."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import hospital_setup as hs
from ..database import get_db
from ..deps import HOSPITAL_ROLES, CurrentUser, get_current_hospital, require_roles, write_audit
from ..models import Hospital

router = APIRouter(prefix="/api/v1/hospitals/setup", tags=["hospital-setup"])


def _out(hospital: Hospital, role: str) -> dict:
    s = hs.get(hospital)
    return {
        **s,
        "mine": hs.my_perms(hospital, role),
        "catalog": {
            "features": [{"key": k, "label": l, "about": a} for k, l, a in hs.FEATURES],
            "perms": [{"key": k, "label": l, "feature": f} for k, l, f in hs.PERMS],
            "locked": [{"what": w, "who": who} for w, who in hs.LOCKED],
            "templates": [{"key": k, **{x: t[x] for x in ("label", "who", "about", "features", "perms")}}
                          for k, t in hs.TEMPLATES.items()],
        },
    }


@router.get("", response_model=dict)
def get_setup(current: CurrentUser = Depends(require_roles(*HOSPITAL_ROLES)),
              hospital: Hospital = Depends(get_current_hospital)):
    """The hospital's features and permissions, and what the signed-in user may do."""
    return _out(hospital, current.role)


class SetupIn(BaseModel):
    template: str | None = None
    features: dict[str, bool] = {}
    perms: dict[str, list[str]] = {}


@router.put("", response_model=dict)
def put_setup(body: SetupIn, request: Request, current: CurrentUser = Depends(require_roles("hospital_admin")),
              hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    hs.save(hospital, body.template, body.features, body.perms)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="hospital.setup_changed", request=request)
    return _out(hospital, current.role)
