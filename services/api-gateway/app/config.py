from __future__ import annotations

import os
import re
from dataclasses import dataclass, field


def _url(name: str, default: str) -> str:
    return os.getenv(name, default).rstrip("/")


@dataclass
class Settings:
    auth_url: str = field(default_factory=lambda: _url("AUTH_SERVICE_URL", "http://auth-service:8000"))
    customer_url: str = field(default_factory=lambda: _url("CUSTOMER_SERVICE_URL", "http://customer-service:8000"))
    account_url: str = field(default_factory=lambda: _url("ACCOUNT_SERVICE_URL", "http://account-service:8000"))
    transaction_url: str = field(default_factory=lambda: _url("TRANSACTION_SERVICE_URL", "http://transaction-service:8000"))
    notification_url: str = field(default_factory=lambda: _url("NOTIFICATION_SERVICE_URL", "http://notification-service:8000"))
    document_url: str = field(default_factory=lambda: _url("DOCUMENT_SERVICE_URL", "http://document-service:8000"))
    ai_url: str = field(default_factory=lambda: _url("AI_SERVICE_URL", "http://ai-assistant-service:8000"))
    rate_limit_per_minute: int = field(default_factory=lambda: int(os.getenv("GATEWAY_RATE_LIMIT_PER_MINUTE", "120")))
    login_rate_limit_per_minute: int = field(default_factory=lambda: int(os.getenv("LOGIN_RATE_LIMIT_PER_MINUTE", "10")))
    token_cache_seconds: int = field(default_factory=lambda: int(os.getenv("TOKEN_CACHE_SECONDS", "30")))
    upstream_timeout: float = field(default_factory=lambda: float(os.getenv("UPSTREAM_TIMEOUT_SECONDS", "60")))
    max_body_bytes: int = field(default_factory=lambda: int(os.getenv("GATEWAY_MAX_BODY_BYTES", str(25 * 1024 * 1024))))
    cors_origins: list[str] = field(default_factory=lambda: [o.strip() for o in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",") if o.strip()])

    def route(self, path: str) -> tuple[str, str] | None:
        """Return (service_name, base_url) for a public path, or None."""
        if re.fullmatch(r"/accounts/\d+/statement/?", path):
            return "transaction-service", self.transaction_url
        table = [("/auth", "auth-service", self.auth_url), ("/customers", "customer-service", self.customer_url),
                 ("/accounts", "account-service", self.account_url),
                 ("/transactions", "transaction-service", self.transaction_url),
                 ("/notifications", "notification-service", self.notification_url),
                 ("/documents", "document-service", self.document_url), ("/ai", "ai-assistant-service", self.ai_url)]
        for prefix, name, url in table:
            if path == prefix or path.startswith(prefix + "/"):
                return name, url
        return None

    def services(self) -> dict[str, str]:
        return {"auth-service": self.auth_url, "customer-service": self.customer_url,
                "account-service": self.account_url, "transaction-service": self.transaction_url,
                "notification-service": self.notification_url, "document-service": self.document_url,
                "ai-assistant-service": self.ai_url}


settings = Settings()

PUBLIC_ROUTES = {("POST", "/auth/register"), ("POST", "/auth/login")}

# (method or "*", regex) -> required role. Downstream services enforce the same rules again.
ROLE_RULES: list[tuple[str, str, str]] = [
    ("*", r"/documents(/.*)?", "ADMIN"),
    ("*", r"/ai/ingest(/.*)?", "ADMIN"),
    ("*", r"/ai/admin(/.*)?", "ADMIN"),
    ("*", r"/auth/admin(/.*)?", "ADMIN"),
    ("*", r"/accounts/admin(/.*)?", "ADMIN"),
    ("*", r"/transactions/admin(/.*)?", "ADMIN"),
    ("*", r"/notifications/admin(/.*)?", "ADMIN"),
    ("GET", r"/customers/?", "ADMIN"),
    ("GET", r"/customers/stats", "ADMIN"),
    ("PATCH", r"/customers/\d+/kyc", "ADMIN"),
    ("POST", r"/transactions/(deposit|withdraw|transfer)", "CUSTOMER"),
    ("POST", r"/accounts/?", "CUSTOMER"),
    ("POST", r"/customers/?", "CUSTOMER"),
    ("POST", r"/ai/explain-transactions", "CUSTOMER"),
]


def required_role(method: str, path: str) -> str | None:
    for m, pattern, role in ROLE_RULES:
        if (m == "*" or m == method) and re.fullmatch(pattern, path):
            return role
    return None
