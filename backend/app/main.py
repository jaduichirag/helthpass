"""HealthPass API — application entrypoint.

Run locally:
    uvicorn app.main:app --reload
Interactive docs:  http://localhost:8000/api/docs  (disabled when ENV=production)
"""
from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import settings
from .database import SessionLocal, init_db
from .features import match_feature
from .models import FeatureToggle
from .security import decode_token
from .fhir import outcome
from .routers import (
    admin,
    api_keys,
    auth,
    care_access,
    certificates,
    citizens,
    consent,
    documents,
    family,
    fhir,
    hospital,
    medical,
    verification,
    visits,
)

app = FastAPI(
    title="HealthPass API",
    description="One Person. One Medical Identity. — Phase-1 MVP backend.",
    version="1.0.0-mvp",
    docs_url="/api/docs" if settings.api_docs_enabled else None,
    redoc_url="/api/redoc" if settings.api_docs_enabled else None,
    openapi_url="/api/openapi.json" if settings.api_docs_enabled else None,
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


_FHIR_CODES = {400: "invalid", 401: "login", 403: "forbidden", 404: "not-found", 409: "conflict",
               410: "deleted", 413: "too-costly", 422: "invalid", 429: "throttled"}


@app.exception_handler(StarletteHTTPException)
async def _http_errors(request: Request, exc: StarletteHTTPException):
    """FHIR clients get OperationOutcome resources; everything else keeps {"detail": ...}."""
    if request.url.path.startswith("/fhir/"):
        code = getattr(exc, "issue_code", None) or _FHIR_CODES.get(exc.status_code, "processing")
        return JSONResponse(outcome(str(exc.detail), code), status_code=exc.status_code,
                            media_type="application/fhir+json", headers=getattr(exc, "headers", None))
    return await http_exception_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def _validation_errors(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/fhir/"):
        msg = "; ".join(f"{'.'.join(str(p) for p in e.get('loc', []))}: {e.get('msg')}" for e in exc.errors())
        return JSONResponse(outcome(msg or "Invalid request"), status_code=400, media_type="application/fhir+json")
    return await request_validation_exception_handler(request, exc)


@app.on_event("startup")
def _startup() -> None:
    if settings.is_production:
        problems = settings.production_problems()
        if problems:
            raise RuntimeError("Refusing to start with ENV=production:\n  - " + "\n  - ".join(problems))
    init_db()


@app.get("/", tags=["health"])
def root():
    return {"service": "HealthPass API", "version": app.version, "docs": "/api/docs"}


@app.get("/api/v1/health", tags=["health"])
def health():
    return {"status": "ok"}


@app.get("/api/v1/config", tags=["health"])
def public_config():
    """Non-secret flags the frontend needs (e.g. whether to show the demo OTP hint)."""
    return {"demo_otp": settings.demo_otp, "environment": "production" if settings.is_production else "development"}


for r in (auth, citizens, medical, certificates, consent, verification,
          api_keys, hospital, admin, documents, visits, family, care_access, fhir):
    app.include_router(r.router)
