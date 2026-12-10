"""Live camera preview with ONNX face detection in the centered ROI."""

from datetime import datetime
from pathlib import Path
import logging
import time
import numpy as np
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QFileDialog,
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from camera.frame_worker import FrameWorker
from config import settings
from config.settings import FACE_MATCH_THRESHOLD
from hardware.door_controller import DoorController
from recognition.recognition_controller import RecognitionController
from recognition.recognition_service import RecognitionService
from ui.widgets.camera_view import CameraView
from ui.guidance_aggregator import GuidanceAggregator

logger = logging.getLogger(__name__)


class RecognitionPage(QWidget):
    register_requested = pyqtSignal()
    access_log_created = pyqtSignal()

    def __init__(self, recognition_service: RecognitionService | None = None, parent=None) -> None:
        super().__init__(parent)
        self.recognition_service = recognition_service
        self.worker = None
        self.detector_available = False
        self.detector_error_message = None
        self.embedding_error_message = None
        self.fas_error_message = None
        self.current_track_id: int | None = None
        self.current_face_count = 0
        self.recognized_employee_ids: set[str] = set()
        self.guidance_aggregator = GuidanceAggregator()
        self._result_event_until = 0.0
        self._last_result_created_at = 0.0
        self._recognition_in_flight = False
        self._no_face_since: float | None = None
        self._result_face_qimage: QImage | None = None
        self.door_open = False
        self.door_hardware_error: str | None = None
        self.door_controller: DoorController | None = None
        self.recognition_controller = (
            RecognitionController(recognition_service, self)
            if recognition_service is not None
            else None
        )
        if self.recognition_controller is not None:
            self.recognition_controller.result_ready.connect(self._recognition_ready)
            self.recognition_controller.error.connect(self._embedding_error)
        self._build_ui()
        try:
            self.door_controller = DoorController(
                enabled=settings.DOOR_ENABLED,
                gpio_pin=settings.DOOR_SERVO_GPIO,
                closed_angle=settings.DOOR_SERVO_CLOSED_ANGLE,
                open_angle=settings.DOOR_SERVO_OPEN_ANGLE,
            )
        except Exception as error:
            self.door_hardware_error = str(error)
            logger.exception("Door controller initialization failed")
        self.door_timer = QTimer(self)
        self.door_timer.setSingleShot(True)
        self.door_timer.timeout.connect(self._close_door)
        self.guidance_timer = QTimer(self)
        self.guidance_timer.setInterval(
            round(settings.RECOGNITION_UI_UPDATE_INTERVAL_SECONDS * 1000)
        )
        self.guidance_timer.timeout.connect(self._update_guidance)
        self.guidance_timer.start()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        heading = QHBoxLayout()
        title_block = QVBoxLayout()
        title = QLabel("Face recognition preview")
        title.setObjectName("pageTitle")
        subtitle = QLabel("ONNX detection · GhostFaceNet embeddings · local FAISS search")
        subtitle.setObjectName("mutedText")
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        heading.addLayout(title_block)
        heading.addStretch()
        self.register_button = QPushButton("Register face")
        self.register_button.setObjectName("primaryButton")
        self.register_button.clicked.connect(self.register_requested.emit)
        heading.addWidget(self.register_button)
        self.camera_status = QLabel("● Starting camera")
        self.camera_status.setObjectName("statusPill")
        heading.addWidget(self.camera_status, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(heading)

        self.camera_view = CameraView()
        preview_splitter = QSplitter(Qt.Orientation.Horizontal)
        preview_splitter.setObjectName("previewSplitter")
        preview_splitter.setChildrenCollapsible(False)
        preview_splitter.setHandleWidth(10)
        preview_splitter.addWidget(self.camera_view)

        self.result_panel = QFrame()
        self.result_panel.setObjectName("recognitionResultPanel")
        self.result_panel.setMinimumWidth(220)
        self.result_panel.setStyleSheet(
            "QFrame#recognitionResultPanel { background: #151d28; "
            "border: 1px solid #2c3745; border-radius: 12px; }"
        )
        result_layout = QVBoxLayout(self.result_panel)
        result_layout.setContentsMargins(16, 18, 16, 18)
        result_layout.setSpacing(12)
        result_title = QLabel("Kết quả nhận diện gần nhất")
        result_title.setStyleSheet("font-size: 17px; font-weight: 700; border: 0;")
        result_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        result_layout.addWidget(result_title)
        self.result_image = QLabel("Chưa có match")
        self.result_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_image.setFixedSize(180, 180)
        self.result_image.setStyleSheet(
            "background: #080b10; border: 1px solid #344152; border-radius: 8px;"
        )
        result_layout.addWidget(self.result_image, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.result_state = QLabel("Chờ nhận diện thành công")
        self.result_state.setObjectName("mutedText")
        self.result_state.setWordWrap(True)
        result_layout.addWidget(self.result_state)
        self.result_name = QLabel("Tên: —")
        self.result_name.setWordWrap(True)
        self.result_id = QLabel("ID: —")
        self.result_score = QLabel("Squared L2 (càng thấp càng gần): —")
        self.result_threshold = QLabel(f"Ngưỡng: ≤ {FACE_MATCH_THRESHOLD:.2f}")
        for label in (self.result_name, self.result_id, self.result_score, self.result_threshold):
            label.setObjectName("mutedText")
            label.setWordWrap(True)
            result_layout.addWidget(label)
        result_layout.addStretch(1)
        preview_splitter.addWidget(self.result_panel)
        preview_splitter.setStretchFactor(0, 1)
        preview_splitter.setStretchFactor(1, 0)
        self._preview_splitter = preview_splitter
        layout.addWidget(preview_splitter, 1)

        self.face_guidance = QLabel("Đưa một khuôn mặt vào vùng giữa.")
        self.face_guidance.setObjectName("faceGuidance")
        self.face_guidance.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.face_guidance)
        self.quality_details = QLabel("")
        self.quality_details.setObjectName("mutedText")
        self.quality_details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.quality_details)
        self.embedding_status = QLabel("Embedding: waiting for face quality check")
        self.embedding_status.setObjectName("mutedText")
        self.embedding_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.embedding_status)
        self.fas_status = QLabel("FAS: loading ONNX model")
        self.fas_status.setObjectName("mutedText")
        self.fas_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.fas_status)

        footer = QHBoxLayout()
        hint = QLabel("Đưa một mặt vào vùng giữa; các mặt ngoài vùng này không được detect.")
        hint.setObjectName("mutedText")
        footer.addWidget(hint)
        footer.addStretch()
        self.rebuild_index_button = QPushButton("Rebuild FAISS index")
        self.rebuild_index_button.setObjectName("primaryButton")
        self.rebuild_index_button.setEnabled(self.recognition_service is not None)
        self.rebuild_index_button.clicked.connect(self.rebuild_index)
        footer.addWidget(self.rebuild_index_button)
        self.capture_button = QPushButton("Capture ROI image")
        self.capture_button.setObjectName("primaryButton")
        self.capture_button.setEnabled(False)
        self.capture_button.clicked.connect(self.capture_image)
        footer.addWidget(self.capture_button)
        layout.addLayout(footer)

        self.ws_status = QLabel("WebSocket: đang khởi tạo...")
        self.ws_status.setObjectName("mutedText")
        layout.addWidget(self.ws_status)
        self.last_capture = QLabel("No image captured yet")
        self.last_capture.setObjectName("mutedText")
        layout.addWidget(self.last_capture)
        self._heading_layout = heading
        self._footer_layout = footer
        self._compact_details = (
            self.quality_details,
            self.embedding_status,
            self.fas_status,
            self.rebuild_index_button,
            self.capture_button,
            self.last_capture,
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        narrow = self.width() < 900
        direction = (
            QBoxLayout.Direction.TopToBottom
            if narrow
            else QBoxLayout.Direction.LeftToRight
        )
        self._heading_layout.setDirection(direction)
        self._footer_layout.setDirection(
            QBoxLayout.Direction.TopToBottom
            if self.width() < 760
            else QBoxLayout.Direction.LeftToRight
        )
        orientation = (
            Qt.Orientation.Vertical if narrow else Qt.Orientation.Horizontal
        )
        if self._preview_splitter.orientation() != orientation:
            self._preview_splitter.setOrientation(orientation)
            if narrow:
                self._preview_splitter.setStretchFactor(0, 3)
                self._preview_splitter.setStretchFactor(1, 2)
            else:
                self._preview_splitter.setStretchFactor(0, 1)
                self._preview_splitter.setStretchFactor(1, 0)
            extent = (
                self._preview_splitter.height()
                if narrow
                else self._preview_splitter.width()
            )
            self._preview_splitter.setSizes(
                [round(extent * 0.62), round(extent * 0.38)]
            )
        compact = self.height() < 620
        for widget in self._compact_details:
            widget.setVisible(not compact)
        image_size = min(156 if compact else 220, max(88, self.width() // (5 if narrow else 7)))
        self.result_image.setFixedSize(image_size, image_size)
        self.result_panel.layout().setContentsMargins(
            8 if compact else 16, 8 if compact else 18,
            8 if compact else 16, 8 if compact else 18,
        )
        self.layout().setContentsMargins(
            8 if compact else 20, 6 if compact else 16,
            8 if compact else 20, 6 if compact else 16,
        )
        self.layout().setSpacing(4 if compact else 10)
        self._refresh_result_face_image()

    def _refresh_result_face_image(self) -> None:
        if self._result_face_qimage is None:
            return
        pixmap = QPixmap.fromImage(self._result_face_qimage)
        self.result_image.setPixmap(
            pixmap.scaled(
                self.result_image.contentsRect().size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def rebuild_index(self) -> None:
        if self.recognition_service is None:
            return
        answer = QMessageBox.question(
            self,
            "Rebuild FAISS index",
            "Dựng lại index từ embedding trong SQLite? Dữ liệu đăng ký sẽ được giữ nguyên.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.rebuild_index_button.setEnabled(False)
        self.rebuild_index_button.setText("Đang rebuild…")
        try:
            count = self.recognition_service.vector_store.rebuild()
        except Exception as error:
            QMessageBox.warning(self, "FAISS rebuild failed", str(error))
        else:
            QMessageBox.information(
                self,
                "FAISS index rebuilt",
                f"Đã dựng lại index từ {count} embedding trong SQLite.",
            )
        finally:
            self.rebuild_index_button.setText("Rebuild FAISS index")
            self.rebuild_index_button.setEnabled(True)

    def start_camera(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        self.detector_available = False
        self.detector_error_message = None
        self.embedding_error_message = None
        self.fas_error_message = None
        self.current_track_id = None
        self.current_face_count = 0
        self.recognized_employee_ids.clear()
        self.guidance_aggregator = GuidanceAggregator()
        self._last_result_created_at = 0.0
        self._result_event_until = 0.0
        self._no_face_since = None
        self._recognition_in_flight = False
        self.embedding_status.setText("Embedding: loading ONNX model")
        self.fas_status.setText("FAS: loading ONNX model")
        self.camera_status.setText("● Loading ONNX detector")
        self.worker = FrameWorker()
        self.worker.preview_worker.frame_ready.connect(self._on_preview)
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.guidance_result.connect(self._on_guidance_result)
        self.worker.camera_error.connect(self._camera_error)
        self.worker.detector_ready.connect(self._detector_ready)
        self.worker.detector_error.connect(self._detector_error)
        if self.recognition_controller is not None:
            self.worker.embedding_ready.connect(self.recognition_controller.identify)
        else:
            self.worker.embedding_ready.connect(self._embedding_preview)
        self.worker.embedding_error.connect(self._embedding_error)
        self.worker.pipeline_error.connect(self._embedding_error)
        self.worker.antispoof_result.connect(self._on_antispoof_result)
        self.worker.antispoof_error.connect(self._on_antispoof_error)
        self.worker.start()

    def stop_camera(self) -> None:
        if self.door_open:
            self._close_door()
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(2000)

    def _open_door(self) -> None:
        if self.door_open:
            logger.debug("Door is already open; ignoring duplicate open command")
            return
        if not settings.DOOR_ENABLED:
            logger.info("Recognition succeeded; door remains closed because DOOR_ENABLED=false")
            return
        if self.door_hardware_error:
            logger.error("Recognition succeeded, but door controller is unavailable: %s", self.door_hardware_error)
            self.camera_status.setText(f"Door controller unavailable: {self.door_hardware_error}")
            self.camera_status.setProperty("state", "error")
            self.camera_status.style().unpolish(self.camera_status)
            self.camera_status.style().polish(self.camera_status)
            return
        if self.door_controller is None:
            logger.error("Recognition succeeded, but no door controller is configured")
            return
        try:
            opened = self.door_controller.open_door()
        except Exception as error:
            self.door_hardware_error = str(error)
            logger.exception("Failed to command door servo open")
            self.camera_status.setText(f"Door controller unavailable: {error}")
            self.camera_status.setProperty("state", "error")
            self.camera_status.style().unpolish(self.camera_status)
            self.camera_status.style().polish(self.camera_status)
            return
        if not opened:
            logger.error("Door controller did not open the door")
            return
        self.door_open = True
        if self.worker is not None:
            self.worker.set_detection_paused(True)
        self.register_button.setEnabled(False)
        self.camera_status.setText(
            f"Door open; detection paused for {settings.DOOR_OPEN_DURATION_SECONDS:g}s"
        )
        logger.info(
            "Door opened after successful recognition; pausing detection for %.2f seconds",
            settings.DOOR_OPEN_DURATION_SECONDS,
        )
        self.door_timer.start(round(settings.DOOR_OPEN_DURATION_SECONDS * 1000))

    def _close_door(self) -> None:
        if not self.door_open:
            return
        self.door_timer.stop()
        close_error = None
        try:
            if self.door_controller is not None:
                self.door_controller.close_door()
        except Exception as error:
            close_error = str(error)
        finally:
            self.door_open = False
            if self.worker is not None:
                self.worker.set_detection_paused(False)
            self.register_button.setEnabled(True)
        if close_error:
            logger.error("Door close failed: %s", close_error)
            self.camera_status.setText(f"Door close failed: {close_error}")
            self.camera_status.setProperty("state", "error")
            self.camera_status.style().unpolish(self.camera_status)
            self.camera_status.style().polish(self.camera_status)
        elif self.worker is not None and self.worker.isRunning():
            logger.info("Door open duration elapsed; detection resumed")
            self.camera_status.setText("Camera live; resuming detection")
            self.camera_status.setProperty("state", "")
            self.camera_status.style().unpolish(self.camera_status)
            self.camera_status.style().polish(self.camera_status)
            self.camera_status.setProperty("state", "")
            self.camera_status.style().unpolish(self.camera_status)
            self.camera_status.style().polish(self.camera_status)

    def shutdown_door(self) -> None:
        if self.door_open:
            self._close_door()
        if self.door_controller is not None:
            try:
                self.door_controller.shutdown()
            except Exception:
                pass

    def capture_image(self) -> None:
        image = self.camera_view.captured_roi_image()
        if image is None:
            QMessageBox.information(self, "Camera not ready", "Wait for a camera frame, then capture.")
            return
        default_dir = Path(__file__).resolve().parents[2] / "data" / "captures"
        default_dir.mkdir(parents=True, exist_ok=True)
        default_name = default_dir / f"capture_roi_{datetime.now():%Y%m%d_%H%M%S}.jpg"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save cropped ROI image",
            str(default_name),
            "JPEG image (*.jpg);;PNG image (*.png)",
        )
        if path and image.save(path):
            self.last_capture.setText(f"Saved: {path}")
        elif path:
            QMessageBox.warning(self, "Save failed", "Could not save the captured image.")

    def _set_result_state(self, message: str, color: str = "#9aa8b8") -> None:
        self.result_state.setText(message)
        self.result_state.setStyleSheet(f"color: {color}; font-weight: 600;")

    @pyqtSlot(str)
    def set_ws_status(self, message: str) -> None:
        self.ws_status.setText(message)

    def _camera_error(self, message: str) -> None:
        self.camera_status.setText("● Camera unavailable")
        self.camera_status.setProperty("state", "error")
        self.camera_status.style().unpolish(self.camera_status)
        self.camera_status.style().polish(self.camera_status)
        self.camera_view.setText(message + "\nCheck the camera connection and restart the app.")

    def _detector_ready(self) -> None:
        self.detector_available = True
        self.detector_error_message = None

    def _detector_error(self, message: str) -> None:
        self.detector_available = False
        self.detector_error_message = message
        self.camera_status.setText("● ONNX detector unavailable")
        self.camera_status.setProperty("state", "error")
        self.camera_status.style().unpolish(self.camera_status)
        self.camera_status.style().polish(self.camera_status)

    def _recognition_ready(self, result, match) -> None:
        self.embedding_error_message = None
        if result.created_at < self._last_result_created_at:
            return
        self._recognition_in_flight = False
        self._last_result_created_at = result.created_at
        if match is None:
            if self.worker is not None:
                self.worker.complete_recognition(False, 0.0)
            self._result_event_until = 0.0
            self._result_face_qimage = None
            self.result_image.clear()
            self.result_image.setText("Khách")
            self._set_result_state("Khách · chưa đăng ký", "#f6c177")
            self.result_name.setText("Tên: Khách")
            self.result_id.setText("Mã nhân viên: —")
            self.result_score.setText("Squared L2 (0–4, càng thấp càng giống): —")
            self.embedding_status.setText(
                "Không nhận diện được người này · khách chưa đăng ký."
            )
        else:
            cooldown = settings.RECOGNITION_SUCCESS_COOLDOWN_SECONDS
            if self.worker is not None:
                self.worker.complete_recognition(True, cooldown)
            self._result_event_until = time.monotonic() + cooldown
            already_seen = match.employee_id in self.recognized_employee_ids
            self.recognized_employee_ids.add(match.employee_id)
            if not already_seen:
                logger.info(
                    "Recognition succeeded for employee_id=%s, employee_code=%s",
                    match.employee_id, match.employee_code or "(empty)",
                )
                self._record_access_log(match)
                self._open_door()
            image = np.ascontiguousarray(result.aligned_rgb)
            height, width = image.shape[:2]
            qimage = QImage(
                image.data,
                width,
                height,
                image.strides[0],
                QImage.Format.Format_RGB888,
            ).copy()
            self._result_face_qimage = qimage
            self._refresh_result_face_image()
            threshold = getattr(
                self.recognition_service.vector_store,
                "threshold",
                FACE_MATCH_THRESHOLD,
            )
            employee_code_display = match.employee_code or "Ch\u01b0a c\u00f3 m\u00e3"
            self._set_result_state(
                f"\u0110\u00e3 nh\u1eadn di\u1ec7n r\u1ed3i: {match.name} ({employee_code_display})"
                if already_seen
                else "Nhận diện thành công",
                "#81e6b0",
            )
            self.result_name.setText(f"Tên: {match.name}")
            self.result_id.setText(
                f"M\u00e3 nh\u00e2n vi\u00ean: {employee_code_display}"
            )
            self.result_score.setText(
                f"Squared L2 (0–4, càng thấp càng giống): {match.squared_l2_distance:.3f}"
            )
            self.result_threshold.setText(f"Ngưỡng squared L2: ≤ {threshold:.2f}")
            self.embedding_status.setText(
                f"Người này đã được nhận diện trong lượt hiện tại · "
                f"squared L2 {match.squared_l2_distance:.3f}"
                if already_seen
                else f"\u0110\u00e3 nh\u1eadn di\u1ec7n {match.name} ({employee_code_display}) \u00b7 "
                f"squared L2 {match.squared_l2_distance:.3f}"
            )

    def _record_access_log(self, match) -> None:
        if self.recognition_service is None:
            return
        try:
            # Squared L2 for normalized 512-D vectors lies in [0, 4]. This is
            # a display similarity score, not a calibrated probability.
            confidence = max(
                0.0,
                min(100.0, (1.0 - match.squared_l2_distance / 4.0) * 100.0),
            )
            database = self.recognition_service.vector_store.database
            database.create_access_log(
                match.employee_id,
                settings.BACKEND_DEVICE_ID,
                round(confidence, 2),
            )
        except Exception as error:
            self.embedding_status.setText(f"Could not save access log locally: {error}")
            return
        self.access_log_created.emit()

    def _embedding_preview(self, result) -> None:
        self._recognition_in_flight = False
        if self.worker is not None:
            self.worker.complete_recognition(False, 0.0)
        self.embedding_status.setText(
            f"Embedding ready · {result.model_name} · {result.vector.size} dimensions"
        )

    def _embedding_error(self, message: str) -> None:
        self._recognition_in_flight = False
        if self.worker is not None:
            self.worker.complete_recognition(False, 0.0)
        self.embedding_error_message = message
        self.embedding_status.setText(f"Embedding unavailable · {message}")

    def _on_antispoof_result(self, result) -> None:
        self.fas_error_message = None
        verdict = "Real" if result.is_real else "Possible spoof"
        self.fas_status.setText(
            f"FAS: {verdict} · real probability {result.real_probability:.2f} "
            f"(threshold {result.real_threshold:.2f})"
        )
        if not result.is_real:
            self._set_result_state(
                "Spoof phát hiện · nhận diện đang tạm dừng", "#ff6b6b"
            )
            self.embedding_status.setText("Recognition paused · possible spoof")
        elif self.result_state.text().startswith("Spoof"):
            self._set_result_state("FAS báo Real · đang chờ kết quả nhận diện")

    def _on_antispoof_error(self, message: str) -> None:
        self.fas_error_message = message
        self.fas_status.setText(f"FAS unavailable · {message}")

    def _on_frame(self, image, detections, quality_result) -> None:
        self.capture_button.setEnabled(True)
        if self.door_open:
            self.camera_status.setText(
                f"Door open; detection paused for {settings.DOOR_OPEN_DURATION_SECONDS:g}s"
            )
            return
        previous_track_id = self.current_track_id
        self.current_face_count = len(detections)
        self.current_track_id = detections[0].track_id if len(detections) == 1 else None
        if (
            self.current_track_id is not None
            and previous_track_id is not None
            and self.current_track_id != previous_track_id
        ):
            self.fas_error_message = None
            self.fas_status.setText("FAS: collecting same-track samples")
        if self.current_face_count == 0:
            if time.monotonic() >= self._result_event_until:
                self._set_result_state("Chờ khuôn mặt trong vùng")
        elif self.current_face_count > 1:
            if time.monotonic() >= self._result_event_until:
                self._set_result_state("Có nhiều mặt · nhận diện tạm dừng", "#f6c177")
        if self.detector_error_message:
            self.camera_status.setText("● Camera live · detector unavailable")
            self.quality_details.clear()
        elif self.detector_available:
            count = len(detections)
            if count == 0:
                message = "No face in zone"
                details = ""
                self.fas_status.setText("FAS: waiting for one face")
            elif count == 1:
                message = "1 face detected"
                if quality_result is None:
                    details = ""
                else:
                    details = quality_result.details
            else:
                message = f"{count} faces detected"
                details = ""
                self.fas_status.setText("FAS: paused · multiple faces in zone")
            self.quality_details.setText(details)
            self.camera_status.setText(f"● Camera live · {message}")

    def _on_preview(self, image) -> None:
        self.camera_view.set_frame(image)

    def _on_guidance_result(self, event) -> None:
        frame_id, timestamp, outcome, track_id, message = event
        if self.door_open:
            return
        self.guidance_aggregator.add(timestamp, outcome, track_id, message)
        if outcome == "ALL_PASS":
            self._recognition_in_flight = True
        if outcome == "NO_FACE":
            self._no_face_since = self._no_face_since or timestamp
            if timestamp - self._no_face_since >= settings.RECOGNITION_SESSION_REARM_SECONDS:
                self.recognized_employee_ids.clear()
        else:
            self._no_face_since = None

    def _update_guidance(self) -> None:
        now = time.monotonic()
        if now < self._result_event_until:
            return
        self.face_guidance.setText(
            self.guidance_aggregator.guidance(
                now, recognizing=self._recognition_in_flight
            )
        )
