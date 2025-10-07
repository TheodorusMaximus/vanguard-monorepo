"""The RMLD class to be used with the RMLDThread."""
from collections import deque
import logging
import threading
import time
from typing import Callable, Optional

import maverage
import serial
from serial.tools import list_ports

from . import common

from .. import common as nah_common
from ..devices import Device, WaitFn
from ..echo_server import EchoServer
from ..reporting import Report, DataLogger, CSVDataLogger


logger = logging.getLogger(__name__)


SAMPLES_PER_S = 10
FIELDS_LENGTH = 24
TIMEOUT_DURATION = 3
RETRY_CONNECTION_DELAY = 5.0

END_DATA_MESSAGE = b'\r\n'
END_DATA_MESSAGE_STR = '\r\n'

SELF_TEST_PASSED = 0x8000_0000
SELF_TEST_FAILED = 0x4000_0000

State = Callable[[WaitFn], Optional['State']]


class RMLD(Device):  # pylint: disable=too-many-instance-attributes
    """Gets and exposes new gas measurements from the RMLD serial device."""
    def __init__(self, report: Report, echo_server: EchoServer) -> None:
        """Gets and exposes new gas measurements from the RMLD serial device."""
        self._serial = None
        self._device_serial_number: Optional[str] = nah_common.config.get('rmld_sn', None)
        if self._device_serial_number is not None:
            logger.info(
                'RMLD: Specifically looking for device with SN:%s', self._device_serial_number)

        self._timeout_end = None

        self._extra_data = b''
        # Only keep up to five second's worth of readings
        self._lines = deque([], 5*SAMPLES_PER_S)

        self._timestamp_offset = 0  # RMLD Time + _timestamp_offset = pi time

        self.measurement_lock = threading.Lock()
        self._fresh_event = threading.Event()
        self._max_gas = common.ERROR_GAS_MEASUREMENT
        self._max_timestamp = 0.0  # already offset by self.timestamp_offset
        self._average = maverage.Simple(common.AVERAGE_PERIOD_S * SAMPLES_PER_S)
        self._f1 = 0.0

        self._state: State = self._state_initial
        self.status = common.STATUS_NOT_CONNECTED

        self._self_test_required = False
        self._self_test_start = time.time()

        self._echo_server = echo_server
        self._raw_data_logger = DataLogger('raw_data.txt.bz2', 60 * SAMPLES_PER_S)
        report.register_data_logger(self._raw_data_logger, 'Raw RMLD')
        self._csv_logger = CSVDataLogger(
            'rmld_data.csv.bz2', 60 * SAMPLES_PER_S, 'time,ppmm'.split(','))
        report.register_data_logger(self._csv_logger, 'RMLD Gas Measurements')

    def tick(self, wait: WaitFn) -> None:
        try:
            next_state = self._state(wait)
            if next_state is not None:
                logger.info('RMLD: New %s', self._state.__doc__)
                self._state = next_state
        except OSError:
            logger.exception('RMLD: RMLD disconnected, attempting to recover.')
            self._state = self._state_recover_and_retry
            self.status = common.STATUS_NOT_CONNECTED
        except Exception as e:  # pylint: disable=invalid-name,broad-except
            logger.exception('RMLD: Task failed with exception. Trying to recover...')
            self._state = self._state_recover_and_retry
            self.status = common.STATUS_UNKNOWN_ERROR
            print('RMLD: Task failed with exception', repr(e))

    def close(self) -> None:
        if self._serial is not None:
            self.status = common.STATUS_STOPPED
            self._serial.write(b'd 0' + END_DATA_MESSAGE)
            self._serial.close()
            self._serial = None

    def _state_initial(self, _wait: WaitFn) -> Optional[State]:
        """State: Initial"""
        return self._state_find_and_open_serial_port

    def _state_find_and_open_serial_port(self, wait: WaitFn) -> Optional[State]:
        """State: Find and Open Serial Port"""
        ports = list_ports.comports()
        # Try ports matching HW ID 10C4:EA60 first.
        ports.sort(key=lambda port: port.hwid=='10C4:EA60', reverse=True)
        if not ports:
            wait(RETRY_CONNECTION_DELAY)
            return None
        connected = False
        if self._device_serial_number is not None:
            try:
                # NOTE: Assumes serial numbers are unique. Stops at first match.
                for port in ports:
                    if port.serial_number == self._device_serial_number:
                        serial_ = serial.Serial(
                            port.device,
                            baudrate=115200,
                            bytesize=serial.EIGHTBITS,
                            stopbits=serial.STOPBITS_ONE,
                            timeout=TIMEOUT_DURATION,
                            exclusive=True,
                        )
                        connected = True
                        break
            except serial.serialutil.SerialException:
                # Failed to connect. Poll the other serial ports.
                pass
        if not connected:
            query_message = END_DATA_MESSAGE + b'd 0' + END_DATA_MESSAGE
            for port in ports:
                try:
                    serial_ = serial.Serial(
                        port.device,
                        baudrate=115200,
                        bytesize=serial.EIGHTBITS,
                        stopbits=serial.STOPBITS_ONE,
                        timeout=TIMEOUT_DURATION,
                        exclusive=True,
                    )
                except serial.serialutil.SerialException:
                    continue
                serial_.write(query_message)
                wait(0.1)
                response_ = serial_.read_all()
                if b'Stream -> 0' not in response_:
                    serial_.close()
                    continue
                self._device_serial_number = port.serial_number
                nah_common.config['rmld_sn'] = port.serial_number
                break
            else:
                # None of the ports were good.
                wait(RETRY_CONNECTION_DELAY)
                return None
        self._serial = serial_
        logger.info('RMLD: Connected (Serial Number: %s)', port.serial_number)
        return self._state_enable_and_clear_buffer

    def _state_enable_and_clear_buffer(self, wait: WaitFn) -> Optional[State]:
        """State: Enable and Clear Buffer"""
        self._serial.reset_output_buffer()
        self._serial.write(END_DATA_MESSAGE)
        self._serial.write(b'd 0' + END_DATA_MESSAGE)
        time.sleep(0.1)
        _ = self._serial.read_all()  # flush the port, saving the value as _ for debugging..
        logger.debug('RMLD: cleared data = %r', _)
        self._serial.write(b'd 1' + END_DATA_MESSAGE)

        # Clear existing data
        self._timeout_end = None
        self._extra_data = b''
        self._lines.clear()

        # Calculate the timestamp offset
        rmld_time = None
        for _attempt in range(2 * SAMPLES_PER_S):
            self._get_lines()
            pi_time = time.time()
            while self._lines:
                raw_line:bytes = self._lines.popleft()
                try:
                    rmld_time = self._process_timestamp(raw_line)
                except ValueError as e:
                    logger.debug('RMLD: Incoming data without timestamp: %r', e.args[1])
                    continue
            if rmld_time is not None:
                break
            wait(1 / SAMPLES_PER_S)  # time per one sample
        else:
            logger.warning('RMLD: Failed to calculate timestamp offset.')
            return None
        self._timestamp_offset = pi_time - rmld_time
        logger.info('RMLD Calculated time-offset: %s', self._timestamp_offset)
        # Send a version request. The result will be logged as invalid data received.
        self._serial.write(b'b' + END_DATA_MESSAGE)
        self.status = common.STATUS_OKAY
        return self._state_grab_and_process_data

    def _state_grab_and_process_data(self, wait: WaitFn) -> Optional[State]:
        """State: Grab and Process Data"""
        if self._self_test_required:
            if self.status != common.STATUS_SELF_TEST:
                self.status = common.STATUS_SELF_TEST
                self._serial.write(b'o 1' + END_DATA_MESSAGE)
                self._serial.write(b'x' + END_DATA_MESSAGE)
                wait(0.1)
                self._serial.write(b'y' + END_DATA_MESSAGE)
                self._self_test_start = time.time()
                logger.info('Self-test initiated.')

        try:
            self._get_lines()
        except RuntimeError:  # Serial Port timed out
            return self._state_recover_and_retry

        while self._lines:
            raw_line:bytes = self._lines.popleft()
            try:
                self._process_line(raw_line)
            except UnicodeDecodeError:
                logger.warning('RMLD: Received invalid data: %r', raw_line)
                continue
        return None

    def _state_recover_and_retry(self, _wait: WaitFn) -> Optional[State]:
        """State: Recover and Retry"""
        self.status = common.STATUS_NOT_CONNECTED
        if self._serial is not None:
            self._serial.close()
            self._serial = None
        return self._state_find_and_open_serial_port

    def _get_lines(self) -> None:
        new_data = self._serial.read_all()
        if not new_data:
            current_time = time.time()
            if self._timeout_end is not None:
                if current_time > self._timeout_end:
                    self._timeout_end = None
                    raise RuntimeError('RMLD: read timeout exceeded.')
            else:
                self._timeout_end = current_time + TIMEOUT_DURATION
        else:
            self._timeout_end = None
        lines = new_data.split(sep=END_DATA_MESSAGE)
        lines[0] = self._extra_data + lines[0]
        self._extra_data = lines.pop()
        self._lines.extend(lines)

    def _process_line(self, raw_line: bytes) -> None:
        line = raw_line.decode('UTF-8').split()
        if len(line) != FIELDS_LENGTH:
            logger.warning('RMLD: Incoming data malformed (%r)', raw_line)
            return
        if (self.status == common.STATUS_SELF_TEST
            and time.time() > (self._self_test_start + 2)
        ):
            self_test_flags = int(line[9], 16)
            if self_test_flags & SELF_TEST_PASSED:
                logger.info('Self-Test passed. Flags=0x%0X', self_test_flags)
                self.status = common.STATUS_OKAY
                self._self_test_required = False
            elif self_test_flags & SELF_TEST_FAILED:
                # TODO: What should we do when there's a self-test error?
                logger.warning('Self-Test failed. Flags=0x%0X', self_test_flags)
                self.status = common.STATUS_SELF_TEST_ERROR
                self._self_test_required = False
                # This will get self-test diagnostics messages.
                # They will be logged as malformed data.
                self._serial.write(b'n' + END_DATA_MESSAGE)
        gas_concentration = float(line[1])
        # line indices used below: -2:unix_time -1:ms
        data_timestamp = float(line[-2] + '.' + line[-1])
        server_timestamp = data_timestamp + self._timestamp_offset
        with self.measurement_lock:
            # This check must be done within the lock because measurements() clears self._max_gas.
            self._average.input(gas_concentration)
            if gas_concentration >= self._max_gas:
                self._max_timestamp = server_timestamp
                self._max_gas = gas_concentration
            self._f1 = float(line[2])
            # TODO: Check for faulty data? See notes: `RMLD: Faulty Data`
            self._fresh_event.set()
        status_code = 1
        if self.status == common.STATUS_OKAY:
            status_code = 0
        # TODO: The server time is an offset of the RMLD-provided time. Perhaps
        #       this should be included as a separate field in the echo server?
        self._echo_server.send_ppmm_data(gas_concentration, status_code, server_timestamp)
        self._raw_data_logger.buffer_data(raw_line + END_DATA_MESSAGE)
        self._csv_logger.buffer_data((server_timestamp, gas_concentration))

    def measurements(self) -> common.RMLDMeasurements:
        """
        Returns the (maximum gas_measurement, timestamp, status, average). Max
        gas measurement is the maximum since the last time. Timestamp is the
        timestamp of the max gas measurement.
        """
        with self.measurement_lock:
            max_gas = self._max_gas
            max_timestamp = self._max_timestamp
            status = self.status
            try:
                average = self._average.average
            except ZeroDivisionError:
                average = 0.0
            self._max_gas = common.ERROR_GAS_MEASUREMENT
            f1 = self._f1
            self._fresh_event.clear()
        return common.RMLDMeasurements(max_gas, max_timestamp, status, average, f1)

    def wait_for_fresh_data(self, timeout: Optional[float] = None) -> None:
        """Wait for fresh readings to appear."""
        self._fresh_event.wait(timeout=timeout)

    def start_self_test(self) -> None:
        """Start performing a self-test."""
        self._self_test_required = True

    @staticmethod
    def _process_timestamp(raw_line: bytes) -> float:
        """Pull only the timestamp out of a data line. Ignores everything else."""
        line = raw_line.decode('utf-8').split()
        # TODO: Remove the second check after the self-test flags are added to FLT messages
        if len(line) not in (FIELDS_LENGTH, FIELDS_LENGTH - 1):
            raise ValueError('Incoming data malformed.', raw_line)
        timestamp = float(line[-2] + '.' + line[-1])
        return timestamp
