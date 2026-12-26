from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    app_name: str = "CAVT AI Documentation Officer API"
    cors_allowed_origins: list[str] = Field(default_factory=list)
    demo_mode: bool = False
    answer_mode: str = "extractive"
    gemini_enabled: bool = False
    gemini_requests_per_minute: int = Field(default=10, ge=1, le=10)
    embedding_mode: str = "disabled"
    abstention_min_rrf_score: float = 0.016
    ingestion_mode: str = "mock"
    ocr_provider: str = "tesseract"
    azure_document_intelligence_endpoint: str | None = None
    azure_document_intelligence_key: SecretStr | None = None
    demo_password: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    document_fixture_root: Path = BACKEND_DIR / "fixtures"
    database_url: SecretStr | None = None
    jwt_secret_key: SecretStr | None = None
    access_token_expire_minutes: int = Field(default=30, gt=0)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()


def require_demo_password() -> str:
    if settings.demo_password is None:
        raise RuntimeError(
            "DEMO_PASSWORD must be set in the private environment file."
        )
    value = settings.demo_password.get_secret_value()
    if not value:
        raise RuntimeError("DEMO_PASSWORD must not be empty.")
    return value
