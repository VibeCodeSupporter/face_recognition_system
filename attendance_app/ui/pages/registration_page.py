from __future__ import annotations

from PyQt6.QtCore import QTimer, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (
    QBoxLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QProgressBar, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from camera.frame_worker import FrameWorker
from config import settings
from registration.registration_flow import RegistrationFrameStatus
from registration.registration_session import RegistrationSession
from registration.registration_service import RegistrationService
from sync.enrollment_sync import EnrollmentSyncWorker, prepare_enrollment_sync_jobs
from ui.widgets.camera_view import CameraView


class RegistrationPage(QWidget):
    """Qt presentation for the registration flow; capture gates live elsewhere."""

    back_requested = pyqtSignal()

    def __init__(self, registration_service: RegistrationService, parent=None) -> None:
        super().__init__(parent)
        self.registration_service = registration_service
        self.session = RegistrationSession(registration_service)
        self.worker: FrameWorker | None = None
        self.enrollment_sync_worker: EnrollmentSyncWorker | None = None
        self._enrollment_sync_requested = False
        self.enrollment_started = False
        self.token_verified = False
        self._build_ui()
        self._refresh_step()
        # Resume enrollment uploads left in the local outbox by an earlier run.
        QTimer.singleShot(0, self._start_enrollment_sync)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)
        heading = QHBoxLayout()
        title_block = QVBoxLayout()
        title = QLabel("Register a face")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Capture five pose samples; the local gallery uses their mean embedding")
        subtitle.setObjectName("mutedText")
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        heading.addLayout(title_block)
        heading.addStretch()
        self.back_button = QPushButton("Back to recognition")
        self.back_button.setObjectName("primaryButton")
        self.back_button.clicked.connect(self._back_to_recognition)
        heading.addWidget(self.back_button)
        layout.addLayout(heading)

        self.token_panel = QWidget()
        self.token_panel.setMinimumHeight(0)
        self.token_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        token_panel_layout = QVBoxLayout(self.token_panel)
        token_panel_layout.addStretch(1)
        token_card = QWidget()
        token_card.setObjectName("registrationTokenCard")
        token_card.setMaximumWidth(520)
        token_card.setStyleSheet(
            "QWidget#registrationTokenCard { background: #151d28; "
            "border: 1px solid #2c3745; border-radius: 16px; }"
        )
        token_layout = QVBoxLayout(token_card)
        token_layout.setContentsMargins(16, 14, 16, 14)
        token_layout.setSpacing(8)
        token_title = QLabel("X\u00e1c th\u1ef1c phi\u00ean \u0111\u0103ng k\u00fd")
        token_title.setObjectName("pageTitle")
        token_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        token_layout.addWidget(token_title)
        token_hint = QLabel("Nh\u1eadp m\u00e3 nh\u00e2n vi\u00ean c\u00f3 phi\u00ean \u0111\u0103ng k\u00fd c\u00f2n h\u1ea1n.")
        token_hint.setObjectName("mutedText")
        token_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        token_hint.setWordWrap(True)
        token_layout.addWidget(token_hint)
        self.token_input = QLineEdit()
        self.token_input.setPlaceholderText("M\u00e3 nh\u00e2n vi\u00ean (v\u00ed d\u1ee5 NV001)")
        self.token_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.token_input.setMinimumHeight(42)
        self.token_input.setStyleSheet(
            "QLineEdit { background: #0c1118; border: 1px solid #52647a; "
            "border-radius: 10px; padding: 8px 14px; font-size: 21px; }"
            "QLineEdit:focus { border: 2px solid #3978f6; }"
        )
        self.token_input.returnPressed.connect(self._verify_token)
        token_layout.addWidget(self.token_input)
        self.verify_token_button = QPushButton("X\u00e1c th\u1ef1c m\u00e3 nh\u00e2n vi\u00ean")
        self.verify_token_button.setObjectName("primaryButton")
        self.verify_token_button.setMinimumHeight(40)
        self.verify_token_button.clicked.connect(self._verify_token)
        token_layout.addWidget(
            self.verify_token_button, alignment=Qt.AlignmentFlag.AlignHCenter
        )
        self.token_status = QLabel("\u0110ang ch\u1edd phi\u00ean \u0111\u0103ng k\u00fd t\u1eeb BE qua WebSocket...")
        self.token_status.setObjectName("mutedText")
        self.token_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        token_layout.addWidget(self.token_status)
        token_panel_layout.addWidget(token_card, alignment=Qt.AlignmentFlag.AlignHCenter)
        token_panel_layout.addStretch(1)
        layout.addWidget(self.token_panel, 1)

        self.camera_view = CameraView()
        layout.addWidget(self.camera_view, 1)
        self.step_label = QLabel()
        self.step_label.setObjectName("faceGuidance")
        self.step_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.step_label)
        self.instruction = QLabel()
        self.instruction.setObjectName("mutedText")
        self.instruction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.instruction)
        self.progress = QProgressBar()
        self.progress.setRange(0, len(self.session.POSES))
        layout.addWidget(self.progress)

        self.guidance = QLabel("Đưa một khuôn mặt vào vùng giữa.")
        self.guidance.setObjectName("faceGuidance")
        self.guidance.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.guidance)
        self.quality_details = QLabel("")
        self.quality_details.setObjectName("mutedText")
        self.quality_details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.quality_details)
        self.embedding_status = QLabel("Đang chờ enrollment.")
        self.embedding_status.setObjectName("mutedText")
        self.embedding_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.embedding_status)
        self.fas_status = QLabel("FAS: waiting for model")
        self.fas_status.setObjectName("mutedText")
        self.fas_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.fas_status)

        actions = QHBoxLayout()
        actions.addStretch()
        self.reset_button = QPushButton("Reset enrollment")
        self.reset_button.clicked.connect(self._reset_enrollment)
        actions.addWidget(self.reset_button)
        layout.addLayout(actions)
        self._heading_layout = heading
        self._actions_layout = actions
        self._gated_widgets = (
            self.camera_view,
            self.step_label,
            self.instruction,
            self.progress,
            self.guidance,
            self.quality_details,
            self.embedding_status,
            self.fas_status,
            self.reset_button,
        )
        self._set_token_verified(False)

    def _set_token_verified(self, verified: bool) -> None:
        self.token_verified = verified
        self.token_panel.setVisible(not verified)
        for widget in self._gated_widgets:
            widget.setVisible(verified)

    def on_registration_session_received(self, session: dict) -> None:
        if not self.token_verified:
            employee_code = str(session.get("user_code", "")).strip()
            if employee_code:
                self.token_status.setText(
                    f"\u0110\u00e3 nh\u1eadn phi\u00ean cho m\u00e3 nh\u00e2n vi\u00ean {employee_code}. Nh\u1eadp m\u00e3 \u0111\u1ec3 m\u1edf capture."
                )
            else:
                self.token_status.setText(
                    "\u0110\u00e3 l\u01b0u phi\u00ean \u0111\u0103ng k\u00fd; kh\u00f4ng l\u1ea5y \u0111\u01b0\u1ee3c m\u00e3 nh\u00e2n vi\u00ean t\u1eeb BE."
                )

    @pyqtSlot(str)
    def on_registration_session_cancelled(self, session_id: str) -> None:
        """Abort active registration and return to recognition when backend cancels/deletes the session."""
        if not self.isVisible():
            return
        active_id = str(getattr(self.session, "session_id", "") or "").strip()
        if self.token_verified and active_id and active_id != session_id.strip():
            return
        self.enrollment_started = False
        self._back_to_recognition()
        QMessageBox.information(
            self.window(),
            "Phiên đã bị hủy",
            "Phiên đăng ký khuôn mặt đã bị hủy hoặc xóa từ hệ thống.",
        )

    @pyqtSlot()
    def _start_enrollment_sync(self) -> None:
        if self.enrollment_sync_worker is not None and self.enrollment_sync_worker.isRunning():
            self._enrollment_sync_requested = True
            return
        database = self.registration_service.vector_store.database
        try:
            jobs = prepare_enrollment_sync_jobs(database)
        except Exception as error:
            self.token_status.setText(f"Could not prepare enrollment sync: {error}")
            return
        if not jobs:
            return
        self.enrollment_sync_worker = EnrollmentSyncWorker(jobs, self)
        self.enrollment_sync_worker.finished_with_result.connect(self._on_enrollment_sync_finished)
        self.enrollment_sync_worker.start()
        if not self.token_verified:
            self.token_status.setText(f"Syncing {len(jobs)} enrollment(s) to BE...")

    def _on_enrollment_sync_finished(self, result: dict) -> None:
        database = self.registration_service.vector_store.database
        for session_id in result.get("synced", []):
            database.complete_registration_sync(session_id, settings.BACKEND_DEVICE_ID)
        errors = result.get("errors", [])
        if errors:
            message = (
                "Enrollment is saved locally, but upload to BE failed. "
                "It is marked as not yet synced for a later network sync.\n\n"
                f"{errors[0]}"
            )
            self.token_status.setText(message.replace("\n", " "))
            QMessageBox.warning(self, "BE upload failed", message)
        elif result.get("synced"):
            self.token_status.setText(
                f"Synced {len(result['synced'])} enrollment(s) to BE; sessions marked completed."
            )
        if self._enrollment_sync_requested:
            self._enrollment_sync_requested = False
            QTimer.singleShot(0, self._start_enrollment_sync)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        compact = self.width() < 760
        direction = (
            QBoxLayout.Direction.TopToBottom
            if compact
            else QBoxLayout.Direction.LeftToRight
        )
        self._heading_layout.setDirection(direction)
        self._actions_layout.setDirection(direction)
        margin = 12 if compact else 20
        self.layout().setContentsMargins(
            margin, 10 if compact else 16, margin, 10 if compact else 16
        )
        self.layout().setSpacing(6 if compact else 8)
        if self.height() < 620:
            self.layout().setContentsMargins(8, 6, 8, 6)
            self.layout().setSpacing(4)

    def start_camera(self) -> None:
        if not self.token_verified:
            self.camera_view.setText("Nh\u1eadp m\u00e3 nh\u00e2n vi\u00ean c\u00f3 phi\u00ean \u0111\u0103ng k\u00fd c\u00f2n hi\u1ec7u l\u1ef1c \u0111\u1ec3 ti\u1ebfp t\u1ee5c.")
            return
        if not self.enrollment_started:
            return
        self._start_camera_worker()

    def _start_camera_worker(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        pose = self.session.current_pose
        if pose is None:
            return
        self.worker = FrameWorker(registration_mode=True, required_pose=pose)
        self.worker.preview_worker.frame_ready.connect(self._on_preview)
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.guidance_result.connect(self._on_guidance_result)
        self.worker.camera_error.connect(self._camera_error)
        self.worker.detector_error.connect(self._detector_error)
        self.worker.embedding_ready.connect(self._on_embedding)
        self.worker.embedding_error.connect(self._on_embedding_error)
        self.worker.antispoof_result.connect(self._on_antispoof_result)
        self.worker.antispoof_error.connect(self._on_antispoof_error)
        self.worker.start()

    def stop_camera(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(2000)

    def _refresh_step(self, captured_pose: str | None = None) -> None:
        self.progress.setValue(len(self.session.samples))
        self.fas_status.setText("FAS: waiting for one eligible face")
        self.guidance.setText("Đang kiểm tra khuôn mặt…")
        if self.session.complete:
            self.step_label.setText("Đã thu đủ 5 tư thế")
            self.instruction.setText("Đang lưu embedding vào local gallery…")
            return
        _, label, instruction = self.session.POSES[len(self.session.samples)]
        self.step_label.setText(
            f"Tư thế {len(self.session.samples) + 1}/{len(self.session.POSES)} · {label}"
        )
        self.instruction.setText(instruction)
        self.embedding_status.setText(
            f"Đã ghi mẫu {captured_pose}; chuyển sang {label}." if captured_pose
            else "Đang chờ ảnh đạt chất lượng để tự chụp."
        )

    def _verify_token(self) -> None:
        employee_code = self.token_input.text().strip()
        if not employee_code:
            self.token_status.setText("Nh\u1eadp m\u00e3 nh\u00e2n vi\u00ean.")
            self.token_input.setFocus()
            return
        if not settings.BACKEND_DEVICE_ID:
            self.token_status.setText("BACKEND_DEVICE_ID is not configured.")
            return

        database = self.registration_service.vector_store.database
        session = database.get_pending_registration_session_by_employee_code(
            employee_code, settings.BACKEND_DEVICE_ID
        )
        if session is None:
            self.token_status.setText(
                "M\u00e3 nh\u00e2n vi\u00ean kh\u00f4ng c\u00f3 phi\u00ean pending tr\u00ean device n\u00e0y ho\u1eb7c phi\u00ean \u0111\u00e3 h\u1ebft h\u1ea1n."
            )
            self.token_input.selectAll()
            self.token_input.setFocus()
            return
        user_id = session["user_id"]
        if self.registration_service.employee_id_exists(user_id):
            self.token_status.setText("This user is already enrolled locally.")
            self.token_input.selectAll()
            self.token_input.setFocus()
            return

        local_name = session.get("employee_name") or f"User {user_id[:8]}"
        self.session.begin(
            user_id,
            local_name,
            session_id=session["id"],
            employee_code=session.get("employee_code", ""),
        )
        self.enrollment_started = True
        self._set_token_verified(True)
        self.back_button.setEnabled(False)
        self.guidance.setText("Session confirmed. Starting capture...")
        self.camera_view.setText("Starting camera and models...")
        self._start_camera_worker()

    def _on_frame(self, image, detections, result) -> None:
        if not detections:
            self.quality_details.clear()
            self.fas_status.setText("FAS: waiting for one face")
            return
        if len(detections) > 1:
            self.quality_details.clear()
            self.fas_status.setText("FAS: paused · multiple faces in zone")
            return
        if not isinstance(result, RegistrationFrameStatus):
            return

        if result.quality is not None:
            self.quality_details.setText(result.quality.details)
        elif result.yaw is not None and result.pitch is not None:
            self.quality_details.setText(
                f"Pose: yaw {result.yaw:+.0f}°, pitch {result.pitch:+.0f}°"
            )

    def _on_preview(self, image) -> None:
        self.camera_view.set_frame(image)

    def _on_guidance_result(self, event) -> None:
        _frame_id, _timestamp, outcome, _track_id, message = event
        if outcome == "NO_FACE":
            text = "Đưa một khuôn mặt vào vùng giữa."
        elif outcome == "MULTIPLE_FACES":
            text = "Chỉ để một người trong vùng nhận diện."
        elif outcome == "ALL_PASS":
            text = "Đạt kiểm tra, đang lưu mẫu…"
        elif outcome == "ERROR":
            text = message or "Pipeline gặp lỗi kỹ thuật; vui lòng kiểm tra log."
        else:
            text = message
        if text:
            self.guidance.setText(text)

    def _on_embedding(self, result) -> None:
        if self.session.complete:
            return
        try:
            captured_pose, saved_path = self.session.accept(result)
        except Exception as error:
            self.stop_camera()
            QMessageBox.warning(self, "Registration failed", str(error))
            self.guidance.setText(f"Chưa lưu được mẫu cuối: {error}.")
            if self.enrollment_started:
                self._start_camera_worker()
            return
        if self.session.complete:
            database = self.registration_service.vector_store.database
            database.queue_registration_sync(
                self.session.session_id,
                self.session.employee_id,
                settings.BACKEND_DEVICE_ID,
            )
            database.delete_registration_session(
                self.session.session_id, settings.BACKEND_DEVICE_ID
            )
            self._refresh_step(captured_pose)
            self.stop_camera()
            QMessageBox.information(
                self, "Registration complete",
                f"{self.session.name} ({self.session.employee_id}) was saved locally with one mean embedding.\n"
                f"Five aligned pose images: {saved_path}",
            )
            self.session.reset()
            self.token_input.clear()
            self.enrollment_started = False
            self.back_button.setEnabled(True)
            self.reset_button.setEnabled(True)
            self._set_token_verified(False)
            self.token_status.setText("Saved locally; sending embedding and frontal image to BE...")
            self._start_enrollment_sync()
            self._refresh_step()
            return
        self._refresh_step(captured_pose)
        if self.worker is not None:
            self.worker.set_required_pose(self.session.current_pose)

    def _on_embedding_error(self, message: str) -> None:
        self.embedding_status.setText(f"Embedding unavailable · {message}")

    def _on_antispoof_result(self, result) -> None:
        verdict = "Real" if result.is_real else "Possible spoof"
        self.fas_status.setText(
            f"FAS: {verdict} · real probability {result.real_probability:.2f} "
            f"(threshold {result.real_threshold:.2f})"
        )

    def _on_antispoof_error(self, message: str) -> None:
        self.fas_status.setText(f"FAS unavailable · {message}")

    def _reset_enrollment(self) -> None:
        session_id = self.session.session_id
        user_id = self.session.employee_id
        local_name = self.session.name
        employee_code = self.session.employee_code
        if not session_id or not user_id:
            return
        self.stop_camera()
        self.session.begin(
            user_id, local_name, session_id=session_id, employee_code=employee_code
        )
        self.enrollment_started = True
        self._refresh_step()
        self.camera_view.setText("Restarting capture for the same session...")
        self._start_camera_worker()

    def _camera_error(self, message: str) -> None:
        self.guidance.setText(message)

    def _back_to_recognition(self) -> None:
        if self.enrollment_started:
            return
        self.stop_camera()
        self.session.reset()
        self.enrollment_started = False
        self.token_input.clear()
        self.token_status.setText("Nh\u1eadp m\u00e3 nh\u00e2n vi\u00ean c\u00f3 phi\u00ean pending \u0111\u1ec3 x\u00e1c th\u1ef1c.")
        self._set_token_verified(False)
        self.back_requested.emit()

    def _detector_error(self, message: str) -> None:
        self.guidance.setText(f"Face detector unavailable: {message}")
