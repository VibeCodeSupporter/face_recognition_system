"""Upload local access logs on demand and after Linux network events."""

from __future__ import annotations

import logging
from threading import Event

from PyQt6.QtCore import QThread, pyqtSignal, pyqtSlot

from config import settings
from storage.database import FaceDatabase
from sync.api_client import ApiClient

logger = logging.getLogger(__name__)


class AccessLogUploader(QThread):
    status_changed = pyqtSignal(str)

    def __init__(self, database_path, parent=None) -> None:
        super().__init__(parent)
        self.database_path = database_path
        self._wake_event = Event()
        self._stop_event = Event()

    @pyqtSlot()
    def notify_new_logs(self) -> None:
        self._wake_event.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()

    def run(self) -> None:
        database = FaceDatabase(self.database_path)
        database.assign_device_to_unsynced_access_logs(settings.BACKEND_DEVICE_ID)
        # Flush at startup, when a new log is created, or when the shared
        # operating-system network monitor reports a change.
        self._wake_event.set()

        try:
            client = ApiClient(
                settings.BACKEND_BASE_URL,
                settings.BACKEND_API_KEY,
                settings.BACKEND_DEVICE_ID,
            )
        except Exception as error:
            self.status_changed.emit(f"Access-log uploader unavailable: {error}")
            database.close()
            return

        try:
            while not self._stop_event.is_set():
                self._wake_event.wait()
                self._wake_event.clear()
                if self._stop_event.is_set():
                    break

                while not self._stop_event.is_set():
                    pending = database.get_unsynced_access_logs()
                    if not pending:
                        break

                    failed = False
                    for record in pending:
                        if self._stop_event.is_set():
                            break
                        try:
                            client.post_access_log(record)
                        except Exception as error:
                            failed = True
                            self.status_changed.emit(
                                f"Access log remains local ({record['id']}): {error}"
                            )
                            logger.warning("Access-log upload failed: %s", error)
                            break
                        database.mark_access_log_synced(record["id"])
                        self.status_changed.emit(f"Access log synced: {record['id']}")

                    # Leave failed entries in SQLite. Do not poll or retry on a
                    # timer; wait for the next OS event or newly created log.
                    if failed or len(pending) < 100:
                        break
        finally:
            database.close()
