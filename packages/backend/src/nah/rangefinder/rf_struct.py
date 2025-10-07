"""Interface with the IADIY LRF1000M3LS Rangefinder using python's struct module."""
# pylint: disable=line-too-long
# Links as of: 16 September 2024
# Website: https://www.iadiy.com/laser-distance-sensor/Long-Distance-Outdoor-Laser-Rangefinder-Module
# Datasheet: https://www.iadiy.com/image/catalog/IADIY/products/laser-sensor/LRF/LRFX00M3LS/LRFX00M3LS-datasheet.pdf
# Current firmware version: Ver4.12 Mar 14 2023 18:23:59
# pylint: enable=line-too-long

import logging
import struct
from typing import Optional, Union

import serial

from ..devices import SerialDevice, NotEnoughData, ParserError
from ..devices import ConfigMixin
from ..devices import MessageHandlerMixin, ResponseCallback, TimestampedMessage
from ..devices.serial_device import WriteDataFunction
from ..echo_server import EchoServer
from .. import reporting

from .message import Message, PeriodicMessage, Commands, Responses


logger = logging.getLogger(__name__)


TIMEOUT_SEC = 3
FEET_PER_METER = 3.2808399

# The datasheet says a minimum 3 Hz.. I've been getting somewhere around 8 Hz.
MAX_READINGS_RATE_HZ = 10.0
MAX_READINGS_S = 60
MAX_READINGS = int(MAX_READINGS_S * MAX_READINGS_RATE_HZ)


class Rangefinder(MessageHandlerMixin, ConfigMixin, SerialDevice):
    """Communicate with the LRF1000M3LS Rangefinder."""
    START_BYTES = b'\xae\xa7'

    def __init__(
            self,
            report: reporting.Report,
            echo_server: EchoServer,
            port: Optional[str] = None,
            baud_rate: Optional[int] = None,
            init_continuous: bool = True,
            init_aiming_laser: bool = False,
            address: int = 0x00,
            ) -> None:

        if baud_rate is None:
            baud_rate = 9600

        super().__init__(
            name = 'Rangefinder',
            port = port,
            baudrate = baud_rate,
            bytesize = serial.EIGHTBITS,
            stopbits = serial.STOPBITS_ONE,
            config_entry = 'rangefinder_device',
            retry_count = 3,
            periodic_buffer_len=MAX_READINGS,
        )

        self.echo_server = echo_server

        self.address = address

        self.init_continuous = init_continuous
        self.init_aiming_laser = init_aiming_laser

        self._aiming_laser_on = False
        self._continuous_meas_on = False

        logger_name = f'{self.name}_{address}'
        self.csv_logger = reporting.CSVDataLogger(
            logger_name.lower() + '.csv.bz2', MAX_READINGS, 'timestamp distance_m'.split())
        report.register_data_logger(self.csv_logger, logger_name)

    def test_device(self, device_info, write):
        logger.debug('%s: Sending a stop measurement command to port %s',
                     self.name, device_info.device)
        for _attempt in range(3):
            # No need to send b'\r\n' to avoid the RMLD bug because the baud
            # rates are very different (9600 vs. 115200).
            self.write_message(Commands.STOP_MEASUREMENT, write_function=write)
            messages, _data = yield 0.5
            for message in messages:
                message: Message
                if message.command == Responses.STOP_MEAS_CONF:
                    logger.debug('%s: Test confirmed. Data: %s', self.name, message)
                    return True
        return False

    def on_initialize(self, write):
        logger.debug('%s: on_initialize called', self.name)
        self.write_message(Commands.READ_VERSION, write_function=write)
        messages, _data = yield 0.5
        for message in messages:
            message: Message
            if message.command == Responses.DEVICE_VERSION:
                logger.info('%s: Device Version: %s', self.name, message.data.decode('utf-8'))
                break
        else:
            raise RuntimeError(f'{self.name}: Failed to read version information.')

        self.write_message(
            Commands.AIMING_LASER, [int(self.init_aiming_laser)], write_function=write)
        messages, _data = yield 0.5
        for message in messages:
            message: Message
            if message.command == Responses.AIMING_LASER_RESULT:
                self._aiming_laser_on = self.init_aiming_laser
                break
        else:
            raise RuntimeError(f'{self.name}: Failed to confirm aiming laser command.')

        # The continuous measurements command should be done last because, the
        # current firmware (4.12), in the current firmware, messages may get
        # mangled when it tries to send multiple at a time.
        confirmed = False
        if self.init_continuous:
            self.write_message(Commands.CONTINUOUS_MEASUREMENT, write_function=write)
            messages, _data = yield 0.5
            for message in messages:
                message: Message
                if message.command == Responses.CONTINUOUS_MEAS_CONF:
                    confirmed = True
                    break
            else:
                raise RuntimeError(
                    f'{self.name}: Failed to confirm continuous measurement command.')
        self._continuous_meas_on = confirmed

    def parse_data(self, data):
        return parse_data(data)

    def is_periodic(self, message: Message, timestamp: float):
        # Treat a CONTINUOUS_MEAS_FAILURE as a general message.
        if message.command == Responses.MEASUREMENT_RESULT:
            distance_m = struct.unpack_from('>H', message.data, 2)[0] * 0.1
            return PeriodicMessage(
                data_len=message.data_len,
                address=message.address,
                command=message.command,
                data=message.data,
                checksum=message.checksum,
                distance_m=distance_m
            )
        return None

    def handle_periodic_message(self, message: PeriodicMessage, timestamp: float) -> None:
        self.csv_logger.buffer_data((timestamp, message.distance_m))
        self.echo_server.send_rangefinder_data(message.distance_m, timestamp)
        super().handle_periodic_message(message, timestamp)

    def write_message(
            self,
            command: Commands,
            data: Union[None, bytes, list[int]] = None,
            address: Optional[int] = None,
            write_function: Optional[WriteDataFunction] = None,
            **kwargs,
        ) -> None:
        """A shortcut for building a message and immediately writing it.
        
        If write_function is None, use self.write.

        Additional kwargs will be passed to write_function.
        """
        if address is None:
            address = self.address
        if write_function is None:
            write_function = self.write
        raw_message = build_message(command, data, address)
        write_function(raw_message, **kwargs)

    def write_message_wait(
            self,
            command: Commands,
            data: Union[None, bytes, list[int]],
            expected_command: Responses,
            address: Optional[int] = None,
        ) -> TimestampedMessage:
        """A shortcut for building a message, sending it and waiting for a response.

        Returns the timestamped response.

        May raise an ExpectedResponseError if a valid response is not received.
        """
        if address is None:
            address = self.address
        raw_message = build_message(command, data, address)
        return self.write_wait_response(
            raw_message,
            response_callback=check_message_callback(expected_command))

    def on_close(self, write):
        logger.debug('%s: on_close called', self.name)
        if self._continuous_meas_on:
            confirmed = False
            for attempt in range(3):
                self.write_message(Commands.STOP_MEASUREMENT, write_function=write)
                (messages, _data) = yield
                for message in messages:
                    message: Message
                    if message.command == Responses.STOP_MEAS_CONF:
                        confirmed = True
                if confirmed:
                    self._continuous_meas_on = False
                    break
            else:
                logger.warning('%s: on_close failed to stop continuous measurements'
                            ' after %d attempts.', self.name, attempt+1)
        if self._aiming_laser_on:
            confirmed = False
            for attempt in range(3):
                self.write_message(Commands.AIMING_LASER, [0], write_function=write)
                (messages, _data) = yield
                for message in messages:
                    message: Message
                    if message.command == Responses.AIMING_LASER_RESULT:
                        confirmed = True
                if confirmed:
                    self._aiming_laser_on = False
                    break
            else:
                logger.warning('%s: on_close failed to turn off aiming laser'
                            ' after %d attempts.', self.name, attempt+1)

    def aiming_laser_on(self, on: bool = True, address: Optional[int] = None) -> None:
        """Turn the Aiming Laser On or Off. May raise ExpectedResponseError."""
        if self._aiming_laser_on == on:
            return
        new_state = not self._aiming_laser_on
        self.write_message_wait(
            Commands.AIMING_LASER, [int(new_state)], Responses.AIMING_LASER_RESULT, address=address)
        self._aiming_laser_on = new_state

    def continuous_measurements_on(self, on: bool = True, address: Optional[int] = None) -> None:
        """Turn the Continuous Measurements On or Off. May raise ExpectedResponseError."""
        if self._continuous_meas_on == on:
            return
        new_state = not self._continuous_meas_on
        if new_state:
            self.write_message_wait(
                Commands.CONTINUOUS_MEASUREMENT,
                None,
                Responses.CONTINUOUS_MEAS_CONF,
                address=address)
        else:
            self.write_message_wait(
                Commands.STOP_MEASUREMENT, None, Responses.STOP_MEAS_CONF, address=address)
        self._continuous_meas_on = new_state

    def get_version(self, address: Optional[int] = None) -> str:
        """Get the rangefinder's version number. May raise ExpectedResponseError."""
        result = self.write_message_wait(
            Commands.READ_VERSION, None, Responses.DEVICE_VERSION, address=address)
        return result.message.data.decode('ascii')

    def set_address(self, new_address: int, address: Optional[int] = None) -> None:
        """Changes the address field of the rangefinder. On success, updates
        this object's address attribute. May raise ExpectedResponseError.
        """
        if not (isinstance(new_address, int) and 1 <= new_address <= 0xEF):
            raise ValueError('new_address must be in range [0x1, 0xEF]')
        result = self.write_message_wait(
            Commands.SET_ADDRESS, [new_address], Responses.AIMING_LASER_RESULT, address=address)
        self.address = result.message.address


def parse_data(data: bytes) -> tuple[Message, int]:
    """Parse a message from data."""
    offset = 0
    checksum = 0
    try:
        header = struct.unpack_from('>H', data, offset)[0]
        if header != 0xAEA7:
            raise ParserError(f'Message header incorrect! (0x{header:X} != 0xAEA7)')
        offset += 2

        data_len, address, command = struct.unpack_from('>BBB', data, offset)
        offset += 3
        checksum = data_len + address + command

        received_data = b''
        if data_len > 4:
            received_data = struct.unpack_from(f'>{data_len-4}s', data, offset)[0]
            offset += data_len - 4
            checksum += sum(received_data)

        received_checksum = struct.unpack_from('>B', data, offset)[0]
        checksum %= 256
        if received_checksum != checksum:
            raise ParserError(
                f'Checksum incorrect! (Exp: {received_checksum}, Act: {checksum})')
        offset += 1

        end = struct.unpack_from('>H', data, offset)[0]
        if end != 0xBCBE:
            raise ParserError(f'Message header incorrect! (0x{end:X} != 0xBCBE)')
        offset += 2
    except struct.error as error:
        raise NotEnoughData() from error

    message = Message(data_len, address, command, received_data, checksum)
    return (message, offset)


def build_message(
        command:Commands,
        data:Union[None, bytes, list[int]] =None,
        address:int =0x00,
    ) -> bytes:
    """Simple message builder using struct."""
    if not 0<=address<=0xEF:
        raise ValueError(f'`address` must be an int in the range [0,239], not {address!r}')
    if data is None:
        data = b''
    elif not isinstance(data, bytes):
        data = bytes(data)
    checksum = 0
    data_length = len(data) + 4
    checksum += command + address + sum(data) + data_length
    checksum %= 256
    message = struct.pack(
        f'>HBBB{len(data)}sBH',
        0xAEA7,
        data_length,
        address,
        command,
        data,
        checksum,
        0xBCBE,
    )
    return message


def check_message_callback(expected_command: Responses) -> ResponseCallback:
    """Create a callback that check response for the expected command code."""
    def checker(message: Message) -> bool:
        return message.command == expected_command
    return checker
