from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PendingInspection:
    inspection_id: str
    payload: dict[str, Any]
    image: bytes


class InspectionOutbox:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS inspection_outbox (
                    inspection_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    image BLOB NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_attempt_at TEXT NOT NULL,
                    last_error TEXT,
                    delivered_at TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.commit()

    def enqueue(self, inspection_id: str, payload: dict[str, Any], image: bytes) -> None:
        now = self._now()
        with self._lock, closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO inspection_outbox
                    (inspection_id, payload, image, next_attempt_at, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (inspection_id, json.dumps(payload), image, now, now),
            )
            connection.commit()

    def claim_due(self, limit: int = 5) -> list[PendingInspection]:
        now = self._now()
        with self._lock, closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """
                SELECT inspection_id, payload, image, attempts
                FROM inspection_outbox
                WHERE delivered_at IS NULL AND next_attempt_at <= ?
                ORDER BY created_at
                LIMIT ?
                """,
                (now, limit),
            ).fetchall()
            for inspection_id, _payload, _image, attempts in rows:
                delay_seconds = min(5 * (2 ** min(attempts, 8)), 3600)
                next_attempt = (
                    datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
                ).isoformat(timespec="seconds")
                connection.execute(
                    """
                    UPDATE inspection_outbox
                    SET attempts = attempts + 1, next_attempt_at = ?
                    WHERE inspection_id = ?
                    """,
                    (next_attempt, inspection_id),
                )
            connection.commit()
        return [
            PendingInspection(inspection_id, json.loads(payload), image)
            for inspection_id, payload, image, _attempts in rows
        ]

    def mark_delivered(self, inspection_id: str) -> None:
        with self._lock, closing(self._connect()) as connection:
            connection.execute(
                "DELETE FROM inspection_outbox WHERE inspection_id = ?",
                (inspection_id,),
            )
            connection.commit()

    def record_failure(self, inspection_id: str, error: str) -> None:
        with self._lock, closing(self._connect()) as connection:
            connection.execute(
                """
                UPDATE inspection_outbox
                SET last_error = ?
                WHERE inspection_id = ?
                """,
                (error[:1000], inspection_id),
            )
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
