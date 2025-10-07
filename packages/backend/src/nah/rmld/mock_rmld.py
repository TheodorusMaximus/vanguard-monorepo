"""Provides the MockRMLD class, mostly for system testing."""
import logging
import random
import threading
import time

import maverage

from ..devices import Device, WaitFn
from ..echo_server import EchoServer

from . import common
from .rmld import RMLD


logger = logging.getLogger(__name__)


MOCK_SAMPLES_PER_S = 5
MOCK_SELF_TEST_DURATION = 10

BASE_F1 = 10.0
GAS_RISING_DELTA = 10.17
GAS_FALLING_DELTA = -20.33

class MockRMLD(Device):
    """A mock of the RMLD thread to assist in development/testing."""
    def __init__(self, echo_server: EchoServer) -> None:
        """A mock of the RMLD thread to assist in development/testing."""
        self._timestamp_offset = 0  # RMLD Time + timestamp_offset = pi time

        self.measurement_lock = threading.Lock()
        self._fresh_event = threading.Event()
        self._max_gas = 0.0
        self._max_timestamp = 0.0
        self._average = maverage.Simple(common.AVERAGE_PERIOD_S * MOCK_SAMPLES_PER_S)
        self._f1 = BASE_F1

        self.gas = 0.0
        self.delta = GAS_RISING_DELTA

        self._self_test_start = None
        self._self_test_counter = 0
        self._echo_server = echo_server

        self.status = common.STATUS_OKAY

        self._echo_server = echo_server

    def tick(self, wait: WaitFn):
        if self.status == common.STATUS_SELF_TEST:
            current_time = time.time()
            remaining_time = self._self_test_start + MOCK_SELF_TEST_DURATION - current_time
            if remaining_time <= 0:
                if self._self_test_counter < 3:
                    logger.info('Mock self-test passed. Normal log will have more info.')
                    self.status = common.STATUS_OKAY
                else:
                    logger.info('Mock self-test failed. Normal log will have more info.')
                    self.status = common.STATUS_SELF_TEST_ERROR
                    self._self_test_counter = 0
            del current_time
            del remaining_time

        self.gas += self.delta
        if self.gas >= 1000.0:
            self.gas -= self.delta
            self.delta = GAS_FALLING_DELTA
        elif self.gas <= 0:
            self.gas -= self.delta
            self.delta = GAS_RISING_DELTA

        new_timestamp = round(time.time(), 1)
        with self.measurement_lock:
            self._fresh_event.set()
            self._average.input(self.gas)
            if self.gas > self._max_gas:
                self._max_gas = self.gas
                self._max_timestamp = new_timestamp
            self._f1 = BASE_F1 + random.random()

        status_code = common.translate_status(self.status)
        self._echo_server.send_ppmm_data(self.gas, status_code, new_timestamp)

    def start_self_test(self) -> None:
        """Start performing a self-test."""
        self.status = common.STATUS_SELF_TEST
        self._self_test_start = time.time()
        self._self_test_counter += 1
        logger.info('Mock self-test started. (Counter=%d)', self._self_test_counter)

    def close(self) -> None:
        return None  # nothing needs to be done here.

    measurements = RMLD.measurements
    wait_for_fresh_data = RMLD.wait_for_fresh_data
