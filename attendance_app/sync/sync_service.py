"""WebSocket-driven registration session synchronization for the device."""

from __future__ import annotations

import asyncio
import json
import logging
from urllib.parse import urlsplit, urlunsplit

import httpx
from PyQt6.QtCore import QObject, QThread, pyqtSignal

from config import settings
from storage.database import FaceDatabase

logger = logging.getLogger(__name__)


def _websocket_base_url(http_url: str) -> str:
    parsed = urlsplit(http_url.rstrip("/"))
    scheme = {"http": "ws", "https": "wss"}.get(parsed.scheme)
    if not scheme:
        raise ValueError("BACKEND_BASE_URL must use http or https")
    return urlunsplit((scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


class DeviceWebSocketWorker(QThread):
    new_session_received = pyqtSignal(dict)
    pending_sessions_snapshot = pyqtSignal(list)
    session_status_changed = pyqtSignal(dict)
    connection_status = pyqtSignal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._running = True
        self.device_id = settings.BACKEND_DEVICE_ID.strip()
        base_url = _websocket_base_url(settings.BACKEND_BASE_URL)
        self.ws_url = f"{base_url}/api/v1/ws/devices/{self.device_id}"
        self.api_url = settings.BACKEND_BASE_URL.rstrip("/")
        self.headers = {"x-api-key": settings.BACKEND_API_KEY}

    def run(self) -> None:
        asyncio.run(self._ws_loop())

    async def _enrich_session(
        self, session: dict, client: httpx.AsyncClient
    ) -> dict:
        session = dict(session)
        user_id = str(session.get("user_id", "")).strip()
        if user_id and not session.get("user_code"):
            try:
                response = await client.get(
                    f"{self.api_url}/api/v1/users/{user_id}"
                )
                response.raise_for_status()
                body = response.json()
                user = body.get("data", {}) if isinstance(body, dict) else {}
                if isinstance(user, dict):
                    session["user_code"] = user.get("user_code", "")
                    session["full_name"] = user.get("full_name", "")
            except Exception as error:
                logger.warning("Could not load user code for session %s: %s", session.get("id"), error)
        return session

    async def _deliver_session(
        self, session: dict, client: httpx.AsyncClient
    ) -> None:
        session = await self._enrich_session(session, client)
        if str(session.get("device_id", "")) != self.device_id:
            return
        if session.get("status") != "pending":
            return
        self.new_session_received.emit(session)

    async def _load_pending_sessions(self, client: httpx.AsyncClient) -> None:
        """One-shot reconnect backfill; live updates arrive over the WebSocket."""
        try:
            response = await client.get(
                f"{self.api_url}/api/v1/registration-sessions",
                params={
                    "status": "pending", "device_id": self.device_id,
                    "limit": 100, "offset": 0,
                },
            )
            response.raise_for_status()
            body = response.json()
            data = body.get("data", {}) if isinstance(body, dict) else {}
            items = data.get("items", []) if isinstance(data, dict) else []
            sessions = []
            for session in items:
                if not isinstance(session, dict):
                    continue
                session = await self._enrich_session(session, client)
                if (
                    str(session.get("device_id", "")) == self.device_id
                    and session.get("status") == "pending"
                ):
                    sessions.append(session)
            self.pending_sessions_snapshot.emit(sessions)
        except Exception as error:
            logger.warning("Could not backfill pending registration sessions: %s", error)

    async def _ws_loop(self) -> None:
        import websockets

        retry_seconds = 1
        async with httpx.AsyncClient(
            headers=self.headers, timeout=10.0
        ) as client:
            while self._running:
                try:
                    logger.info("Connecting to device WebSocket %s", self.ws_url)
                    async with websockets.connect(
                        self.ws_url, ping_interval=20, ping_timeout=20
                    ) as ws:
                        self.connection_status.emit(True)
                        retry_seconds = 1
                        logger.info("Connected to registration trigger WebSocket")
                        await self._load_pending_sessions(client)
                        while self._running:
                            try:
                                raw_message = await asyncio.wait_for(
                                    ws.recv(), timeout=5.0
                                )
                            except asyncio.TimeoutError:
                                continue
                            try:
                                data = json.loads(raw_message)
                            except (TypeError, json.JSONDecodeError):
                                logger.warning("Ignoring malformed WebSocket message")
                                continue
                            event = data.get("event") if isinstance(data, dict) else None
                            if event == "NEW_REGISTRATION_SESSION":
                                session = data.get("session", {})
                                if isinstance(session, dict):
                                    await self._deliver_session(session, client)
                            elif event in {"SESSION_FINALIZED", "SESSION_CANCELLED"}:
                                session = data.get("session", {})
                                if (
                                    isinstance(session, dict)
                                    and str(session.get("device_id", "")) == self.device_id
                                ):
                                    self.session_status_changed.emit(session)
                except Exception as error:
                    self.connection_status.emit(False)
                    logger.warning(
                        "Device WebSocket disconnected: %s; reconnecting in %ss",
                        error, retry_seconds,
                    )
                    for _ in range(retry_seconds * 2):
                        if not self._running:
                            break
                        await asyncio.sleep(0.5)
                    retry_seconds = min(retry_seconds * 2, 30)

    def stop(self) -> None:
        self._running = False
        self.wait(7000)


class DeviceSyncService(QObject):
    new_session_triggered = pyqtSignal(dict)
    connection_changed = pyqtSignal(bool)

    def __init__(
        self, database: FaceDatabase, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.database = database
        self.ws_worker = DeviceWebSocketWorker(self)
        self.ws_worker.new_session_received.connect(self._on_new_session)
        self.ws_worker.pending_sessions_snapshot.connect(self._on_pending_sessions_snapshot)
        self.ws_worker.session_status_changed.connect(self._on_session_status_changed)
        self.ws_worker.connection_status.connect(self.connection_changed)

    def start(self) -> None:
        if settings.BACKEND_API_KEY and settings.BACKEND_DEVICE_ID and not self.ws_worker.isRunning():
            self.ws_worker.start()
        elif not settings.BACKEND_API_KEY or not settings.BACKEND_DEVICE_ID:
            logger.warning("Set BACKEND_API_KEY and BACKEND_DEVICE_ID to enable registration WebSocket")

    def stop(self) -> None:
        if self.ws_worker.isRunning():
            self.ws_worker.stop()

    def _on_pending_sessions_snapshot(self, sessions: list) -> None:
        try:
            self.database.cache_pending_registration_sessions(
                sessions, settings.BACKEND_DEVICE_ID
            )
        except Exception:
            logger.exception("Could not refresh cached pending registration sessions")
            return
        for session in sessions:
            self.new_session_triggered.emit(session)

    def _on_session_status_changed(self, session: dict) -> None:
        try:
            self.database.update_registration_session_status(
                str(session.get("id", "")),
                settings.BACKEND_DEVICE_ID,
                str(session.get("status", "")),
            )
        except Exception:
            logger.exception("Could not update cached registration session status")

    def _on_new_session(self, session: dict) -> None:
        try:
            cached = self.database.cache_registration_session(
                session, settings.BACKEND_DEVICE_ID
            )
        except Exception:
            logger.exception("Could not cache registration session")
            return
        if cached:
            self.new_session_triggered.emit(session)
