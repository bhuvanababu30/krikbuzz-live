"""All settings come from environment variables or backend/.env."""
from pathlib import Path
from typing import Optional

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

# Values that have been published in this repository and must never be used.
PUBLISHED_SECRETS = {
    "dev-only-change-this-secret-before-deployment",
    "replace-with-a-long-random-value",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Required: there is deliberately no default.
    jwt_secret_key: SecretStr
    access_token_expire_minutes: int = Field(default=60 * 24, gt=0)

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'krikbuzz.db').as_posix()}"

    # Comma-separated list of frontend addresses.
    cors_origins: str = "http://localhost:5173"

    # The always-running demo match. Off is useful for tests.
    simulator_enabled: bool = True
    demo_interval_seconds: float = Field(default=2.0, ge=0.2, le=3)
    demo_overs: int = Field(default=20, ge=1, le=50)

    # Optional. Without a key, chat uses only the built-in word filter.
    anthropic_api_key: Optional[SecretStr] = None
    ai_moderation_model: str = "claude-haiku-5-5"
    ai_moderation_timeout_seconds: float = Field(default=4.0, gt=0, le=15)

    # Only used by create_admin.py.
    admin_email: Optional[str] = None
    admin_password: Optional[SecretStr] = None

    @field_validator("jwt_secret_key")
    @classmethod
    def secret_must_be_strong(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if secret in PUBLISHED_SECRETS:
            raise ValueError("this is a published example value")
        if len(secret) < 32:
            raise ValueError("must be at least 32 characters")
        return value

    @property
    def ai_api_key(self) -> Optional[str]:
        """The key, or None if it is missing or left blank."""
        if self.anthropic_api_key is None:
            return None
        return self.anthropic_api_key.get_secret_value().strip() or None

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        # Report names and reasons only, never the values themselves.
        problems = "\n".join(
            f"  - {str(item['loc'][0]).upper()}: {item['msg']}"
            for item in error.errors()
        )
        raise SystemExit(
            f"Invalid configuration:\n{problems}\n"
            "Copy backend/.env.example to backend/.env and fill it in. "
            "Generate a secret with:\n"
            '  python -c "import secrets; print(secrets.token_urlsafe(48))"'
        ) from None


settings = load_settings()
