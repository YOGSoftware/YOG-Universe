import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


def env(name: str, default: str) -> str:
    return os.getenv("YOG_UNIVERSE_" + name, os.getenv("HOWGWARTZ_" + name, default))


def default_database_name() -> str:
    # Existing operator installations keep using their original database.
    return "howgwartz.db" if Path("howgwartz.db").is_file() else "yog-universe.db"


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: env("ENV", "development"))
    database_url: str = field(default_factory=lambda: env("DATABASE_URL", "sqlite:///./" + default_database_name()))
    allowed_origins: str = field(default_factory=lambda: env("ALLOWED_ORIGINS", "http://localhost:3000"))
    trusted_hosts: str = field(default_factory=lambda: env("TRUSTED_HOSTS", "localhost,127.0.0.1,testserver"))
    session_ttl_seconds: int = field(default_factory=lambda: int(env("SESSION_TTL_SECONDS", "86400")))
    allow_self_registration: bool = field(default_factory=lambda: env("ALLOW_SELF_REGISTRATION", "0") == "1")
    auth_login_limit: int = field(default_factory=lambda: int(env("AUTH_LOGIN_LIMIT", "10")))
    auth_register_limit: int = field(default_factory=lambda: int(env("AUTH_REGISTER_LIMIT", "5")))
    auth_window_seconds: int = field(default_factory=lambda: int(env("AUTH_WINDOW_SECONDS", "300")))
    max_body_bytes: int = 524288
    mutation_rate_limit: int = field(default_factory=lambda: int(env("MUTATION_RATE_LIMIT", "120")))
    worker_threads: int = field(default_factory=lambda: int(env("WORKER_THREADS", "8")))
    learning_app_directory: str = field(default_factory=lambda: env(
        "LEARNING_APP_DIRECTORY", str(Path(__file__).resolve().parents[2] / "frontend" / "dist"),
    ))

    @property
    def origins(self) -> list[str]:
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]

    @property
    def hosts(self) -> list[str]:
        return [item.strip() for item in self.trusted_hosts.split(",") if item.strip()]

    def validate(self) -> None:
        if self.env not in {"development", "test", "production"}:
            raise ValueError("YOG_UNIVERSE_ENV must be development, test or production")
        if not 300 <= self.session_ttl_seconds <= 604800:
            raise ValueError("Session lifetime must be 300–604800 seconds")
        if any(value < 1 for value in (self.auth_login_limit, self.auth_register_limit, self.auth_window_seconds)):
            raise ValueError("Authentication rate limits must be positive")
        if not 1 <= self.worker_threads <= 32 or self.mutation_rate_limit < 1:
            raise ValueError("Worker threads must be 1–32 and mutation rate limit positive")
        for origin in self.origins:
            parsed = urlparse(origin)
            if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                raise ValueError("CORS origins must be exact HTTP(S) origins without paths or credentials")
        if not self.hosts or "*" in self.hosts or "*" in self.origins:
            raise ValueError("Explicit trusted hosts and CORS origins are required")
        if self.env == "production":
            if not self.database_url.startswith("postgresql+psycopg://"):
                raise ValueError("Production requires PostgreSQL via psycopg")
            if not self.origins or any(urlparse(o).scheme != "https" for o in self.origins):
                raise ValueError("Production requires explicit HTTPS CORS origins")
            if "testserver" in self.hosts:
                raise ValueError("Production requires explicit YOG_UNIVERSE_TRUSTED_HOSTS")
