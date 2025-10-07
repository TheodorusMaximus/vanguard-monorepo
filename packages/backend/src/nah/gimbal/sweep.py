"""Thread for managing the sweep angle of the Gimbal."""
import enum
import math
import logging
import threading
import time

from .basecam import Gimbal

logger = logging.getLogger(__name__)


class Patterns(str, enum.Enum):
    """Algorithms for controlling the sweep motions."""
    def _generate_next_value_(name, start, count, last_values):  # pylint: disable=no-self-argument
        """Used with enum.auto() to automatically assign the name str to the value."""
        return name

    END_TO_END = enum.auto()
    DUMB_SINE = enum.auto()


class Sweeper(threading.Thread):
    """Thread for managing the sweep angle of the Gimbal."""
    def __init__(
            self,
            gimbal: Gimbal,
            total_angle: float,
            period: float,
            pattern: Patterns = Patterns.DUMB_SINE,
            ) -> None:
        self._gimbal = gimbal
        self._total_angle = total_angle
        self._period = period
        self._pattern = pattern

        self._paused = threading.Event()

        super().__init__(name='Sweep Controller', daemon=True)

    def run(self) -> None:
        try:
            while True:
                logger.debug('Sweeper: Loading generator for %s pattern.', self._pattern.name)
                if self._pattern == Patterns.END_TO_END:
                    generator = self._end_to_end_generator()
                elif self._pattern == Patterns.DUMB_SINE:
                    generator = self._dumb_sinusoidal_generator()
                else:
                    raise RuntimeError(f'Unknown pattern provided: {self._pattern:r}')
                self._gimbal.ready.wait()
                error_logged = False
                while not self._paused.is_set():
                    try:
                        (target_angle, duration) = next(generator)
                    except StopIteration:
                        break
                    logger.debug(
                        'Sweeper: target angle %4.1f deg in %05.3fs',
                        target_angle,
                        duration)
                    try:
                        self._gimbal.command_roll_angle(target_angle, duration)
                    except (RuntimeError, TimeoutError):
                        if not error_logged:
                            logger.warning('Sweeper: Failed to command roll angle.')
                            error_logged = True
                    else:
                        error_logged = False
                        time.sleep(duration)
                self._gimbal.command_roll_center()
                time.sleep(0.5)
                self._gimbal.command_restore_rc()
                self._paused.wait()
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.error('Sweeper: unhandled error (%r)', e, exc_info=True)

    def pause(self) -> None:
        """Pause the sweep pattern."""
        self._paused.set()

    def resume(self) -> None:
        """Resume the sweep pattern."""
        self._paused.clear()

    def _end_to_end_generator(self):
        """The most basic type of sweep pattern."""
        while True:
            yield (self._total_angle / 2, self._period / 2)
            yield (-self._total_angle / 2, self._period / 2)

    def _dumb_sinusoidal_generator(self):
        """Generates smooth pattern based on the sine function."""
        command_interval = 0.05
        # angle needs to go from 0 to 2*PI in self._period seconds.
        rad_per_s = 2 * math.pi / self._period
        rad_per_interval = rad_per_s * command_interval
        rad = 0
        while True:
            rad += rad_per_interval
            # NOTE: the following isn't really necessary, but it keeps rad small.
            if rad > 2 * math.pi:
                rad -= 2 * math.pi
            target_angle = math.sin(rad) * (self._total_angle / 2)
            yield (target_angle, command_interval)
