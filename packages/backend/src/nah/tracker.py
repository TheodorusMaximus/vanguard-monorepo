"""Pipeline Tracker"""

import logging
from time import time

from .airplane import Airplane
from . import common
from .gimbal import Gimbal
from .pipeline import Pipeline

logger = logging.getLogger(__name__)


class Tracker:
    """Perform Pipeline Tracking"""

    def __init__(self, airplane: Airplane, gimbal: Gimbal, pipeline: Pipeline) -> None:
        self._airplane = airplane
        self._gimbal = gimbal
        self._pipeline = pipeline

        self._enabled: bool = common.config.get_and_ensure('track_pipeline', False)
        self._timeout: float = common.config.get_and_ensure('track_timeout', 5.0)

        self._automatic_control: bool = False
        self._prev_angle: float = 0.0
        self._time: float = 0.0

    def perform(self) -> None:
        """Determine if tracking is necessary and coordinate it.

        NOTE: Airplane.laser_coord() must be called before this function.
        """
        if not self._enabled:
            return
        crossings = self._pipeline.find_crossings(
            self._airplane.laser_coord_0_roll, self._airplane.tracking
        )
        angles = [self._airplane.find_laser_angle(crossing) for crossing in crossings]
        angles = [angle for angle in angles if angle is not None]
        if angles:
            angle = self._choose_angle(angles)
            self._set_angle(angle)
        else:
            self._default()

    def _choose_angle(self, angles: list[float]) -> float:
        if len(angles) == 1:
            return angles[0]
        # Choose the angle closest to the previous.
        new_angle = self._prev_angle
        new_error = float('infinity')
        for angle in angles:
            error = abs(new_angle - angle)
            if error < new_error:
                new_error = error
                new_angle = angle
        return new_angle

    def _set_angle(self, angle: float) -> None:
        self._gimbal.command_roll_angle(angle, duration=0.4)
        self._time = time()
        self._prev_angle = angle
        if not self._automatic_control:
            logger.info('Automatic tracking active.')
            self._automatic_control = True

    def _default(self) -> None:
        """Command the gimbal when no tracking is available."""
        elapsed_time = time() - self._time
        if elapsed_time > 2 * self._timeout:
            if self._automatic_control:
                logger.info('Automatic control relinquished.')
                self._gimbal.command_restore_rc()
                self._automatic_control = False
        elif elapsed_time > self._timeout:
            self._gimbal.command_roll_center()
        else:
            new_angle = (1 - elapsed_time / self._timeout) * self._prev_angle
            self._gimbal.command_roll_angle(new_angle, duration=0.4)
