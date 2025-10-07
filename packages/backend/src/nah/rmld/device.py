"""Implements the RMLD within the device thread framework."""
import logging
import re
import threading
import time
from typing import Optional, Union

import serial

from ..devices import ConfigMixin, MessageHandlerMixin, SerialDevice
from ..devices import NotEnoughData, ParserError

from .common import PeriodicMessage


logger = logging.getLogger('rmld_device')


SELF_TEST_PASSED = 0x8000_0000
SELF_TEST_FAILED = 0x4000_0000


class RMLDDevice(MessageHandlerMixin, ConfigMixin, SerialDevice):
    """Make the RMLD work within the device thread framework."""

    def __init__(self, port: Optional[str] = None):
        super().__init__(
            name = 'RMLD',
            port = port,
            baudrate = 115200,
            bytesize = serial.EIGHTBITS,
            stopbits = serial.STOPBITS_ONE,
            config_entry = 'rmld_device',
            retry_count = 3,
        )
        self._timestamp_offset = 0  # RMLD Time + _timestamp_offset = pi time

        self._self_test_required = False
        self._self_test_start = time.time()

        self._versions_and_parameters_logged = False

        self._param_lock = threading.Lock()
        self._parameters: dict[str, Union[int, float, str]] = {}
        self._param_map: dict[int, str] = {}

    def test_device(self, device_info, write):
        logger.debug('%s: test_device: Sending a stop measurements command to port %s',
                     self.name, device_info.device)
        for _attempt in range(3):
            write(b'd0\r\n')
            messages, _data = yield
            for message in messages:
                message: str
                if message == 'Stream -> 0':
                    logger.debug('%s: Test confirmed. Data: %s', self.name, message)
                    return True
        return False

    def on_initialize(self, write):
        logger.debug('%s: on_initialize called', self.name)

        if not self._versions_and_parameters_logged:
            write(b'b\r\n')
            messages, _data = yield
            versions = []
            for message in messages:
                message: str
                if message != 'b':
                    versions.append(message)

            write(b'p\r\n')
            messages, _data = yield 0.5
            parameters = []
            for message in messages:
                message: str
                if message.startswith('p '):
                    parameters.append(message)

            logger.info('%s: Versions:', self.name)
            for version in versions:
                logger.info('%s:   %s', self.name, version)
            logger.info('%s: Parameters:', self.name)
            for parameter in parameters:
                logger.info('%s:   %s', self.name, parameter)
            self._parse_parameters(parameters)

            self._versions_and_parameters_logged = True

        self._self_test_required = False

        write(b'o1\r\n')
        messages, _data = yield
        parameters = []
        for message in messages:
            message: str
            if message == 'Mode Changed -> Debug':
                break
        else:
            raise RuntimeError('Unable to enter Debug Mode.')

    def parse_data(self, data: bytearray):
        consumed = data.find(b'\r\n')
        if consumed == -1:
            # Check if the RMLD is prompting the user for an answer.
            try:
                data_str = data.decode('utf-8')
            except UnicodeDecodeError:
                raise ParserError  # pylint: disable=raise-missing-from
            # Matches "Y/N:" and "(Y/N):" within a string.
            if re.search(r'\(?Y/N\)?:\s*$', data_str) is not None:
                return (data_str, len(data))
            raise NotEnoughData
        try:
            return (data[:consumed].decode('utf-8'), consumed + 2)
        except UnicodeDecodeError:
            raise ParserError  # pylint: disable=raise-missing-from

    def periodic_messages_start_command(self, **kwargs) -> None:
        self.write(b'd1\r\n')

    def periodic_messages_stop_command(self, **kwargs) -> None:
        self.write(b'd0\r\n')

    def is_periodic(self, message: str, timestamp: float):
        if message.startswith(('!DAT', '!FLT')):
            periodic_message = PeriodicMessage.from_str(message, offset=self._timestamp_offset)
            periodic_message = self._evaluate_offset(periodic_message, timestamp)
            return periodic_message
        return None

    def handle_general_message(self, message: str, timestamp: float) -> None:
        logger.debug('%s: Received general message: %s', self.name, message)
        super().handle_general_message(message, timestamp)

    def on_close(self, write):
        logger.debug('%s: on_close called', self.name)
        for _attempt in range(3):
            write(b'd0\r\n')
            messages, _data = yield
            for message in messages:
                message: str
                if message == 'Stream -> 0':
                    return

    def _evaluate_offset(self, message: PeriodicMessage, timestamp: float) -> PeriodicMessage:
        """Evaluate the error in the current offset. If the offset gets updated,
        return a new PeriodicMessage with the new offset calculation. Otherwise,
        just return message.
        """
        error = timestamp - message.time
        if abs(error) < 1:
            return message
        self._timestamp_offset = timestamp - (message.unix_time + message.ms / 1000)
        logger.info('RMLD Calculated time-offset: %s', self._timestamp_offset)
        return PeriodicMessage(*message[:-1], timestamp)

    def start_self_test(self) -> None:
        """Start performing a self-test."""
        if self._self_test_required:
            return
        self.write_wait_response(b'x\r\n', lambda s: 'Execute Start Self Test Command?' in s)
        self.write(b'y\r\n')
        self._self_test_required = True
        logger.info('RMLD: Self-test initiated.')

    def _parse_parameters(self, parameters: list[str]) -> None:
        """Parse parameter strings into an easy to reference data structure."""
        p: dict[str, Union[int, float, str]] = {}
        mapping: dict[int, str] = {}
        for parameter in parameters:
            match_ = re.match(r'p (\d+) \((\w+)\) -> (.*)$', parameter)
            if match_ is None:
                logger.warning('RMLD: Failed to parse parameter: %s', parameter)
                continue
            match_: re.Match
            number = int(match_.group(1))
            name = match_.group(2)
            value_str = match_.group(3)
            try:
                value = int(value_str)
            except ValueError:
                try:
                    value = float(value_str)
                except ValueError:
                    value = value_str
            mapping[number] = name
            p[name] = value
        with self._param_lock:
            self._parameters = p
            self._param_map = mapping

    def get_parameter(self, id_: int, name:str) -> Union[int, float, str]:
        """Get the value of the specified parameter."""
        with self._param_lock:
            try:
                if self._param_map[id_] != name:
                    raise ValueError(f'Param id_ ({id_}) does not match param name ({name}).')
            except KeyError as e:
                raise ValueError(f'Param {id_} not valid or not loaded.') from e
            return self._parameters[name]

    def update_parameter(self, id_: int, name: str, value: Union[int, float, str]) -> None:
        """Update parameter to value. Parameter id_ number is checked against its name."""
        with self._param_lock:
            try:
                if self._param_map[id_] != name:
                    raise ValueError(f'Param id_ ({id_}) does not match param name ({name}).')
            except KeyError as e:
                raise ValueError(f'Param {id_} not valid or not loaded.') from e
            self.write_wait_response(
                f'p {id_} {value}\r\n'.encode('utf-8'), lambda s: 'Set Parameter' in s)
            self._parameters[name] = value

    def write_flash(self) -> None:
        """Write the flash."""
        logger.debug('RMLD: Writing the flash.')
        self.write_wait_response(b'u\r\n', lambda s: 'Execute Write Flash Command?' in s)
        self.write_wait_response(b'y\r\n', lambda s: s == 'Command Executed')

    def restart(self, log_parameters: bool = False) -> list[str]:
        """Restart the RMLD.
        
        Send the 'r' command while in debug mode. Restart takes about 12 seconds.

        Returns the output of the RMLD in-between the restart (including the echo command).

        kwargs:
            log_parameters (bool): Log version and parameters (again) during device initialization.
        """
        logger.debug('RMLD: Restarting...')
        self._versions_and_parameters_logged = not log_parameters
        if self.periodic_messages_state:
            with self.periodic_messages_disabled():
                self._restart_actions()
        else:
            self._restart_actions()
        restart_messages = [message for _ts, message in self.get_general_messages()]
        logger.debug('RMLD: Restart complete!')
        return restart_messages

    def _restart_actions(self) -> None:
        self.clear_general_messages()
        self.write_wait_response(
            b'r\r\n', lambda s: s == 'Startup Complete!', retry_count=1, timeout=20)
        self.reinitialize(timeout=20)

    @property
    def laser_op_temp(self):
        """Get laser operational temperature"""
        response = self.write_wait_response(b't\r\n', lambda s: s.startswith('TEC Setpoint'))
        return float(re.match(r'TEC Setpoint -> ([\d\.]+)', response.message).group(1))

    @laser_op_temp.setter
    def laser_op_temp(self, value: float):
        """Set laser operational temperature in the range [15.0, 40.0] degC"""
        if not isinstance(value, (int, float)):
            raise TypeError(f'value must be an int or float (not {type(value)})')
        if not 15.0 <= value <= 40.0:
            raise ValueError(f'Arg value (act: {value}) not in the range [15.0, 40.0]')
        self.write_wait_response(
            f't {value:0.02f}\r\n'.encode('utf-8'), lambda s: s.startswith('Set TEC Setpoint'))

    @property
    def laser_op_current(self):
        """Get laser operational current"""
        response = self.write_wait_response(b'l\r\n', lambda s: s.startswith('DC Bias'))
        return float(re.match(r'DC Bias -> ([\d\.]+)', response.message).group(1))

    @laser_op_current.setter
    def laser_op_current(self, value: float):
        """Set laser operational current in the range [0.0, 151.1] mA"""
        if not isinstance(value, (int, float)):
            raise TypeError(f'value must be an int or float (not {type(value)})')
        if not 0.0 <= value <= 151.1:
            raise ValueError(f'Arg value (act: {value}) not in the range [0.0, 151.1]')
        self.write_wait_response(
            f'l {value:0.02f}\r\n'.encode('utf-8'), lambda s: s.startswith('Set DC Bias'))

    @property
    def laser_mod_depth(self):
        """Get laser modulation depth"""
        response = self.write_wait_response(b'm\r\n', lambda s: s.startswith('Modulation Depth'))
        return float(re.match(r'Modulation Depth -> ([\d\.]+)', response.message).group(1))

    @laser_mod_depth.setter
    def laser_mod_depth(self, value: float):
        """Set laser modulation depth in the range [0.0, 32.0]"""
        if not isinstance(value, (int, float)):
            raise TypeError(f'value must be an int or float (not {type(value)})')
        if not 0.0 <= value <= 32.0:
            raise ValueError(f'Arg value (act: {value}) not in the range [0.0, 32.0]')
        self.write_wait_response(
            f'm {value:0.02f}\r\n'.encode('utf-8'), lambda s: s.startswith('Set Modulation Depth'))

    @property
    def time(self) -> float:
        """Request the current RMLD Time."""
        response = self.write_wait_response(b'z\r\n', lambda s: s.startswith('Current Time:'))
        return float(response.message.split()[-1])

    @time.setter
    def time(self, new_time: Union[int, float]) -> None:
        """Set RMLD Time. new_time must be a non-zero integer."""
        if not isinstance(new_time, (int, float)) or new_time == 0:
            raise ValueError(f'new_time must be a non-zero number, not {new_time!r}')
        self.write_wait_response(
            f'z {new_time}\r\n'.encode('utf-8'), lambda s: s.startswith('Current Time:'))

    def find_offset_with_time_command(self) -> float:
        """Get offset by requesting time until it changes. Return the offset to the Pi time."""
        initial_time = self.time
        rmld_time = initial_time
        while rmld_time == initial_time:
            response = self.write_wait_response(b'z\r\n', lambda s: s.startswith('Current Time:'))
            rmld_time = float(response.message.split()[-1])
        offset = response.timestamp - rmld_time
        return offset

    def version_info(self) -> list[str]:
        """Get version Information from RMLD."""
        return self.get_command_output('b')

    def get_command_output(self, command: str, timeout: float = 0.5) -> list[str]:
        """Get all output from command. Output considered done when no general
        messages for timeout seconds.
        """
        output = []
        self.clear_general_messages()
        # NOTE: utf-8 encoding should work in most cases.
        self.write(f'{command}\r\n'.encode('utf-8'))
        while self.general_messages_ready.wait(timeout):
            for _timestamp, message in self.get_general_messages():
                if message != command:
                    output.append(message)
        return output

    @property
    def timestamp_offset(self) -> float:
        """Return the offset between the Pi clock and the RMLD clock."""
        return self._timestamp_offset
