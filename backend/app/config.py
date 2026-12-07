"""Application configuration loaded from environment / .env file."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    DATABASE_URL: str = "sqlite:///./healthpass.db"

    # Security
    JWT_SECRET: str = "dev-insecure-change-me-please-0123456789abcdef"
    CERT_SIGNING_SECRET: str = "dev-cert-signing-secret-change-me-abcdef0123456789"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    # App
    ENV: str = "development"
    COUNTRY_CODE: str = "IND"
    FILE_STORAGE_DIR: str = "./storage"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Supabase Storage (optional). When SUPABASE_URL and SUPABASE_SERVICE_KEY
    # are set, uploaded files go to this bucket instead of FILE_STORAGE_DIR.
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
    def use_supabase_storage(self) -> bool:
        return bool(self.SUPABASE_URL and self.SUPABASE_SERVICE_KEY)

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
