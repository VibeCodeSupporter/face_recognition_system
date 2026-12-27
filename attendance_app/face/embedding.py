"""Model-independent face embedding interfaces and ONNX implementations."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

import cv2
import numpy as np
from face.onnx_runtime import create_inference_session
from face.debug_images import save_module_input


@runtime_checkable
class FaceEmbedder(Protocol):
    """Create an L2-normalized identity vector from an aligned RGB face."""

    @property
    def embedding_size(self) -> int: ...

    def embed(self, aligned_rgb: np.ndarray) -> np.ndarray: ...


class FaceLiVTONNXEmbedder:
    """FaceLiVT ONNX adapter for aligned 112x112 RGB faces."""

    INPUT_SIZE = (112, 112)
    EXPECTED_EMBEDDING_SIZE = 512

    def __init__(self, model_path: str | Path) -> None:
        self.model_path = Path(model_path).expanduser().resolve()
        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"FaceLiVT ONNX file not found: {self.model_path}"
            )
        self.session = create_inference_session(self.model_path)
        inputs = self.session.get_inputs()
        outputs = self.session.get_outputs()
        if len(inputs) != 1 or len(outputs) != 1:
            raise ValueError("FaceLiVT ONNX must have one input and one output")
        self.input = inputs[0]
        self.output = outputs[0]

        shape = self.input.shape
        if len(shape) != 4 or shape[1] not in (3, "3") or shape[2:] != [112, 112]:
            raise ValueError(
                "Expected FaceLiVT NCHW input [batch,3,112,112], "
                f"got {shape}"
            )
        output_shape = self.output.shape
        if len(output_shape) != 2 or output_shape[-1] not in (
            self.EXPECTED_EMBEDDING_SIZE, "512", None, "None"
        ):
            raise ValueError(
                f"Expected a 512-dimensional FaceLiVT output, got {output_shape}"
            )

    @property
    def embedding_size(self) -> int:
        return self.EXPECTED_EMBEDDING_SIZE

    def embed(self, aligned_rgb: np.ndarray) -> np.ndarray:
        image = np.asarray(aligned_rgb)
        if image.shape != (112, 112, 3):
            raise ValueError(
                f"Expected aligned RGB image (112,112,3), got {image.shape}"
            )
        # Matches FaceLiVT's reference inference: RGB float in [-1, 1], NCHW.
        tensor = image.astype(np.float32) / 255.0
        tensor = (tensor - 0.5) / 0.5
        tensor = np.ascontiguousarray(tensor.transpose(2, 0, 1)[None, ...])
        vector = np.asarray(
            self.session.run([self.output.name], {self.input.name: tensor})[0],
            dtype=np.float32,
        ).reshape(-1)
        if vector.size != self.embedding_size or not np.isfinite(vector).all():
            raise ValueError("FaceLiVT returned an invalid embedding vector")
        norm = float(np.linalg.norm(vector))
        if norm <= 1e-12:
            raise ValueError("FaceLiVT returned a zero-length embedding")
        return vector / norm


def align_and_embed(
    embedder: FaceEmbedder,
    frame_bgr: np.ndarray,
    landmarks: tuple[tuple[float, float, float], ...],
) -> tuple[np.ndarray, np.ndarray]:
    """Align one detected face to ArcFace 112x112 geometry, then embed it."""
    aligned_rgb = align_face_rgb(frame_bgr, landmarks)
    return aligned_rgb, embedder.embed(aligned_rgb)


def align_face_rgb(
    frame_bgr: np.ndarray,
    landmarks: tuple[tuple[float, float, float], ...],
    *, frame_id: int | None = None,
) -> np.ndarray:
    """Align a face to FaceLiVT's 112x112 input and return RGB pixels."""
    from face.alignment import align_face

    if not has_reliable_landmarks(landmarks):
        raise ValueError("Five reliable face landmarks are required for alignment")
    aligned_bgr = align_face(
        frame_bgr, [(point[0], point[1]) for point in landmarks], (112, 112)
    )
    if frame_id is not None:
        save_module_input("facelivt", frame_id, aligned_bgr, variant="aligned_112")
    aligned_rgb = cv2.cvtColor(aligned_bgr, cv2.COLOR_BGR2RGB)
    return aligned_rgb


def has_reliable_landmarks(
    landmarks: tuple[tuple[float, float, float], ...],
    minimum_visibility: float = 0.2,
) -> bool:
    """Return whether all five finite alignment points meet the visibility floor."""
    return len(landmarks) == 5 and all(
        np.isfinite(point).all() and point[2] >= minimum_visibility
        for point in landmarks
    )
