"""Application service for registering an employee's five face poses."""

from __future__ import annotations

import numpy as np
import cv2
import re
import shutil
from pathlib import Path

from config.settings import APP_ROOT
from storage.vector_store import VectorStore


class EnrollmentSample:
    def __init__(self, pose: str, vector: np.ndarray, aligned_rgb: np.ndarray) -> None:
        self.pose = pose
        self.vector = vector
        self.aligned_rgb = aligned_rgb


class RegistrationService:
    def __init__(self, vector_store: VectorStore) -> None:
        self.vector_store = vector_store

    def employee_id_exists(self, employee_id: str) -> bool:
        employee_id = employee_id.strip()
        if not employee_id:
            return False
        image_dir = APP_ROOT / "data" / "enrollments" / employee_id
        return self.vector_store.employee_exists(employee_id) or image_dir.exists()

    def register(
        self,
        employee_id: str,
        name: str,
        samples: list[EnrollmentSample],
        employee_code: str = "",
        session_id: str = "",
    ) -> Path:
        employee_id = employee_id.strip()
        name = name.strip()
        employee_code = employee_code.strip()
        database = getattr(self.vector_store, "database", None)
        if session_id and database is not None:
            metadata = database.get_registration_employee_metadata(
                session_id, employee_id
            )
            if metadata is not None:
                cached_name, cached_code = metadata
                if cached_name:
                    name = cached_name
                if cached_code:
                    employee_code = cached_code
        if not re.fullmatch(r"[A-Za-z0-9_-]+", employee_id):
            raise ValueError("Employee ID can contain only letters, numbers, _ and -")
        if not name:
            raise ValueError("Employee name is required")
        if len(samples) != 5:
            raise ValueError("Exactly five pose samples are required")
        expected_poses = {"front", "left", "right", "down", "up"}
        if {sample.pose for sample in samples} != expected_poses:
            raise ValueError("Enrollment must contain one sample for each of the five poses")

        image_dir = APP_ROOT / "data" / "enrollments" / employee_id
        if image_dir.exists():
            raise FileExistsError(f"Enrollment image folder already exists: {image_dir}")
        image_dir.mkdir(parents=True, exist_ok=False)
        try:
            for sample in samples:
                image = np.asarray(sample.aligned_rgb)
                if image.shape != (112, 112, 3) or image.dtype != np.uint8:
                    raise ValueError("Enrollment images must be aligned RGB 112x112")
                image_path = image_dir / f"{sample.pose}.png"
                image_bgr = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
                if not cv2.imwrite(str(image_path), image_bgr):
                    raise OSError(f"Could not save enrollment image: {image_path}")

            front_sample = next((sample for sample in samples if sample.pose == "front"), None)
            if front_sample is None:
                raise ValueError("A front pose sample is required")
            normalized_vectors = []
            for sample in samples:
                vector = np.asarray(sample.vector, dtype=np.float32).reshape(-1)
                if vector.size != 512 or not np.isfinite(vector).all():
                    raise ValueError("Each embedding must be a finite 512-D vector")
                norm = float(np.linalg.norm(vector))
                if norm <= 1e-12:
                    raise ValueError("Embedding vector cannot be zero")
                normalized_vectors.append(vector / norm)
            mean_vector = np.mean(normalized_vectors, axis=0)
            mean_norm = float(np.linalg.norm(mean_vector))
            if mean_norm <= 1e-12:
                raise ValueError("Mean embedding vector cannot be zero")
            mean_vector = mean_vector / mean_norm
            self.vector_store.add_employee(
                employee_id,
                name,
                mean_vector,
                employee_code=employee_code,
            )
        except Exception:
            shutil.rmtree(image_dir, ignore_errors=True)
            raise
        return image_dir
