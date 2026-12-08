from dataclasses import dataclass, field
from os import getenv
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class AuthSettings:
    database: Path = Path("data/auth.sqlite3")
    origin: str = "http://127.0.0.1:8000"
    session_secret: str = field(default="", repr=False)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: str = "starttls"
    smtp_username: str = ""
    smtp_password: str = field(default="", repr=False)
    smtp_from: str = ""

    @classmethod
    def from_env(cls) -> "AuthSettings":
        return cls(
            database=Path(getenv("AUTH_DATABASE", "data/auth.sqlite3")),
            origin=getenv("APP_ORIGIN", "http://127.0.0.1:8000").rstrip("/"),
            session_secret=getenv("SESSION_SECRET", ""),
            smtp_host=getenv("SMTP_HOST", ""),
            smtp_port=int(getenv("SMTP_PORT", "587")),
            smtp_security=getenv("SMTP_SECURITY", "starttls"),
            smtp_username=getenv("SMTP_USERNAME", ""),
            smtp_password=getenv("SMTP_PASSWORD", ""),
            smtp_from=getenv("SMTP_FROM", ""),
        )

    def validate(self) -> None:
        if len(self.session_secret.encode()) < 32:
            raise ValueError("SESSION_SECRET must be at least 32 bytes")
        url = urlsplit(self.origin)
        loopback = url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
        if not url.hostname or url.username is not None or url.path or url.query or url.fragment:
            raise ValueError("APP_ORIGIN must be a bare origin")
        if not (self.secure_cookie or loopback):
            raise ValueError("APP_ORIGIN must use HTTPS or local loopback HTTP")
        if bool(self.smtp_host) != bool(self.smtp_from):
            raise ValueError("Set both SMTP_HOST and SMTP_FROM to enable reset email")
        if bool(self.smtp_username) != bool(self.smtp_password):
            raise ValueError("Set both SMTP_USERNAME and SMTP_PASSWORD for SMTP authentication")
        if self.smtp_security not in {"starttls", "tls", "plain"}:
            raise ValueError("SMTP_SECURITY must be starttls, tls or plain")
        if self.smtp_security == "plain" and (
            self.smtp_host not in {"127.0.0.1", "localhost", "::1"} or self.smtp_username or self.secure_cookie
        ):
            raise ValueError("Plain SMTP is available only for unauthenticated local development")

    @property
    def secure_cookie(self) -> bool:
        return self.origin.startswith("https://")

    @property
    def cookie_name(self) -> str:
        return "__Host-campusprint-session" if self.secure_cookie else "campusprint-session"
