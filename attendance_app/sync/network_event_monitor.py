"""Notify the application when Linux reports a network interface change."""

from __future__ import annotations

import logging
import sys
import time

from PyQt6.QtCore import QThread, pyqtSignal

logger = logging.getLogger(__name__)


class NetworkEventMonitor(QThread):
    network_changed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stopping = False

    def stop(self) -> None:
        self._stopping = True
        self.wait(3000)

    def run(self) -> None:
        if not sys.platform.startswith("linux"):
            logger.warning("Automatic network-change notifications are supported on Linux only")
            return

        try:
            from pyroute2 import IPRoute
            from pyroute2.netlink.rtnl import (
                RTMGRP_IPV4_IFADDR,
                RTMGRP_IPV6_IFADDR,
                RTMGRP_LINK,
            )

            groups = RTMGRP_LINK | RTMGRP_IPV4_IFADDR | RTMGRP_IPV6_IFADDR
            last_emit = 0.0
            with IPRoute() as ipr:
                ipr.bind(groups=groups)
                logger.info("Listening for Linux network changes")
                while not self._stopping:
                    messages = ipr.get(timeout=1.0)
                    now = time.monotonic()
                    if messages and now - last_emit >= 1.0:
                        last_emit = now
                        logger.info("Network interface change detected; waking sync queues")
                        self.network_changed.emit()
        except Exception as error:
            if not self._stopping:
                logger.warning("Linux network event listener unavailable: %s", error)
