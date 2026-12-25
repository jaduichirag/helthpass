"""Hospital setup: templates, features on/off, and what each staff role may do."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import branding, hospital_setup as hs
from ..database import get_db
from ..deps import HOSPITAL_ROLES, CurrentUser, get_current_hospital, require_roles, write_audit
from ..models import Hospital

router = APIRouter(prefix="/api/v1/hospitals/setup", tags=["hospital-setup"])


def _out(hospital: Hospital, role: str) -> dict:
    s = hs.get(hospital)
    return {
        **s,
        "mine": hs.my_perms(hospital, role),
        "brand": {"name": hospital.hospital_name, **branding.brand(hospital)},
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


# ------------------------------------------------------------------ branding
brand_router = APIRouter(prefix="/api/v1/hospitals/branding", tags=["hospital-setup"])


def _brand_out(h: Hospital) -> dict:
    return {"name": h.hospital_name, "address": h.address, "city": h.city, "state": h.state,
            "contact_number": h.contact_number, "email": h.email, "registration": h.registration_number,
            **branding.brand(h)}


class BrandIn(BaseModel):
    color: str | None = Field(default=None, max_length=7)
    tagline: str | None = Field(default=None, max_length=120)
    website: str | None = Field(default=None, max_length=120)
    print_footer: str | None = Field(default=None, max_length=240)
    address: str | None = Field(default=None, max_length=300)
    contact_number: str | None = Field(default=None, max_length=15)


@brand_router.get("", response_model=dict)
def get_brand(current: CurrentUser = Depends(require_roles(*HOSPITAL_ROLES)),
              hospital: Hospital = Depends(get_current_hospital)):
    return _brand_out(hospital)


@brand_router.put("", response_model=dict)
def put_brand(body: BrandIn, request: Request, current: CurrentUser = Depends(require_roles("hospital_admin")),
              hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    hospital.brand_color = branding.clean_color(body.color)
    hospital.tagline = branding.clean_text(body.tagline, 120)
    hospital.website = branding.clean_site(body.website)
    hospital.print_footer = branding.clean_text(body.print_footer, 240)
    if body.address is not None:
        hospital.address = branding.clean_text(body.address, 300)
    if body.contact_number is not None:
        hospital.contact_number = branding.clean_text(body.contact_number, 15)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="hospital.branding_changed", request=request)
    return _brand_out(hospital)


@brand_router.post("/logo", response_model=dict)
async def put_logo(request: Request, file: UploadFile = File(...),
                   current: CurrentUser = Depends(require_roles("hospital_admin")),
                   hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    content = await file.read(branding.MAX_UPLOAD + 1)
    hospital.logo_png = branding.logo_from_upload(content)
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="hospital.logo_changed", request=request)
    return _brand_out(hospital)


@brand_router.delete("/logo", response_model=dict)
def delete_logo(request: Request, current: CurrentUser = Depends(require_roles("hospital_admin")),
                hospital: Hospital = Depends(get_current_hospital), db: Session = Depends(get_db)):
    hospital.logo_png = None
    db.commit()
    write_audit(db, user_id=current.id, role=current.role, action="hospital.logo_removed", request=request)
    return _brand_out(hospital)
