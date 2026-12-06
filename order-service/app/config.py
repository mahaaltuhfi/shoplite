"""Settings for the order service, read from environment variables.

Database (first match wins):
  DB_HOST + DB_NAME + DB_USER + DB_PASSWORD (+ DB_PORT)  -> PostgreSQL. Easiest with
      Kubernetes: host and name in a ConfigMap, password in a Secret.
  DATABASE_URL                                           -> any SQLAlchemy URL.
  neither                                                -> a local SQLite file, so the
      service can run on a laptop without PostgreSQL (development only).
"""
import os
from dataclasses import dataclass, field

from sqlalchemy.engine import URL


def _database_url() -> URL | str:
    if os.getenv("DB_HOST"):
        # URL.create escapes special characters in the password.
        return URL.create(
            "postgresql+psycopg",
            username=os.getenv("DB_USER", "orders"),
            password=os.getenv("DB_PASSWORD"),
            host=os.environ["DB_HOST"],
            port=int(os.getenv("DB_PORT", "5432")),
            database=os.getenv("DB_NAME", "orders"),
        )
    return os.getenv("DATABASE_URL", "sqlite:///./orders.db")


def _env(name: str, default: str) -> str:
    return os.getenv(name, default).strip()


@dataclass(frozen=True)
class Settings:
    database_url: URL | str = field(default_factory=_database_url)
    # Service names and ports agreed with the team; Docker Compose and Kubernetes DNS resolve them.
    user_service_url: str = field(default_factory=lambda: _env("USER_SERVICE_URL", "http://user-service:5001").rstrip("/"))
    product_service_url: str = field(default_factory=lambda: _env("PRODUCT_SERVICE_URL", "http://product-service:5002").rstrip("/"))
    request_timeout: float = field(default_factory=lambda: float(_env("REQUEST_TIMEOUT_SECONDS", "3")))
    # Lower the product stock in the Product service when an order is placed.
    reduce_stock: bool = field(default_factory=lambda: _env("REDUCE_STOCK", "true").lower() in ("1", "true", "yes"))
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO").upper())


settings = Settings()
