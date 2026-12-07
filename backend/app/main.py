"""HealthPass API — application entrypoint.

Run locally:
    uvicorn app.main:app --reload
Interactive docs:  http://localhost:8000/api/docs
"""
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .database import SessionLocal, init_db
from .features import match_feature
from .models import FeatureToggle
from .security import decode_token
from .routers import (
    admin,
    auth,
    certificates,
    citizens,
    consent,
    documents,
    family,
    hospital,
    medical,
    verification,
    visits,
)

app = FastAPI(
    title="HealthPass API",
    description="One Person. One Medical Identity. — Phase-1 MVP backend.",
    version="1.0.0-mvp",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lets the frontend (on another domain in production) read download filenames.
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def feature_toggle_guard(request: Request, call_next):
    """Enforce admin-controlled feature toggles. Admin role always bypasses."""
    path = request.url.path
    if path.startswith("/api/v1/"):
        auth = request.headers.get("authorization", "")
        role = None
        if auth.startswith("Bearer "):
            payload = decode_token(auth[7:])
            if payload:
                role = payload.get("role")
        if role and role != "admin":
            key = match_feature(request.method, path, role)
            if key:
                db = SessionLocal()
                try:
                    ft = db.get(FeatureToggle, key)
                    if ft is not None and not ft.enabled:
                        return JSONResponse(
                            status_code=403,
                            content={"detail": "This feature has been disabled by the administrator."},
                        )
                finally:
                    db.close()
    return await call_next(request)


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/", tags=["health"])
def root():
    return {"service": "HealthPass API", "version": app.version, "docs": "/api/docs"}


@app.get("/api/v1/health", tags=["health"])
def health():
    return {"status": "ok"}


for r in (auth, citizens, medical, certificates, consent, verification,
          hospital, admin, documents, visits, family):
    app.include_router(r.router)
