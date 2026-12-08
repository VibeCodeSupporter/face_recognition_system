"""Servo adapter for the Raspberry Pi access door."""

import logging
from time import sleep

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
        if not enabled:
            logger.info("Door controller disabled by DOOR_ENABLED=false")
            return
        if not 0 <= gpio_pin <= 27:
            raise ValueError("DOOR_SERVO_GPIO must be a BCM GPIO number from 0 to 27.")
        if not 0 <= closed_angle <= 180 or not 0 <= open_angle <= 180:
            raise ValueError("Door servo angles must be between 0 and 180 degrees.")

        try:
            from gpiozero import AngularServo
        except ImportError as error:
            raise RuntimeError(
                "Door control is enabled but gpiozero is unavailable. Install the app dependencies on Raspberry Pi."
            ) from error

        self._servo = AngularServo(
            gpio_pin,
            min_angle=0,
            max_angle=180,
            initial_angle=closed_angle,
        )
        logger.info(
            "Door servo initialized: BCM GPIO %s, closed=%s°, open=%s°",
            gpio_pin, closed_angle, open_angle,
        )

    @property
    def available(self) -> bool:
        return self._servo is not None

    def open_door(self) -> bool:
        if self._servo is None:
            logger.warning("Door open requested, but servo is unavailable")
            return False
        self._servo.angle = self.open_angle
        logger.info("Door servo commanded open to %s°", self.open_angle)
        return True

    def close_door(self) -> None:
        if self._servo is not None:
            self._servo.angle = self.closed_angle
            logger.info("Door servo commanded closed to %s°", self.closed_angle)

    def shutdown(self) -> None:
        if self._servo is not None:
            try:
                self._servo.angle = self.closed_angle
                sleep(0.5)
            finally:
                self._servo.close()
                self._servo = None
                logger.info("Door servo GPIO resources released")
