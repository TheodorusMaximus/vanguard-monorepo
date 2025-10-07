"""Keeps track of total runtime of the system from object creation to teardown."""
import datetime
import logging
import time

from .. import common as nah_common

logger = logging.getLogger(__name__)


CONFIG_KEY = 'runtime_hours'


class RuntimeLogger:
    """Store total runtime to the logs."""

    def __init__(self):
        self._start_time = time.monotonic()
        self._runtime_hours = nah_common.config.get_and_ensure(CONFIG_KEY, 0.0)
        logger.info('Total runtime hours: %0.2f', self._runtime_hours)

    def update(self) -> None:
        """Updates time in config file and prints a message to the log."""
        current_time = time.monotonic()
        from_start = datetime.timedelta(seconds=current_time - self._start_time)
        session_hours = from_start / datetime.timedelta(hours=1)
        total_hours = self._runtime_hours + session_hours
        nah_common.config[CONFIG_KEY] = total_hours
        logger.info('Updating runtime hours.  Total=%0.2f  Session=%0.2f',
                    total_hours, session_hours)

    def total_hours(self) -> float:
        """Get total runtime hours, but do not update."""
        current_time = time.monotonic()
        from_start = datetime.timedelta(seconds=current_time - self._start_time)
        session_hours = from_start / datetime.timedelta(hours=1)
        return self._runtime_hours + session_hours
