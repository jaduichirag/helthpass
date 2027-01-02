"""CareMyBit API — application entrypoint.

Run locally:
    uvicorn app.main:app --reload
Interactive docs:  http://localhost:8000/api/docs  (disabled when ENV=production)
"""
from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import idempotency, ratelimit
from .config import settings
from .database import SessionLocal, init_db
from .features import match_feature
from .models import FeatureToggle
from .security import decode_token
from .fhir import outcome
from .routers import (
    account,
    imports,
    logs,
    selfreports,
    insurance,
    family_care,
    beds,
    admin,
    api_keys,
    auth,
    billing,
    care_access,
    certificates,
    clinical,
    display,
    imaging,
    tv,
    mydata,
    citizens,
    consent,
    documents,
    family,
    fhir,
    hospital,
    medical,
    queue,
    setup,
    staff,
    verification,
    visits,
)

app = FastAPI(
    title="CareMyBit API",
    description="CareMyBit — every bit of your health, in one place.",
    version="1.0.0-mvp",
    docs_url="/api/docs" if settings.api_docs_enabled else None,
    redoc_url="/api/redoc" if settings.api_docs_enabled else None,
    openapi_url="/api/openapi.json" if settings.api_docs_enabled else None,
)



MAX_BODY_BYTES = 16 * 1024 * 1024  # a 10 MB file is ~13.4 MB once base64-encoded in FHIR JSON

_SECURITY_HEADERS = {
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "cross-origin",
}
# The API serves JSON and files only: nothing it returns may run scripts or be framed.
_API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


# Defined first, so it runs innermost: rate limits and size caps still apply to replays.
app.middleware("http")(idempotency.guard)


@app.middleware("http")
async def security_guard(request: Request, call_next):
    """Body-size cap, a per-IP ceiling for the whole API, and security headers."""
    path = request.url.path
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        return JSONResponse({"detail": "Request is too large"}, status_code=413)
    if (path.startswith("/api/") or path.startswith("/fhir/")) and request.method != "OPTIONS":
        if not ratelimit.allow_global(request):
            return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429,
                                headers={"Retry-After": "60"})
    try:
        response = await call_next(request)
    except Exception:
        # Answer with a normal JSON error (inside the CORS layer, so the browser can read
        # it) instead of a bare crash, which browsers report as "can't reach the server".
        import traceback
        traceback.print_exc()
        response = JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=500)
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if not path.startswith(("/api/docs", "/api/redoc")):
        response.headers.setdefault("Content-Security-Policy", _API_CSP)
    if path.startswith(("/api/v1/", "/fhir/")):
        # Health data must not sit in browser or proxy caches.
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
    if "server" in response.headers:
        del response.headers["server"]
    return response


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


# Added last so it is the outermost layer: even 413/429/403 answers from the
# guards above carry CORS headers and reach the browser as readable errors.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Prefer", "If-Match", "If-None-Exist",
                   "Idempotency-Key", "X-Offline-At", "X-Screen-Key"],
    max_age=600,
    # Lets the frontend (on another domain in production) read download filenames.
    expose_headers=["Content-Disposition", "Idempotent-Replay"],
)


_FHIR_CODES = {400: "invalid", 401: "login", 403: "forbidden", 404: "not-found", 409: "conflict",
               410: "deleted", 413: "too-costly", 422: "invalid", 429: "throttled"}


@app.exception_handler(StarletteHTTPException)
async def _http_errors(request: Request, exc: StarletteHTTPException):
    """FHIR clients get OperationOutcome resources; everything else keeps {"detail": ...}."""
    if request.url.path.startswith("/fhir/"):
        code = getattr(exc, "issue_code", None) or _FHIR_CODES.get(exc.status_code, "processing")
        return JSONResponse(outcome(str(exc.detail), code), status_code=exc.status_code,
                            media_type="application/fhir+json", headers=getattr(exc, "headers", None))
    if getattr(exc, "code", None) == "take_over":   # the page shows "This is my new number"
        return JSONResponse({"detail": exc.detail, "code": "take_over"}, status_code=exc.status_code)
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


async def _privacy_jobs() -> None:
    """Erase accounts whose 30-day deletion grace period is over (now, then every hour)."""
    import asyncio
    import logging
    from . import privacy
    from .database import SessionLocal
    while True:
        try:
            with SessionLocal() as db:
                n = privacy.purge_due(db)
                if n:
                    logging.getLogger("caremybit.privacy").info("Erased %d account(s)", n)
        except Exception:
            logging.getLogger("caremybit.privacy").exception("Account erasure job failed")
        await asyncio.sleep(3600)


@app.on_event("startup")
async def _start_privacy_jobs() -> None:
    import asyncio
    app.state.privacy_job = asyncio.get_running_loop().create_task(_privacy_jobs())


@app.on_event("shutdown")
async def _stop_privacy_jobs() -> None:
    t = getattr(app.state, "privacy_job", None)
    if t:
        t.cancel()


@app.get("/", tags=["health"])
def root():
    return {"service": "CareMyBit API", "version": app.version}


@app.get("/api/v1/health", tags=["health"])
def health():
    """Called when the app opens (to wake a sleeping server early) and every 10 minutes by a
    scheduled job (to keep it awake). A tiny query keeps the database connection warm too."""
    db_ok = True
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {"status": "ok", "db": db_ok}


@app.get("/api/v1/config", tags=["health"])
def public_config():
    """Non-secret flags the frontend needs (e.g. whether to show the demo OTP hint)."""
    return {"demo_otp": settings.demo_otp, "environment": "production" if settings.is_production else "development",
            "privacy_contact": settings.PRIVACY_CONTACT_EMAIL}


for r in (auth, citizens, medical, certificates, consent, verification,
          api_keys, staff, queue, clinical, beds, hospital, admin, documents, visits, family_care, family, care_access, fhir):
    app.include_router(r.router)
app.include_router(queue.citizen_router)
app.include_router(display.admin_router)
app.include_router(display.public_router)
app.include_router(imaging.router)
app.include_router(tv.public_router)
app.include_router(tv.admin_router)
app.include_router(mydata.router)
app.include_router(mydata.hospital_router)
app.include_router(setup.router)
app.include_router(setup.brand_router)
app.include_router(billing.router)
app.include_router(billing.citizen_router)
app.include_router(account.router)
app.include_router(insurance.citizen_router)
app.include_router(insurance.hospital_router)
app.include_router(insurance.insurer_router)
app.include_router(insurance.reply_router)
app.include_router(imports.router)
app.include_router(logs.router)
app.include_router(selfreports.router)
app.include_router(selfreports.hospital_router)
