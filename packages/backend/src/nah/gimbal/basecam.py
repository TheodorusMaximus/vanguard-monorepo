"""Commands for interfacing with a BaseCam Gimbal."""
from collections import deque
import enum
import logging
import math
import threading
import time
from typing import Any, Optional

import serial
import serial.serialutil
from serial.tools import list_ports

from .commands import RequestCommands, ResponseCommands
from .constants import CmdRealtimeDataCustomFlags, CmdControlModes, CmdControlFlags
from . import protocol
from .protocol import Version2 as message
from . import requests
from . import responses

from .. import common as nah_common
from ..common import EulerAngles
from ..devices import Device, WaitFn


logger = logging.getLogger(__name__)


MS_PER_MINUTE = 60_000
S_PER_MS = 0.001

TIMESTAMP_RANGE_S = 65.536
PERIODIC_MESSAGE_TIMEOUT = 5.0
RETRY_CONNECTION_DELAY = 5.0


@enum.unique
class States(enum.IntEnum):
    """Gimbal States"""
    RESET = enum.auto()
    FIND_CONNECTION = enum.auto()
    ON_CONNECTION = enum.auto()
    READ_DATA = enum.auto()


class Gimbal(Device):
    """Implements the Gimbal Device and Communication.
    
    Code that uses this should:
    1. Update the global config prior to class creation.

    args:
        interval_ms (int): Specifies the interval between periodic messages.
        flags (CmdRealtimeDataCustomFlags): Flags in addition to IMU_ANGLES and
            FRAME_CAM_ANGLE.
    """
    def __init__(
            self,
            interval_ms: int,
            flags: CmdRealtimeDataCustomFlags = CmdRealtimeDataCustomFlags(0)) -> None:
        self._serial: Optional[serial.Serial] = None
        self._write_lock: threading.Lock = threading.Lock()

        self._buffer: bytearray = bytearray()

        self._state_: States = States.RESET
        self.device_logged: bool = False
        self._device_serial_number: Optional[str] = nah_common.config.get('gimbal_sn', None)
        if self._device_serial_number is not None:
            logger.info(
                'Gimbal: Specifically looking for device with SN:%s', self._device_serial_number)

        self._periodic_should_run: bool = interval_ms != 0
        self._periodic_flags: CmdRealtimeDataCustomFlags = (
            flags
            | CmdRealtimeDataCustomFlags.IMU_ANGLES
            | CmdRealtimeDataCustomFlags.FRAME_CAM_ANGLE
        )
        if interval_ms * S_PER_MS > PERIODIC_MESSAGE_TIMEOUT:
            logger.warning('Provided interval_ms (%f ms) > PERIODIC_MESSAGE_TIMEOUT (%f s)',
                           interval_ms, PERIODIC_MESSAGE_TIMEOUT)
        self._periodic_interval_ms: int = interval_ms
        self._periodic_ts_offset: float = 0
        self._periodic_prev_message_ts: float = 0

        self._imu_angles: EulerAngles = EulerAngles(0, 0, 0)
        self._cam_angles: EulerAngles = EulerAngles(0, 0, 0)

        # Buffer a minute's worth of periodic messages plus 100 other responses.
        self.processed_messages = deque([], maxlen=math.ceil(100 + MS_PER_MINUTE / interval_ms))

        self.ready: threading.Event = threading.Event()

    def tick(self, wait: WaitFn) -> None:
        try:
            self._state_machine(wait)
        except OSError:
            logger.exception('Gimbal: Gimbal disconnected, attempting to recover.')
            self._state = States.RESET
        except Exception as e:  # pylint: disable=invalid-name,broad-except
            logger.exception('Gimbal: Device failed with exception (%r). Trying to recover...', e)
            self._state = States.RESET

    def _state_machine(self, wait: WaitFn) -> None:
        # FUTURE: Change this to a match-case block when using Python 3.10+
        if self._state == States.RESET:
            self._on_reset()
        elif self._state == States.FIND_CONNECTION:
            self._find_connection(wait)
        elif self._state == States.ON_CONNECTION:
            self._on_connection()
        elif self._state == States.READ_DATA:
            received_messages, timestamp = self._read_data()
            self._handle_received_messages(received_messages, timestamp)
        else:
            logger.error('State machine in a bad state: %d', self._state.value)
            self._state = States.RESET

    def _on_reset(self) -> None:
        self.ready.clear()
        if self._serial is not None:
            try:
                self._serial.close()
            finally:
                self._serial = None
        self.processed_messages.clear()
        logger.info('Gimbal: Searching for devices...')
        self._state = States.FIND_CONNECTION

    def _find_connection(self, wait: WaitFn) -> None:
        ports = list_ports.comports()
        # Try ports matching HW ID 10C4:EA60 first.
        ports.sort(key=lambda port: port.hwid=='10C4:EA60', reverse=True)
        if not ports:
            wait(RETRY_CONNECTION_DELAY)
            return
        # NOTE: Connections are assigned directly to self._serial in order to
        # use self._read_data() later on in this function.
        connected = False
        if self._device_serial_number is not None:
            try:
                for port in ports:
                    if port.serial_number == self._device_serial_number:
                        self._serial = serial.Serial(
                            port.device,
                            baudrate=115200,
                            bytesize=serial.EIGHTBITS,
                            stopbits=serial.STOPBITS_ONE,
                            timeout=0,
                            exclusive=True,
                        )
                        connected = True
                        break
            except serial.serialutil.SerialException:
                # Failed to connect. Poll the other serial ports.
                self._serial = None
        if not connected:
            query_message = (
                b'\r\n'  # The newlines are so the RMLD won't exceed its buffer.
                + message.build(*requests.build_cmd_control([0, 0, 0], [0, 0, 0], [0, 0, 0]))
                + b'\r\n')
            for port in ports:
                try:
                    self._serial = serial.Serial(
                        port.device,
                        baudrate=115200,
                        bytesize=serial.EIGHTBITS,
                        stopbits=serial.STOPBITS_ONE,
                        timeout=0,
                        exclusive=True,
                    )
                except serial.serialutil.SerialException:
                    continue
                self._serial.write(query_message)
                wait(0.1)
                responses_, _ = self._read_data()
                if not received_messages_valid(responses_):
                    self._serial.close()
                    continue
                self._device_serial_number = port.serial_number
                nah_common.config['gimbal_sn'] = port.serial_number
                break
            else:
                # None of the ports were good.
                self._serial = None
                wait(RETRY_CONNECTION_DELAY)
                return
        logger.info('Gimbal: Connected (Serial Number: %s)', port.serial_number)
        self._state = States.ON_CONNECTION

    def _on_connection(self) -> None:
        if not self.device_logged:
            try:
                self._serial.write(message.build(RequestCommands.CMD_BOARD_INFO))
                self._serial.flush()
                self._serial.write(message.build(RequestCommands.CMD_BOARD_INFO_3))
                self._serial.flush()
            except serial.SerialTimeoutException:
                logger.warning('Serial Timeout Occurred during _on_connection.')
                self._state = States.RESET
                return
        else:
            logger.info('Gimbal: Device Reconnected.')
        if self._periodic_should_run:
            try:
                self._write(
                    *requests.build_cmd_data_stream_interval_realtime_custom(
                        self._periodic_interval_ms, self._periodic_flags, 0))
            except serial.SerialTimeoutException:
                logger.warning('Serial Timeout Occurred during _on_connection.')
                self._state = States.RESET
                return
        self.ready.set()
        self._state = States.READ_DATA

    def _read_data(self) -> tuple[list[tuple[ResponseCommands, bytes]], float]:
        """Read and process data from the serial port.
        
        Also returns the processed messages for direct processing.
        """
        new_data = self._serial.read_all()
        timestamp = time.time()
        self._buffer.extend(new_data)
        received_messages = []
        start_index = 0
        while (next_index := self._buffer.find(message.START_BYTE, start_index)) != -1:
            try:
                command, data, message_len = message.parse(self._buffer[next_index:])
            except protocol.NotEnoughDataError:
                break
            except protocol.ParseError:
                start_index += 1
            else:
                if next_index != 0:
                    logger.warning('Gimbal: Discarded data %s', self._buffer[:next_index].hex(' '))
                del self._buffer[:next_index+message_len]
                start_index = 0
                received_messages.append((command, data))
        return received_messages, timestamp

    def _handle_received_messages(
            self,
            messages: list[tuple[int, bytes]],
            timestamp: float) -> None:
        if (not messages
                and self._periodic_should_run
                and timestamp > (
                    self._periodic_ts_offset
                    + self._periodic_prev_message_ts
                    + PERIODIC_MESSAGE_TIMEOUT)
                ):
            # refer to _process_timestamp_ms for timing details.
            logger.warning('Periodic Messages not being received. Resetting gimbal interface.')
            self._state = States.RESET
            return
        for message_ in messages:
            extra_args = []
            if message_[0] == ResponseCommands.CMD_REALTIME_DATA_CUSTOM:
                extra_args.append(self._periodic_flags)
            try:
                processed_message = responses.parse_received_message(*message_, *extra_args)
                processed_message['received'] = timestamp
                if processed_message['command'] == ResponseCommands.CMD_REALTIME_DATA_CUSTOM:
                    self._additional_realtime_data_processing(processed_message)
                elif processed_message['command'] == ResponseCommands.CMD_BOARD_INFO:
                    log_board_info(processed_message)
                elif processed_message['command'] == ResponseCommands.CMD_BOARD_INFO_3:
                    log_board_info(processed_message, extended=True)
                    self.device_logged = True
            except Exception:  # pylint: disable=broad-exception-caught
                logger.error('Failed to process message', exc_info=True)
            else:
                self.processed_messages.appendleft(processed_message)

    def _additional_realtime_data_processing(self, message_: dict[str, Any]) -> None:
        self._process_timestamp_ms(message_)
        self._imu_angles = EulerAngles(*message_['IMU_ANGLES'])
        self._cam_angles = EulerAngles(*message_['FRAME_CAM_ANGLE'])

    def _process_timestamp_ms(self, processed_message: dict[str, Any]) -> None:
        """Process the message's timestamp based on the internal value and the
        current offset.
        
        Each of the periodic messages has a timestamp included. However, its
        resolution is a 16 bit unsigned integer and represents milliseconds.
        Therefore, it will completely roll over to the next frame after
        TIMESTAMP_RANGE_S (65.536) seconds.

        self._periodic_ts_offset holds the difference from the frame's time to
        the actual time. It is automatically incremented to the next range when
        the current frame overflows.

        Also, automatically adjust the offset if it is more than twice
        TIMESTAMP_RANGE_S off.
        """
        received_timestamp = processed_message['received']
        message_ts = processed_message['TIMESTAMP_MS'] / 1000
        ts_error = received_timestamp - (self._periodic_ts_offset + message_ts)
        if ts_error > 2*TIMESTAMP_RANGE_S:
            old_offset = self._periodic_ts_offset
            self._periodic_ts_offset = received_timestamp - message_ts
            logger.debug('Gimbal: Periodic timestamp correction performed:'
                         ' (from %0.3f to %0.3f)', old_offset, self._periodic_ts_offset)
        elif self._periodic_prev_message_ts > message_ts + TIMESTAMP_RANGE_S / 2:
            self._periodic_ts_offset += TIMESTAMP_RANGE_S
            logger.debug('Gimbal: Bumping offset to: %0.3f', self._periodic_ts_offset)
        self._periodic_prev_message_ts = message_ts
        processed_message['timestamp'] = self._periodic_ts_offset + message_ts

    @property
    def _state(self) -> None:
        return self._state_

    @_state.setter
    def _state(self, state: States) -> None:
        if self._state_ == state:
            return
        logger.debug('Gimbal: Changing state to %s', state.name)
        self._state_ = state

    @property
    def angles(self) -> tuple[EulerAngles, EulerAngles]:
        """Get the most recent IMU and CAM angles.
        
        NOTE: IMU_ANGLES and FRAME_CAM_ANGLE periodic flags need to be set.
        """
        return (self._imu_angles, self._cam_angles)

    @property
    def plane_angles(self) -> EulerAngles:
        """Determine the plane's angle from the most recent IMU and CAM angles.
        
        NOTE: IMU_ANGLES and FRAME_CAM_ANGLE periodic flags need to be set.
        """
        return EulerAngles(
            roll=self._imu_angles.roll - self._cam_angles.roll,
            pitch=self._imu_angles.pitch - self._cam_angles.pitch,
            yaw=self._imu_angles.yaw - self._cam_angles.yaw
        )

    @property
    def laser_angles(self) -> EulerAngles:
        """Return the current laser angles (same as the IMU angles)."""
        return self._imu_angles

    def write(self, command: RequestCommands, data: bytes) -> None:
        """Write data to the serial port. Uses a write lock (threadsafe)."""
        if self._state != States.READ_DATA:
            raise RuntimeError('Gimbal is not ready for data.')
        self._write(command, data)

    def _write(self, command: RequestCommands, data: bytes) -> None:
        """Write data to the serial port. Uses a write lock (threadsafe)."""
        if self._serial is None:
            raise RuntimeError('Serial is not connected (i.e.: _serial is None)')
        request = message.build(command, data)
        with self._write_lock:
            try:
                self._serial.write(request)
            except serial.serialutil.SerialTimeoutException as exc:
                raise TimeoutError(f'Write to serial port {self._serial.name} timed out.') from exc
            except serial.serialutil.SerialException as exc:
                raise RuntimeError(f'General SerialException: {exc}') from exc

    def command_roll_angle(self, angle: float, duration: float) -> None:
        """Attempt to command roll angle. Ignores errors."""
        current_angle = self._imu_angles.roll
        angle_delta = angle - current_angle
        speed = angle_delta / duration
        try:
            self.write(*requests.build_cmd_control(
                [CmdControlModes.SPEED_ANGLE | CmdControlFlags.TARGET_PRECISE, 0, 0],
                [speed, 0, 0],
                [angle, 0, 0])
            )
        except RuntimeError:
            pass  # ignore errors due to the gimbal not being connected.

    def command_roll_center(self) -> None:
        """Command roll angle directly to center."""
        try:
            self.write(*requests.build_cmd_control(
                [CmdControlModes.ANGLE, 0, 0], [0, 0, 0], [0, 0, 0]))
        except RuntimeError:
            pass  # ignore errors due to the gimbal not being connected.

    def command_restore_rc(self) -> None:
        """Restore Control to the RC."""
        try:
            self.write(*requests.build_cmd_control(
                [CmdControlModes.NO_CONTROL, 0, 0], [0, 0, 0], [0, 0, 0]))
        except RuntimeError:
            pass  # ignore errors due to the gimbal not being connected.


    def start_periodic_messages(self, timeout: float = 3.0) -> None:
        """Start the periodic messages with interval and flags defined at Gimbal
        object creation.
        """
        if not self.ready.wait(timeout):
            raise TimeoutError('Gimbal not ready to send commands.')
        self.write(
            *requests.build_cmd_data_stream_interval_realtime_custom(
                self._periodic_interval_ms, self._periodic_flags, 0))
        self._periodic_should_run = True

    def stop_periodic_messages(self, timeout: float = 3.0) -> None:
        """Send a request to stop periodic messages."""
        if not self.ready.wait(timeout):
            raise TimeoutError('Gimbal not ready to send commands.')
        self.write(
            *requests.build_cmd_data_stream_interval_realtime_custom(0, self._periodic_flags, 0))
        self._periodic_should_run = False

    def close(self) -> None:
        if self._serial is not None:
            try:
                self.write(
                    *requests.build_cmd_data_stream_interval_realtime_custom(
                        0, self._periodic_flags, 0))
            except RuntimeError:
                pass
            finally:
                try:
                    self._serial.close()
                finally:
                    self._serial = None


def received_messages_valid(received_messages: list[tuple[int, bytes]]) -> bool:
    """Check received_messages for a valid CMD_CONFIRM Response."""
    for command, payload in received_messages:
        if (command == ResponseCommands.CMD_CONFIRM
            and payload[0] == ResponseCommands.CMD_CONFIRM
            ):
            return True
    return False


def log_board_info(board_info: dict[str, Any], extended: bool = False) -> None:
    """Log the (Extended) Board Info response message."""
    logger.info('Gimbal %sboard info:', 'extended ' if extended else '')
    for key, value in board_info.items():
        if key not in ['command', 'payload', 'received']:
            if isinstance(value, bytes):
                logger.info('   %s: bytes.fromhex(%r)', key, value.hex(sep=' '))
            else:
                logger.info('   %s: %r', key, value)


class UrlGimbal(Gimbal):
    """The port that the gimbal is specified via URL.
    
    This is intended for testing, especially using the socket:// protocol.
    """
    def __init__(self, url: str, interval_ms: int, flags: CmdRealtimeDataCustomFlags) -> None:
        self.url = url
        super().__init__(interval_ms=interval_ms, flags=flags)

    def _find_connection(self, wait: WaitFn) -> None:
        self._serial = serial.serial_for_url(self.url)
        logger.info('Gimbal: Connected to %s', self.url)
        self._state = States.ON_CONNECTION
