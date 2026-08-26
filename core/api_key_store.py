import hashlib
import os
import secrets
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


class ApiKeyStoreError(RuntimeError):
    pass


class ApiKeyStoreDisabledError(ApiKeyStoreError):
    pass


class ApiKeyCapacityError(ApiKeyStoreError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value else None


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class ApiKeyStore:
    """Persistent API keys backed by a local SQLite file; plaintext is never stored."""

    def __init__(self, db_path: str | None = None) -> None:
        configured = os.getenv("API_KEY_DB_PATH", "").strip() if db_path is None else db_path
        self.db_path = Path(configured).expanduser() if configured else None
        self._initialized = False
        self._init_lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.db_path is not None

    def _open(self) -> sqlite3.Connection:
        if self.db_path is None:
            raise ApiKeyStoreDisabledError("Kho API key động chưa được cấu hình")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.db_path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def _connect(self) -> sqlite3.Connection:
        if not self._initialized:
            with self._init_lock:
                if not self._initialized:
                    with closing(self._open()) as connection, connection:
                        connection.execute("PRAGMA journal_mode=WAL")
                        connection.execute(
                            """
                            CREATE TABLE IF NOT EXISTS api_keys (
                                key_id TEXT PRIMARY KEY,
                                client_id TEXT NOT NULL,
                                key_hash TEXT NOT NULL UNIQUE,
                                key_prefix TEXT NOT NULL,
                                description TEXT NOT NULL DEFAULT '',
                                created_at TEXT NOT NULL,
                                expires_at TEXT,
                                revoked_at TEXT
                            )
                            """
                        )
                        connection.execute(
                            "CREATE INDEX IF NOT EXISTS idx_api_keys_client_id ON api_keys(client_id)"
                        )
                    try:
                        assert self.db_path is not None
                        os.chmod(self.db_path, 0o600)
                    except OSError:
                        pass
                    self._initialized = True
        return self._open()

    @staticmethod
    def _serialize(row: sqlite3.Row, now: datetime | None = None) -> dict[str, Any]:
        current = now or _now()
        revoked_at = _parse_iso(row["revoked_at"])
        expires_at = _parse_iso(row["expires_at"])
        if revoked_at:
            status = "revoked"
        elif expires_at and expires_at <= current:
            status = "expired"
        else:
            status = "active"
        return {
            "key_id": row["key_id"],
            "client_id": row["client_id"],
            "key_prefix": row["key_prefix"],
            "description": row["description"],
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "revoked_at": row["revoked_at"],
            "status": status,
        }

    def issue(
        self,
        *,
        client_id: str,
        description: str = "",
        expires_in_days: int | None = None,
    ) -> dict[str, Any]:
        created_at = _now()
        expires_at = (
            created_at + timedelta(days=expires_in_days)
            if expires_in_days is not None
            else None
        )
        secret = f"vds_{secrets.token_urlsafe(32)}"
        key_id = f"key_{uuid.uuid4().hex}"
        prefix = secret[:12]
        max_active = max(1, int(os.getenv("MAX_DYNAMIC_API_KEYS", "1000")))

        try:
            with closing(self._connect()) as connection, connection:
                connection.execute("BEGIN IMMEDIATE")
                active_count = connection.execute(
                    """
                    SELECT COUNT(*) FROM api_keys
                    WHERE revoked_at IS NULL AND (expires_at IS NULL OR expires_at > ?)
                    """,
                    (_iso(created_at),),
                ).fetchone()[0]
                if active_count >= max_active:
                    raise ApiKeyCapacityError("Đã đạt giới hạn số API key đang hoạt động")
                connection.execute(
                    """
                    INSERT INTO api_keys (
                        key_id, client_id, key_hash, key_prefix, description,
                        created_at, expires_at, revoked_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        key_id,
                        client_id,
                        _digest(secret),
                        prefix,
                        description,
                        _iso(created_at),
                        _iso(expires_at),
                    ),
                )
        except ApiKeyStoreError:
            raise
        except (OSError, sqlite3.Error) as exc:
            raise ApiKeyStoreError("Không thể ghi kho API key") from exc

        return {
            "api_key": secret,
            "key_id": key_id,
            "client_id": client_id,
            "key_prefix": prefix,
            "description": description,
            "created_at": _iso(created_at),
            "expires_at": _iso(expires_at),
            "status": "active",
        }

    def authenticate(self, secret: str) -> str | None:
        if not secret or self.db_path is None:
            return None
        try:
            with closing(self._connect()) as connection, connection:
                row = connection.execute(
                    """
                    SELECT client_id, expires_at, revoked_at FROM api_keys
                    WHERE key_hash = ?
                    """,
                    (_digest(secret),),
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise ApiKeyStoreError("Không thể đọc kho API key") from exc
        if row is None or row["revoked_at"]:
            return None
        expires_at = _parse_iso(row["expires_at"])
        if expires_at and expires_at <= _now():
            return None
        return str(row["client_id"])

    def list_keys(self, *, include_inactive: bool = True) -> list[dict[str, Any]]:
        try:
            with closing(self._connect()) as connection, connection:
                rows = connection.execute(
                    "SELECT * FROM api_keys ORDER BY created_at DESC"
                ).fetchall()
        except (OSError, sqlite3.Error) as exc:
            raise ApiKeyStoreError("Không thể đọc kho API key") from exc
        items = [self._serialize(row) for row in rows]
        return items if include_inactive else [item for item in items if item["status"] == "active"]

    def revoke(self, key_id: str) -> bool:
        try:
            with closing(self._connect()) as connection, connection:
                cursor = connection.execute(
                    """
                    UPDATE api_keys SET revoked_at = ?
                    WHERE key_id = ? AND revoked_at IS NULL
                    """,
                    (_iso(_now()), key_id),
                )
        except (OSError, sqlite3.Error) as exc:
            raise ApiKeyStoreError("Không thể cập nhật kho API key") from exc
        return cursor.rowcount > 0


dynamic_api_key_store = ApiKeyStore()
