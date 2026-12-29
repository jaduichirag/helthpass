"""Application configuration loaded from environment / .env file."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    DATABASE_URL: str = "sqlite:///./caremybit.db"

    # Security
    JWT_SECRET: str = "dev-insecure-change-me-please-0123456789abcdef"
    CERT_SIGNING_SECRET: str = "dev-cert-signing-secret-change-me-abcdef0123456789"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    # App
    ENV: str = "development"
    # Shown on the privacy policy and terms as the Grievance Officer contact.
    PRIVACY_CONTACT_EMAIL: str | None = None
    COUNTRY_CODE: str = "IND"
    FILE_STORAGE_DIR: str = "./storage"
    # Scans (DICOM): largest single file, and largest whole upload, in MB.
    # 50 MB is also Supabase Storage's per-file limit on the free plan.
    IMAGING_MAX_FILE_MB: int = 50
    IMAGING_MAX_STUDY_MB: int = 1024
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Supabase Storage (optional). When SUPABASE_URL and SUPABASE_SERVICE_KEY
    # are set, uploaded files go to this bucket instead of FILE_STORAGE_DIR.
    # The web app's address, for links in emails (claims sent to insurers). Default: first CORS origin.
    APP_URL: str = ""
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    SUPABASE_BUCKET: str = "documents"

    @property
    def sqlalchemy_database_url(self) -> str:
        """Accept the plain postgres:// URLs Supabase/Render hand out."""
        url = self.DATABASE_URL
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def app_url(self) -> str:
        return (self.APP_URL or self.CORS_ORIGINS.split(",")[0]).strip().rstrip("/")

    @property
    def use_supabase_storage(self) -> bool:
        return bool(self.SUPABASE_URL and self.SUPABASE_SERVICE_KEY)

    # Email. Set ONE provider key and EMAIL_FROM (an address on a domain or sender
    # you verified with that provider). With neither, emails are only written to the log.
    BREVO_API_KEY: str = ""
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = ""
    EMAIL_FROM_NAME: str = "CareMyBit"

    # Production bootstrap. When SEED_DEMO_DATA is off (the production default),
    # startup creates only this admin account, if no admin exists yet.
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""
    # None = follow ENV (on in development, off in production).
    SEED_DEMO_DATA: bool | None = None
    # Shared password for the demo staff accounts when SEED_DEMO_DATA is on in
    # production (the documented development passwords are never used there).
    DEMO_PASSWORD: str = ""
    # Fixed OTP 123456 until a real SMS gateway is wired into services.otp.
    # None = follow ENV (on in development, off in production).
    DEMO_OTP: bool | None = None
    # Swagger/ReDoc at /api/docs. None = follow ENV.
    ENABLE_API_DOCS: bool | None = None
    # Key for Aadhaar encryption (AES-256-GCM). Required in production; in
    # development it falls back to a key derived from JWT_SECRET.
    AADHAAR_ENCRYPTION_KEY: str = ""
    # Wipes ALL data and uploaded files once per distinct value, then records
    # the value so later restarts do not wipe again. Leave empty normally.
    RESET_ALL_DATA_TOKEN: str = ""

    @property
    def is_production(self) -> bool:
        return self.ENV.lower() == "production"

    @property
    def seed_demo_data(self) -> bool:
        return (not self.is_production) if self.SEED_DEMO_DATA is None else self.SEED_DEMO_DATA

    @property
    def demo_otp(self) -> bool:
        return (not self.is_production) if self.DEMO_OTP is None else self.DEMO_OTP

    @property
    def api_docs_enabled(self) -> bool:
        return (not self.is_production) if self.ENABLE_API_DOCS is None else self.ENABLE_API_DOCS

    def production_problems(self) -> list[str]:
        """Settings that must be fixed before running with ENV=production."""
        problems = []
        defaults = {"JWT_SECRET": "dev-insecure", "CERT_SIGNING_SECRET": "dev-cert-signing"}
        for name, bad_prefix in defaults.items():
            value = getattr(self, name)
            if value.startswith(bad_prefix) or len(value) < 32:
                problems.append(f"{name} must be a random value of at least 32 characters")
        if len(self.AADHAAR_ENCRYPTION_KEY) < 32:
            problems.append("AADHAAR_ENCRYPTION_KEY must be a random value of at least 32 characters")
        if self.DATABASE_URL.startswith("sqlite"):
            problems.append("DATABASE_URL must point at PostgreSQL, not SQLite")
        if not self.use_supabase_storage:
            problems.append("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set (file storage)")
        return problems

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
