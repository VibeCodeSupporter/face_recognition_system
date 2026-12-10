"""Local SQLite persistence for offline face enrollment and embeddings."""

from __future__ import annotations

import sqlite3
import numpy as np
from uuid import uuid4
from datetime import datetime, timezone
from pathlib import Path

from config.settings import APP_ROOT


class FaceDatabase:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else APP_ROOT / "data" / "faces.sqlite3"
        self.path = self.path.expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(self.path))
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS employees (
                employee_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                employee_code TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        employee_columns = {
            row[1] for row in self.connection.execute(
                "PRAGMA table_info(employees)"
            ).fetchall()
        }
        if "employee_code" not in employee_columns:
            self.connection.execute(
                "ALTER TABLE employees ADD COLUMN employee_code TEXT NOT NULL DEFAULT ''"
            )
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS face_embeddings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON DELETE CASCADE,
                pose TEXT NOT NULL,
                vector BLOB NOT NULL,
                dimension INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(employee_id, pose)
            )"""
        )
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS registration_sessions (
                session_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                status TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                employee_code TEXT NOT NULL DEFAULT '',
                employee_name TEXT NOT NULL DEFAULT ''
            )"""
        )
        session_columns = {
            row[1] for row in self.connection.execute(
                "PRAGMA table_info(registration_sessions)"
            ).fetchall()
        }
        if "employee_code" not in session_columns:
            self.connection.execute(
                "ALTER TABLE registration_sessions ADD COLUMN employee_code TEXT NOT NULL DEFAULT ''"
            )
        if "employee_name" not in session_columns:
            self.connection.execute(
                "ALTER TABLE registration_sessions ADD COLUMN employee_name TEXT NOT NULL DEFAULT ''"
            )
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS registration_sync_queue (
                session_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                queued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS access_logs (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                result TEXT NOT NULL CHECK (result IN ('granted', 'denied')),
                confidence REAL,
                access_time TEXT NOT NULL,
                synced_at TEXT
            )"""
        )
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS vector_index_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                data_revision INTEGER NOT NULL DEFAULT 0,
                index_revision INTEGER NOT NULL DEFAULT -1
            )"""
        )
        self.connection.execute(
            """INSERT OR IGNORE INTO vector_index_state
               (id, data_revision, index_revision) VALUES (1, 0, -1)"""
        )
        self.connection.commit()

    @staticmethod
    def _session_expired(expires_at: str, now: datetime | None = None) -> bool:
        try:
            expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if expiry.tzinfo is None:
                return True
            return expiry.astimezone(timezone.utc) <= (now or datetime.now(timezone.utc))
        except (AttributeError, TypeError, ValueError):
            return True

    def cache_pending_registration_sessions(
        self, sessions: list[dict], device_id: str
    ) -> int:
        rows = []
        for session in sessions:
            session_id = str(session.get("id", "")).strip()
            user_id = str(session.get("user_id", "")).strip()
            session_device_id = str(session.get("device_id", "")).strip()
            status = str(session.get("status", "")).strip()
            expires_at = str(session.get("expires_at", "")).strip()
            employee_code = str(
                session.get("user_code", session.get("employee_code", ""))
            ).strip().upper()
            employee_name = str(
                session.get("full_name", session.get("employee_name", ""))
            ).strip()
            if (
                not session_id or not user_id or session_device_id != device_id
                or status != "pending" or not expires_at
            ):
                continue
            rows.append((
                session_id, user_id, session_device_id, status, expires_at,
                employee_code, employee_name,
            ))

        with self.connection:
            for row in rows:
                session_id = row[0]
                user_id = row[1]
                already_enrolled = self.connection.execute(
                    "SELECT 1 FROM employees WHERE employee_id = ?", (user_id,)
                ).fetchone()
                if already_enrolled:
                    self.connection.execute(
                        "DELETE FROM registration_sessions WHERE session_id = ?",
                        (session_id,),
                    )
                    continue
                self.connection.execute(
                    """INSERT OR REPLACE INTO registration_sessions
                       (session_id, user_id, device_id, status, expires_at, employee_code, employee_name)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    row,
                )

            returned_ids = [row[0] for row in rows]
            if returned_ids:
                placeholders = ",".join("?" for _ in returned_ids)
                self.connection.execute(
                    f"""UPDATE registration_sessions SET status = 'not_pending'
                        WHERE device_id = ? AND status = 'pending'
                        AND session_id NOT IN ({placeholders})""",
                    [device_id, *returned_ids],
                )
            else:
                self.connection.execute(
                    """UPDATE registration_sessions SET status = 'not_pending'
                       WHERE device_id = ? AND status = 'pending'""",
                    (device_id,),
                )
        return len(rows)

    def cache_registration_session(self, session: dict, device_id: str) -> bool:
        session_id = str(session.get("id", "")).strip()
        user_id = str(session.get("user_id", "")).strip()
        session_device_id = str(session.get("device_id", "")).strip()
        status = str(session.get("status", "")).strip()
        expires_at = str(session.get("expires_at", "")).strip()
        employee_code = str(
            session.get("user_code", session.get("employee_code", ""))
        ).strip()
        employee_name = str(
            session.get("full_name", session.get("employee_name", ""))
        ).strip()
        if (
            not session_id or not user_id or not expires_at
            or session_device_id != device_id.strip() or status != "pending"
        ):
            return False
        if self._session_expired(expires_at):
            return False
        already_enrolled = self.connection.execute(
            "SELECT 1 FROM employees WHERE employee_id = ?", (user_id,)
        ).fetchone()
        if already_enrolled:
            return False
        with self.connection:
            self.connection.execute(
                """INSERT OR REPLACE INTO registration_sessions
                   (session_id, user_id, device_id, status, expires_at, employee_code, employee_name)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id, user_id, session_device_id, status,
                    expires_at, employee_code.upper(), employee_name,
                ),
            )
        return True

    def update_registration_session_status(
        self, session_id: str, device_id: str, status: str
    ) -> bool:
        if status not in {"completed", "cancelled", "failed", "expired"}:
            return False
        with self.connection:
            cursor = self.connection.execute(
                """UPDATE registration_sessions SET status = ?
                   WHERE session_id = ? AND device_id = ?""",
                (status, session_id.strip(), device_id.strip()),
            )
        return cursor.rowcount > 0

    def get_pending_registration_session_by_employee_code(
        self, employee_code: str, device_id: str
    ) -> dict | None:
        normalized_code = employee_code.strip().upper()
        if not normalized_code:
            return None
        rows = self.connection.execute(
            """SELECT session_id, user_id, device_id, status, expires_at,
                      employee_code, employee_name
               FROM registration_sessions
               WHERE UPPER(employee_code) = ? AND device_id = ?
               ORDER BY expires_at DESC""",
            (normalized_code, device_id.strip()),
        ).fetchall()
        for row in rows:
            if row[3] != "pending" or self._session_expired(row[4]):
                self.delete_registration_session(row[0], device_id)
                continue
            return {
                "id": row[0], "user_id": row[1], "device_id": row[2],
                "status": row[3], "expires_at": row[4],
                "employee_code": row[5],
                "employee_name": row[6],
            }
        return None

    def get_registration_employee_metadata(
        self, session_id: str, user_id: str
    ) -> tuple[str, str] | None:
        """Return the name and employee code cached for a registration session."""
        row = self.connection.execute(
            """SELECT employee_name, employee_code FROM registration_sessions
               WHERE session_id = ? AND user_id = ?""",
            (session_id.strip(), user_id.strip()),
        ).fetchone()
        if row is None:
            return None
        return str(row[0] or "").strip(), str(row[1] or "").strip()

    def get_pending_registration_session(
        self, session_id: str, device_id: str
    ) -> dict | None:
        normalized_id = session_id.strip()
        row = self.connection.execute(
            """SELECT session_id, user_id, device_id, status, expires_at
               FROM registration_sessions
               WHERE session_id = ? AND device_id = ?""",
            (normalized_id, device_id.strip()),
        ).fetchone()
        if row is None:
            return None
        if row[3] != "pending" or self._session_expired(row[4]):
            self.delete_registration_session(normalized_id, device_id)
            return None
        return {
            "id": row[0],
            "user_id": row[1],
            "device_id": row[2],
            "status": row[3],
            "expires_at": row[4],
        }

    def delete_registration_session(self, session_id: str, device_id: str) -> bool:
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM registration_sessions WHERE session_id = ? AND device_id = ?",
                (session_id.strip(), device_id.strip()),
            )
        return cursor.rowcount > 0

    def queue_registration_sync(self, session_id: str, user_id: str, device_id: str) -> None:
        with self.connection:
            self.connection.execute(
                """INSERT OR REPLACE INTO registration_sync_queue
                   (session_id, user_id, device_id) VALUES (?, ?, ?)""",
                (session_id.strip(), user_id.strip(), device_id.strip()),
            )

    def get_registration_sync_queue(self) -> list[dict]:
        rows = self.connection.execute(
            """SELECT session_id, user_id, device_id
               FROM registration_sync_queue ORDER BY queued_at"""
        ).fetchall()
        return [
            {"session_id": row[0], "user_id": row[1], "device_id": row[2]}
            for row in rows
        ]

    def get_front_embedding(self, user_id: str) -> np.ndarray:
        row = self.connection.execute(
            """SELECT vector, dimension FROM face_embeddings
               WHERE employee_id = ? AND pose = 'front'""",
            (user_id.strip(),),
        ).fetchone()
        if row is None or row[1] != 512:
            raise ValueError(f"No valid mean embedding found for user {user_id}.")
        vector = np.frombuffer(row[0], dtype=np.float32)
        if vector.size != 512 or not np.isfinite(vector).all():
            raise ValueError(f"Invalid mean embedding stored for user {user_id}.")
        return vector.copy()

    def complete_registration_sync(self, session_id: str, device_id: str) -> None:
        with self.connection:
            self.connection.execute(
                "DELETE FROM registration_sync_queue WHERE session_id = ? AND device_id = ?",
                (session_id.strip(), device_id.strip()),
            )
            self.connection.execute(
                "DELETE FROM registration_sessions WHERE session_id = ? AND device_id = ?",
                (session_id.strip(), device_id.strip()),
            )

    def create_access_log(
        self, user_id: str, device_id: str, confidence: float | None
    ) -> dict:
        record = {
            "id": str(uuid4()),
            "user_id": user_id.strip(),
            "device_id": device_id.strip(),
            "result": "granted",
            "confidence": confidence,
            "access_time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        }
        with self.connection:
            self.connection.execute(
                """INSERT INTO access_logs
                   (id, user_id, device_id, result, confidence, access_time)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    record["id"], record["user_id"], record["device_id"],
                    record["result"], record["confidence"], record["access_time"],
                ),
            )
        return record

    def get_unsynced_access_logs(self, limit: int = 100) -> list[dict]:
        rows = self.connection.execute(
            """SELECT id, user_id, device_id, result, confidence, access_time
               FROM access_logs WHERE synced_at IS NULL
               ORDER BY access_time, id LIMIT ?""",
            (max(1, int(limit)),),
        ).fetchall()
        return [
            {
                "id": row[0], "user_id": row[1], "device_id": row[2],
                "result": row[3], "confidence": row[4], "access_time": row[5],
            }
            for row in rows
        ]

    def mark_access_log_synced(self, log_id: str) -> bool:
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE access_logs SET synced_at = ? WHERE id = ? AND synced_at IS NULL",
                (datetime.now(timezone.utc).isoformat(timespec="milliseconds"), log_id),
            )
        return cursor.rowcount > 0

    def assign_device_to_unsynced_access_logs(self, device_id: str) -> int:
        if not device_id.strip():
            return 0
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE access_logs SET device_id = ? WHERE device_id = '' AND synced_at IS NULL",
                (device_id.strip(),),
            )
        return cursor.rowcount

    def list_employee_ids(self) -> list[str]:
        rows = self.connection.execute(
            "SELECT employee_id FROM employees ORDER BY employee_id"
        ).fetchall()
        return [str(row[0]) for row in rows if row[0]]

    def delete_user_registration_data(self, user_id: str) -> None:
        normalized_id = user_id.strip()
        if not normalized_id:
            return
        with self.connection:
            self.connection.execute(
                "DELETE FROM registration_sessions WHERE user_id = ?",
                (normalized_id,),
            )
            self.connection.execute(
                "DELETE FROM registration_sync_queue WHERE user_id = ?",
                (normalized_id,),
            )

    def close(self) -> None:
        self.connection.close()
