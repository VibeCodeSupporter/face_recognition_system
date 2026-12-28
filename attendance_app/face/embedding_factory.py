"""Factory for the FaceLiVT face embedding backend."""

from face.embedding import FaceEmbedder, FaceLiVTONNXEmbedder


def create_face_embedder(name: str, model_path: str) -> FaceEmbedder:
    normalized_name = name.strip().lower()
    if normalized_name in {"facelivt_onnx", "facelivtv2_onnx"}:
        return FaceLiVTONNXEmbedder(model_path)
    raise ValueError(f"Unsupported face embedder: {name}; use facelivt_onnx")
