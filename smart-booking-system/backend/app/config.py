import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv


BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_ROOT / ".env")


def _database_url() -> str:
    configured_url = os.getenv("DATABASE_URL")
    if configured_url:
        return configured_url

    mysql_user = os.getenv("MYSQL_USER")
    mysql_database = os.getenv("MYSQL_DATABASE")
    if mysql_user and mysql_database:
        user = quote_plus(mysql_user)
        password = quote_plus(os.getenv("MYSQL_PASSWORD", ""))
        database = quote_plus(mysql_database)
        host = os.getenv("MYSQL_HOST", "127.0.0.1")
        port = os.getenv("MYSQL_PORT", "3306")
        return (
            f"mysql+pymysql://{user}:{password}@{host}:{port}/"
            f"{database}?charset=utf8mb4"
        )
    raise ValueError(
        "MySQL is required. Set MYSQL_USER and MYSQL_DATABASE, or provide DATABASE_URL."
    )


@dataclass(frozen=True)
class Settings:
    database_url: str = _database_url()
    api_prefix: str = os.getenv("API_PREFIX", "/api")
    admin_api_key: str = os.getenv("ADMIN_API_KEY", "local-demo-key-change-me")
    auth_token_secret: str = os.getenv("AUTH_TOKEN_SECRET") or secrets.token_urlsafe(32)
    cors_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    )
    phone_country_code: str = os.getenv(
        "PHONE_COUNTRY_CODE", os.getenv("WHATSAPP_COUNTRY_CODE", "963")
    ).lstrip("+")
    no_show_model_min_samples: int = int(
        os.getenv("NO_SHOW_MODEL_MIN_SAMPLES", "30")
    )
    no_show_model_min_class_samples: int = int(
        os.getenv("NO_SHOW_MODEL_MIN_CLASS_SAMPLES", "5")
    )
    demo_data_enabled: bool = os.getenv("SEED_DEMO_DATA", "1") == "1"
    reminder_scan_interval_seconds: int = int(
        os.getenv("REMINDER_SCAN_INTERVAL_SECONDS", "1800")
    )
    reminder_minutes_ahead: int = int(os.getenv("REMINDER_MINUTES_AHEAD", "1440"))

    def __post_init__(self):
        if self.reminder_scan_interval_seconds < 60:
            raise ValueError("REMINDER_SCAN_INTERVAL_SECONDS must be at least 60.")
        if self.reminder_minutes_ahead < 15:
            raise ValueError("REMINDER_MINUTES_AHEAD must be at least 15.")
        if self.no_show_model_min_samples < 2 or self.no_show_model_min_class_samples < 1:
            raise ValueError("No-show training thresholds must be positive.")

settings = Settings()
