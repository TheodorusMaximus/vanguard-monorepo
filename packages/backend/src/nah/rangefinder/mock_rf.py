"""A mock rangefinder that implements a minimal interface."""

import logging
import random
import threading
import time
from typing import Iterable, Optional

from .message import PeriodicMessage, Responses
from .rf_struct import FEET_PER_METER

from .. import common as nah_common
from ..devices import TimestampedPeriodicMessage
from .. import reporting

logger = logging.getLogger(__name__)


TARGET_HEIGHT_M = 600 / FEET_PER_METER
MAXIMUM_ABS_OFFSET_M = 30
MAXIMUM_ABS_STEP = 1

MAX_HEIGHT = TARGET_HEIGHT_M + MAXIMUM_ABS_OFFSET_M
MIN_HEIGHT = TARGET_HEIGHT_M - MAXIMUM_ABS_OFFSET_M

MIN_TIME_PER_READING = 0.1
MAX_TIME_PER_READING = 0.4
TIME_RANGE_PER_READING = MAX_TIME_PER_READING - MIN_TIME_PER_READING

NO_READINGS_DEFAULT_PERCENT = 1.0
NO_READING_DEFAULT_DURATION_S = 10.0

MAX_READINGS_S = 60
MAX_READINGS = int(MAX_READINGS_S * 1 / MIN_TIME_PER_READING)


class MockRangefinder:
    """A mock rangefinder and its DeviceThread."""

    def __init__(self, report: Optional[reporting.Report] = None):
        self.previous_read = time.time()
        self.distance = 0.0

        self.sd_ready = threading.Event()
        self.sd_ready.set()

        self.periodic_messages_ready = MockEvent(self)

        with nah_common.config:
            self.error_pct = nah_common.config.get_and_ensure(
                'mock_rf_error_pct', NO_READINGS_DEFAULT_PERCENT
            )
            self.error_duration_s = nah_common.config.get_and_ensure(
                'mock_rf_error_dur_s', NO_READING_DEFAULT_DURATION_S
            )

        self.csv_logger = None
        if report is not None:
            self.csv_logger = reporting.CSVDataLogger(
                'rangefinder_0.csv.bz2', MAX_READINGS, 'timestamp distance_m'.split()
            )
            report.register_data_logger(self.csv_logger, 'Rangefinder 0')

    def get_periodic_messages(self) -> Iterable[TimestampedPeriodicMessage]:
        """Get all available periodic messages."""
        readings = []
        current_time = time.time()
        if self.previous_read < current_time and random.random() < self.error_pct / 100.0:
            logger.debug('MockRF: Adding error duration of %f seconds', self.error_duration_s)
            self.previous_read += self.error_duration_s
        while self.previous_read < current_time:
            if self.distance >= 10:
                readings.append(
                    TimestampedPeriodicMessage(
                        timestamp=self.previous_read,
                        message=PeriodicMessage(
                            data_len=None,
                            address=None,
                            command=Responses.MEASUREMENT_RESULT,
                            data=None,
                            checksum=None,
                            distance_m=self.distance,
                        ),
                    )
                )
                if self.csv_logger is not None:
                    self.csv_logger.buffer_data((self.previous_read, self.distance))
            self.previous_read += MIN_TIME_PER_READING + random.random() * TIME_RANGE_PER_READING
            new_offset = MAXIMUM_ABS_STEP * (2 * random.random() - 1)
            new_distance = self.distance + new_offset
            if new_distance > MAX_HEIGHT:
                self.distance -= abs(new_offset)
            elif new_distance < MIN_HEIGHT:
                self.distance += abs(new_offset)
            else:
                self.distance = new_distance
        return readings

    def aiming_laser_on(self, on: bool = True, address: Optional[int] = None) -> None:
        """Mock aiming_laser_on"""

    def continuous_measurements_on(self, on: bool = True, address: Optional[int] = None) -> None:
        """Mock continuous_measurements_on"""

    def get_version(self, address: Optional[int] = None) -> str:  # pylint: disable=unused-argument
        """Mock get_version"""
        return 'MockRangefinder v1'

    def set_address(self, new_address: int, address: Optional[int] = None) -> None:
        """Mock set_address"""

    def start(self) -> None:
        """Now it can mock the DeviceThread too!"""

    def stop(self) -> None:
        """Now it can mock the DeviceThread too!"""


class MockEvent:
    """Mock Event"""

    def __init__(self, mock_rf: MockRangefinder):
        self.mock_rf = mock_rf

    def is_set(self) -> bool:
        """Mock is_set for the MockEvent"""
        return time.time() > self.mock_rf.previous_read

    def wait(self, timeout: Optional[float] = None) -> bool:
        """Needlessly complicated mock wait for MockEvent"""
        current_time = time.time()
        if current_time > self.mock_rf.previous_read:
            return True
        needed_time = self.mock_rf.previous_read - current_time
        if timeout is None or needed_time < timeout:
            time.sleep(needed_time)
            return True
        time.sleep(timeout)
        return False
