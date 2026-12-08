import hmac
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from secrets import token_urlsafe
from time import time
from typing import Literal
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.auth_config import AuthSettings

Role = Literal["USER", "ADMIN"]
SESSION_LIFETIME = 8 * 60 * 60
RESET_LIFETIME = 20 * 60
RESET_COOLDOWN = 60
PASSWORDS = PasswordHasher()
DUMMY_PASSWORD_HASH = PASSWORDS.hash(token_urlsafe(32))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('USER', 'ADMIN')),
    reset_token_hash TEXT UNIQUE,
    reset_expiry INTEGER,
    reset_sent_at INTEGER
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
CREATE TABLE IF NOT EXISTS auth_limits (
    key TEXT PRIMARY KEY,
    expires_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_limits_expiry ON auth_limits(expires_at);
"""


@dataclass(frozen=True)
class User:
    id: str
    email: str
    role: Role


class AuthStore:
    def __init__(self, settings: AuthSettings):
        self.settings = settings
        self.path = settings.database

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
        with self.connection() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)

    def digest(self, purpose: str, value: str) -> str:
        return hmac.digest(self.settings.session_secret.encode(), f"{purpose}:{value}".encode(), "sha256").hex()

    def create_user(self, email: str, password: str, role: Role = "USER") -> bool:
        with self.connection() as db:
            result = db.execute(
                "INSERT INTO users (id, email, password_hash, role) VALUES (?, ?, ?, ?) ON CONFLICT(email) DO NOTHING",
                (uuid4().hex, email, PASSWORDS.hash(password), role),
            )
            return result.rowcount == 1

    def start_session(self, email: str, password: str, previous_session: str | None) -> str | None:
        with self.connection() as db:
            account = db.execute("SELECT id, password_hash FROM users WHERE email = ?", (email,)).fetchone()
        password_hash = account["password_hash"] if account else DUMMY_PASSWORD_HASH
        try:
            PASSWORDS.verify(password_hash, password)
        except VerifyMismatchError:
            return None
        if account is None:
            return None

        token = token_urlsafe(32)
        now = int(time())
        with self.connection() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            result = db.execute(
                """INSERT INTO sessions (token_hash, user_id, expires_at)
                   SELECT ?, id, ? FROM users WHERE id = ? AND password_hash = ?""",
                (self.digest("session", token), now + SESSION_LIFETIME, account["id"], password_hash),
            )
            if result.rowcount != 1:
                return None
            if previous_session:
                db.execute("DELETE FROM sessions WHERE token_hash = ?", (self.digest("session", previous_session),))
        return token

    def session_user(self, token: str | None) -> User | None:
        if not token:
            return None
        with self.connection() as db:
            row = db.execute(
                """SELECT users.id, users.email, users.role FROM sessions
                   JOIN users ON users.id = sessions.user_id
                   WHERE sessions.token_hash = ? AND sessions.expires_at > ?""",
                (self.digest("session", token), int(time())),
            ).fetchone()
        return User(**dict(row)) if row else None

    def end_session(self, token: str | None) -> None:
        if token:
            with self.connection() as db:
                db.execute("DELETE FROM sessions WHERE token_hash = ?", (self.digest("session", token),))

    def issue_reset(self, email: str) -> str | None:
        token = token_urlsafe(32)
        now = int(time())
        with self.connection() as db:
            result = db.execute(
                """UPDATE users SET reset_token_hash = ?, reset_expiry = ?, reset_sent_at = ?
                   WHERE email = ? AND (reset_sent_at IS NULL OR reset_sent_at <= ?)""",
                (self.digest("reset", token), now + RESET_LIFETIME, now, email, now - RESET_COOLDOWN),
            )
            return token if result.rowcount == 1 else None

    def discard_reset(self, token: str) -> None:
        with self.connection() as db:
            db.execute(
                "UPDATE users SET reset_token_hash = NULL, reset_expiry = NULL, reset_sent_at = NULL WHERE reset_token_hash = ?",
                (self.digest("reset", token),),
            )

    def reset_password(self, token: str, password: str) -> bool:
        token_hash = self.digest("reset", token)
        with self.connection() as db:
            account = db.execute(
                "SELECT id FROM users WHERE reset_token_hash = ? AND reset_expiry > ?", (token_hash, int(time())),
            ).fetchone()
        if account is None:
            return False

        password_hash = PASSWORDS.hash(password)
        with self.connection() as db:
            result = db.execute(
                """UPDATE users SET password_hash = ?, reset_token_hash = NULL, reset_expiry = NULL, reset_sent_at = NULL
                   WHERE id = ? AND reset_token_hash = ? AND reset_expiry > ?""",
                (password_hash, account["id"], token_hash, int(time())),
            )
            if result.rowcount == 0:
                return False
            db.execute("DELETE FROM sessions WHERE user_id = ?", (account["id"],))
            return True

    def allow_attempt(self, key: str, maximum: int, window: int) -> bool:
        now = int(time())
        with self.connection() as db:
            db.execute("DELETE FROM auth_limits WHERE expires_at <= ?", (now,))
            result = db.execute(
                """INSERT INTO auth_limits (key, expires_at, attempts) VALUES (?, ?, 1)
                   ON CONFLICT(key) DO UPDATE SET attempts = attempts + 1 WHERE attempts < ?""",
                (self.digest("rate", key), now + window, maximum),
            )
            return result.rowcount == 1
