from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    app_name: str = "CAVT AI Documentation Officer API"
    cors_allowed_origins: list[str] = Field(default_factory=list)
    demo_mode: bool = False
    cavt_dataset: Literal["synthetic", "imported"] = "synthetic"
    imported_data_external_processing_approved: bool = False
    answer_mode: str = "extractive"
    gemini_enabled: bool = False
    gemini_requests_per_minute: int = Field(default=10, ge=1, le=10)
    cross_language_search_enabled: bool = False
    embedding_mode: str = "disabled"
    abstention_min_rrf_score: float = 0.016
    ingestion_mode: str = "mock"
    ocr_provider: str = "tesseract"
    azure_document_intelligence_endpoint: str | None = None
    azure_document_intelligence_key: SecretStr | None = None
    demo_password: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_provider: str = "gemini"
    openai_compatible_api_base: str | None = None
    openai_compatible_api_key: SecretStr | None = None
    openai_compatible_model: str = "local"
    ollama_api_base: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:1.7b"
    document_fixture_root: Path = BACKEND_DIR / "fixtures"
    database_url: SecretStr | None = None
    imported_database_url: SecretStr | None = None
    jwt_secret_key: SecretStr | None = None
    access_token_expire_minutes: int = Field(default=30, gt=0)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def active_database_url(self) -> SecretStr | None:
        if self.cavt_dataset != "imported":
            return self.database_url
        if (
            self.imported_database_url is not None
            and self.imported_database_url.get_secret_value().strip()
        ):
            return self.imported_database_url
        if self.database_url is None:
            return None
        url = make_url(self.database_url.get_secret_value())
        if not url.database:
            raise ValueError("DATABASE_URL must name a database.")
        return SecretStr(
            url.set(database=f"{url.database}_imported").render_as_string(
                hide_password=False
            )
        )

    @property
    def external_processing_allowed(self) -> bool:
        return (
            self.cavt_dataset != "imported"
            or self.imported_data_external_processing_approved
        )

    @property
    def effective_gemini_enabled(self) -> bool:
        return self.gemini_enabled and self.external_processing_allowed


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
