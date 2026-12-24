"""Idempotency-Key support for writes (POST/PUT/PATCH/DELETE under /api/v1/).

The first successful answer to a key is stored for a week; the same request sent
again with that key gets the stored answer instead of being applied twice. Keys are
bound to the user and the request, so they can't be used to read another's answer.
Only successes are stored: a failed request can be retried and may then succeed.
"""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta, timezone

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import IntegrityError

from .database import SessionLocal
from .models import IdempotencyRecord
from .security import decode_token

KEY_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
KEEP = timedelta(days=7)
MAX_STORED_BODY = 256 * 1024


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def guard(request: Request, call_next):
    key = request.headers.get("idempotency-key")
    path = request.url.path
    if not key or request.method not in WRITE_METHODS or not path.startswith("/api/v1/"):
        return await call_next(request)
    if not KEY_RE.match(key):
        return JSONResponse({"detail": "Invalid Idempotency-Key"}, status_code=400)
    auth = request.headers.get("authorization", "")
    payload = decode_token(auth[7:]) if auth.startswith("Bearer ") else None
    if not payload or payload.get("type") not in (None, "access"):
        return await call_next(request)  # not logged in: the endpoint answers 401 itself
    uid = str(payload.get("sub"))
    target = path + (f"?{request.url.query}" if request.url.query else "")
    db = SessionLocal()
    try:
        rec = db.get(IdempotencyRecord, key)
        if rec:
            if rec.user_id != uid or rec.method != request.method or rec.path != target[:255]:
                return JSONResponse({"detail": "This request ID was already used for something else"}, status_code=409)
            return Response(rec.body or "", status_code=rec.status_code, media_type="application/json",
                            headers={"Idempotent-Replay": "true"})
    finally:
        db.close()

    response = await call_next(request)
    if not 200 <= response.status_code < 300:
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    if len(body) <= MAX_STORED_BODY:
        db = SessionLocal()
        try:
            db.add(IdempotencyRecord(key=key, user_id=uid, method=request.method, path=target[:255],
                                     status_code=response.status_code, body=body.decode("utf-8", "replace")))
            if random.random() < 0.02:
                db.query(IdempotencyRecord).filter(IdempotencyRecord.created_date < _now() - KEEP).delete()
            db.commit()
        except IntegrityError:
            db.rollback()  # the same key arrived twice at once: the first answer stands
        finally:
            db.close()
    headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
    return Response(body, status_code=response.status_code, headers=headers)
