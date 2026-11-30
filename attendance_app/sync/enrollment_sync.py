"""Upload locally completed enrollments and retain failed jobs for retry."""

from __future__ import annotations

import base64
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from config import settings
from config.settings import APP_ROOT, FACE_EMBEDDER_NAME
from sync.api_client import ApiClient

FACE_EMBEDDER_VERSION = "1.0"


def prepare_enrollment_sync_jobs(database) -> list[dict]:
    jobs = []
    for queued in database.get_registration_sync_queue():
        user_id = queued["user_id"]
        image_path = APP_ROOT / "data" / "enrollments" / user_id / "front.png"
        if not image_path.is_file():
            continue
        vector = database.get_front_embedding(user_id)
        image_base64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
        jobs.append({
            **queued,
            "payload": {
                "model_name": FACE_EMBEDDER_NAME,
                "model_version": FACE_EMBEDDER_VERSION,
                "dimension": int(vector.size),
                "embedding_data": [float(value) for value in vector],
                "image_url": f"data:image/png;base64,{image_base64}",
            },
        })
    return jobs


class EnrollmentSyncWorker(QThread):
    finished_with_result = pyqtSignal(object)

    def __init__(self, jobs: list[dict], parent=None) -> None:
        super().__init__(parent)
        self.jobs = jobs

    def run(self) -> None:
        synced_ids = []
        errors = []
        try:
            client = ApiClient(
                settings.BACKEND_BASE_URL,
                settings.BACKEND_API_KEY,
                settings.BACKEND_DEVICE_ID,
            )
        except Exception as error:
            self.finished_with_result.emit({"synced": [], "errors": [str(error)]})
            return

        for job in self.jobs:
            session_id = job["session_id"]
            try:
                # The backend saves the embedding and finalizes/removes pending
                # sessions as part of this PUT. Retrying this same upsert is
                # safe if the response was lost, so do not PATCH the session
                # afterward (it may already have been deleted by the backend).
                client.put_face_embedding(job["user_id"], job["payload"])
                synced_ids.append(session_id)
            except Exception as error:
                errors.append(f"{session_id}: {error}")

        self.finished_with_result.emit({"synced": synced_ids, "errors": errors})
