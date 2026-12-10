"""Servo adapter for the Raspberry Pi access door."""

import logging
from time import sleep
<<<<<<< HEAD
=======

from PyQt6.QtCore import QTimer
>>>>>>> main

logger = logging.getLogger(__name__)


class DoorController:
    def __init__(
        self,
        *,
        enabled: bool,
        gpio_pin: int,
        closed_angle: float,
        open_angle: float,
    ) -> None:
        self.enabled = enabled
        self.gpio_pin = gpio_pin
        self.closed_angle = closed_angle
        self.open_angle = open_angle
        self._servo = None
        self._factory = None
        self._detach_timer = None
        if not enabled:
            logger.info("Door controller disabled by DOOR_ENABLED=false")
            return
        if not 0 <= gpio_pin <= 27:
            raise ValueError("DOOR_SERVO_GPIO must be a BCM GPIO number from 0 to 27.")
        if not 0 <= closed_angle <= 180 or not 0 <= open_angle <= 180:
            raise ValueError("Door servo angles must be between 0 and 180 degrees.")

        try:
            from gpiozero import AngularServo
            from gpiozero.pins.lgpio import LGPIOFactory
        except ImportError as error:
            raise RuntimeError(
                "Door control requires gpiozero and the lgpio backend on Raspberry Pi."
            ) from error

        try:
            self._factory = LGPIOFactory()
            self._servo = AngularServo(
                gpio_pin,
                min_angle=0,
                max_angle=180,
                initial_angle=closed_angle,
                pin_factory=self._factory,
                frame_width=0.020,
                min_pulse_width=0.0005,
                max_pulse_width=0.0025,
            )
            self._detach_timer = QTimer()
            self._detach_timer.setSingleShot(True)
            self._detach_timer.timeout.connect(self._detach_pwm)
            # Let the servo settle at closed before disabling PWM at idle.
            self._detach_timer.start(500)
        except Exception:
            if self._servo is not None:
                self._servo.close()
                self._servo = None
            if self._factory is not None:
                self._factory.close()
                self._factory = None
            raise

        logger.info(
            "Door servo initialized: BCM GPIO %s, closed=%s deg, open=%s deg",
            gpio_pin, closed_angle, open_angle,
        )

    @property
    def available(self) -> bool:
        return self._servo is not None

    def _detach_pwm(self) -> None:
        if self._servo is not None:
            self._servo.value = None
            logger.info("Door servo PWM detached at its current position")

    def open_door(self) -> bool:
        if self._servo is None:
            logger.warning("Door open requested, but servo is unavailable")
            return False
        if self._detach_timer is not None:
            self._detach_timer.stop()
        self._servo.angle = self.open_angle
        logger.info("Door servo commanded open to %s deg", self.open_angle)
        if self._detach_timer is not None:
            self._detach_timer.start(700)
        return True

    def close_door(self) -> None:
        if self._servo is not None:
            if self._detach_timer is not None:
                self._detach_timer.stop()
            self._servo.angle = self.closed_angle
            logger.info("Door servo commanded closed to %s deg", self.closed_angle)
            if self._detach_timer is not None:
                self._detach_timer.start(700)

    def shutdown(self) -> None:
        if self._servo is not None:
            try:
<<<<<<< HEAD
                self._servo.angle = self.closed_angle
                sleep(0.5)
            finally:
                self._servo.close()
                self._servo = None
=======
                if self._detach_timer is not None:
                    self._detach_timer.stop()
                self._servo.angle = self.closed_angle
                sleep(0.5)
                self._servo.value = None
            finally:
                self._servo.close()
                self._servo = None
                if self._factory is not None:
                    self._factory.close()
                    self._factory = None
>>>>>>> main
                logger.info("Door servo GPIO resources released")
