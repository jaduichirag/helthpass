"""Email: log only with no provider; Brevo or Resend over HTTPS; demo addresses never mailed."""
import json
import urllib.request

from app import services
from app.config import settings


class _Resp:
    status = 201
    def __enter__(self): return self
    def __exit__(self, *a): return False


def _capture(monkeypatch):
    sent = []
    def fake_urlopen(req, timeout=0):
        sent.append((req.full_url, dict(req.header_items()), json.loads(req.data)))
        return _Resp()
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return sent


def test_no_provider_only_logs(monkeypatch):
    monkeypatch.setattr(settings, "BREVO_API_KEY", "")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "")
    sent = _capture(monkeypatch)
    assert services.email.real is False
    assert services.email.send("someone@gmail.com", "Hi", "Body") is False and sent == []


def test_brevo_and_resend(monkeypatch):
    sent = _capture(monkeypatch)
    monkeypatch.setattr(settings, "EMAIL_FROM", "claims@caremybit.in")
    monkeypatch.setattr(settings, "BREVO_API_KEY", "k1")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "")
    assert services.email.provider == "brevo"
    assert services.email.send("tpa@insurer.co.in", "Claim", "Link") is True
    url, headers, body = sent[-1]
    assert url.endswith("/v3/smtp/email") and headers.get("Api-key") == "k1"
    assert body["to"] == [{"email": "tpa@insurer.co.in"}] and body["sender"]["email"] == "claims@caremybit.in"
    monkeypatch.setattr(settings, "BREVO_API_KEY", "")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "k2")
    assert services.email.send("tpa@insurer.co.in", "Claim", "Link") is True
    url, headers, body = sent[-1]
    assert url == "https://api.resend.com/emails" and headers.get("Authorization") == "Bearer k2"
    assert body["from"] == "CareMyBit <claims@caremybit.in>"


def test_demo_addresses_never_mailed(monkeypatch):
    sent = _capture(monkeypatch)
    monkeypatch.setattr(settings, "EMAIL_FROM", "claims@caremybit.in")
    monkeypatch.setattr(settings, "BREVO_API_KEY", "k1")
    for to in ("dr.sharma@cityhospital.in", "claims@arogya-insure.example", "x@acmeinsure.in",
               "suraksha.health@caremybit.in", "not-an-email"):
        assert services.email.send(to, "s", "b") is False
    assert sent == []


def test_provider_error_does_not_raise(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_FROM", "claims@caremybit.in")
    monkeypatch.setattr(settings, "BREVO_API_KEY", "bad")
    def boom(req, timeout=0):
        raise OSError("refused")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert services.email.send("tpa@insurer.co.in", "s", "b") is False


def test_admin_email_status_is_admin_only(client):
    r = client.post("/api/v1/auth/login", json={"identifier": "gov@caremybit.in", "password": "Gov@12345"})
    gov = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/v1/admin/email", headers=gov).status_code == 403
