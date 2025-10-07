"""A generic serial device to be used with the DeviceThread."""
import abc
from collections.abc import Generator, Iterable
import enum
from itertools import chain
import logging
import threading
import time
from typing import Any, Optional, Union, Protocol

import serial
from serial.tools import list_ports
from serial.tools.list_ports_common import ListPortInfo
from serial.serialutil import SerialException

from .device import Device, StopSignaled, WaitFn, DeviceError
from .parsing import NotEnoughData, ParserError, Message, Messages


logger = logging.getLogger(__name__)


RETRY_CONNECTION_DELAY_S = 5.0
PreConnectionGenerator = Generator[Optional[float], tuple[Messages, bytes], Any]


class SerialDeviceError(DeviceError):
    """General Serial Device Error."""


class SerialDeviceDisconnectedError(SerialDeviceError):
    """The state machine was active in the DISCONNECTED state."""


class SerialDeviceStates(enum.IntEnum):
    """States for the internal State Machine. Can be used as a status."""
    RESET = enum.auto()
    FIND_DEVICE = enum.auto()
    INITIALIZE = enum.auto()
    CONNECTED = enum.auto()
    DISCONNECTED = enum.auto()
    REINITIALIZE = enum.auto()


class WriteDataFunction(Protocol):
    """Function to be used when writing serial data during device test and initialization."""
    def __call__(self, data: bytes, flush: bool = True) -> None:
        ...


class SerialDevice(Device):
    """Serial Device interface to be used with DeviceThread.
    
    This provides the basic functionality for connecting to and communicating
    with serial devices.
    """
    START_BYTES: Optional[bytes] = None
    device_auto_number = 0

    def __init__(self,
                 name: Optional[str] = None,
                 port: Optional[str] = None,
                 **kwargs) -> None:
        """ Create a SerialDevice.

        args:
            name (Optional[str]): The name of a device. If None, one is automatically assigned.
            port (Optional[str]): port to connect to. This will be the *preferred* port.
                However, the select_device will still be called as a fallback.

        pySerial configurations can be passed in as Keyword Arguments to the constructor:
            - baudrate (int) = 9600
            - bytesize (int) = 8
            - parity (str) = 'N'
            - stopbits (float) = 1
            - xonxoff (bool) = False
            - rtscts (bool) = False
            - dsrdtr (bool) = False
        """
        serial_options = {'exclusive': True}
        for option in (
            'baudrate', 'bytesize', 'parity', 'stopbits', 'xonxoff', 'rtscts', 'dsrdtr',
        ):
            if option in kwargs:
                serial_options[option] = kwargs[option]
        self._serial = serial.Serial(**serial_options)
        self.serial_device_info: Optional[ListPortInfo] = None
        self._preferred_port = port

        self._write_lock = threading.RLock()

        self._buffer: bytearray = bytearray()
        self._data_timestamp = 0.0

        self._sd_state_ = SerialDeviceStates(SerialDeviceStates.RESET)
        self.sd_ready = threading.Event()
        """Event that can be waited on to signal the Serial Device is ready to
        send and receive data."""

        if name is not None and isinstance(name, str):
            self.name = name
        else:
            self.name = f'SerialDevice-{SerialDevice.device_auto_number}'
        SerialDevice.device_auto_number += 1

    # TODO: move public facing methods here (e.g.: write, reinitialize).

    def wait_until_ready(self, timeout=10, check_interval=0.5) -> None:
        """Wait until device is ready, checking periodically for KeyboardInterrupt."""
        final_time = time.time() + timeout
        wait_time = min(check_interval, timeout)
        while not self.sd_ready.wait(wait_time):
            current_time = time.time()
            if current_time > final_time:
                raise TimeoutError('Device not ready by timeout.')
            wait_time = min(check_interval, final_time - current_time)


    def tick(self, wait) -> None:
        try:
            self._sd_state_machine(wait)
        except OSError:
            logger.exception(
                'SerialDevice %s: Device disconnected, attempting to recover.',
                self.name)
            self._sd_state = SerialDeviceStates.RESET
        except StopSignaled:
            raise
        except SerialDeviceDisconnectedError:
            raise
        except Exception as e:  # pylint: disable=invalid-name,broad-except
            logger.exception(
                'SerialDevice %s: Device failed with exception (%r). Trying to recover...',
                self.name, e)
            self._sd_state = SerialDeviceStates.RESET

    def _sd_state_machine(self, wait: WaitFn) -> None:
        # FUTURE: Change this to a match-case block when using Python 3.10+
        if self._sd_state == SerialDeviceStates.RESET:
            self._sd_reset()
        elif self._sd_state == SerialDeviceStates.REINITIALIZE:
            self._sd_reinitialize(wait)
        elif self._sd_state == SerialDeviceStates.FIND_DEVICE:
            self._sd_find_device(wait)
        elif self._sd_state == SerialDeviceStates.INITIALIZE:
            self._sd_initialize(wait)
        elif self._sd_state == SerialDeviceStates.CONNECTED:
            self._sd_connected()
        elif self._sd_state == SerialDeviceStates.DISCONNECTED:
            raise SerialDeviceDisconnectedError(
                f'Disconnected SerialDevice {self.name!r} trying to run.')
        else:
            logger.error(
                'SerialDevice %s: State machine in a bad state: %d',
                self.name, self._sd_state.value)
            self._sd_state = SerialDeviceStates.RESET

    def _sd_reset(self) -> None:
        self.sd_ready.clear()
        if not self._serial.closed:
            self._serial.close()
        self._sd_state = SerialDeviceStates.FIND_DEVICE

    def _sd_find_device(self, wait: WaitFn) -> None:
        listed_ports = list(list_ports.comports())
        preferred_port = [port for port in listed_ports if port.device == self._preferred_port]
        if preferred_port:
            listed_ports.remove(preferred_port[0])
        selected_devices = chain(preferred_port, self.select_devices(listed_ports))
        for device_info in selected_devices:
            # Make connection to selected Device.
            if self._serial.is_open:
                self._serial.close()
            self._serial.port = device_info.device
            try:
                self._serial.open()
            except SerialException:
                self._serial.port = None
                continue
            self._buffer.clear()

            # Test device.
            logger.debug('SerialDevice %s: Connected to and testing %s', self.name, device_info)
            result = self._sd_test_device(device_info, wait)
            if result:
                break
        else:
            # No devices were selected in the for loop.
            if self._serial.is_open:
                self._serial.close()
            # No need to check the return value because we're returning immediately.
            wait(RETRY_CONNECTION_DELAY_S)
            return
        self.serial_device_info = device_info
        self.device_selected(device_info)
        self._sd_state = SerialDeviceStates.INITIALIZE

    def _sd_test_device(self, device_info: ListPortInfo, wait: WaitFn) -> bool:
        test_device_gen = self.test_device(device_info, self._sd_stateless_write)
        if isinstance(test_device_gen, bool):
            # self.test_device is just a function; accept its evaluation.
            return test_device_gen
        return self._sd_process_wait_generator(test_device_gen, wait)

    def _sd_process_wait_generator(
            self,
            gen: Generator[Optional[float], tuple[bytes, Messages], Any],
            wait: WaitFn,
            ) -> Any:
        """Manage the delay and serial communicatiion for a pre-connected generator.

        A None or float yielded from gen will delay by either the default for
        the Device Thread or the specified time in seconds, respectively. Then,
        new data will be obtained from the serial port and it will be processed
        and sent to the generator.
        
        Returns: value returned from the generator.
        Raises: TypeError if yielded result cannot be used as a timeout parameter.
        """
        try:
            result = next(gen)
            while True:
                # TODO: Add some kind of repeat limit here. We don't want to get
                #       stuck in an infinite loop testing the device.

                # One cannot simply pass result into wait() because None
                # will block indefinitely until the event becomes signaled
                # and, at which point, the thread must be stopped.
                if result is None:
                    if wait():
                        # wait() signaled that the device thread is trying to close.
                        raise StopSignaled
                elif isinstance(result, (int, float)) and result > 0.0:
                    if wait(timeout=result):
                        # wait() signaled that the device thread is trying to close.
                        raise StopSignaled
                else:
                    raise TypeError(
                        f'Invalid value yielded from generator;'
                        f' Optional positive number expected (received {result!r})')
                self._sd_get_data()
                data = bytes(self._buffer)
                messages = self._sd_process_data()
                for message in messages:
                    logger.debug('SerialDevice %s ProcessGen: Parsed: %s', self.name, message)
                result = gen.send((messages, data))
        except StopIteration as e:
            return e.value

    def _sd_reinitialize(self, wait: WaitFn) -> None:
        logger.debug('Re-testing serial device.')
        result = self._sd_test_device(self.serial_device_info, wait)
        if not result:
            logger.error('SerialDevice Reinitialize unexpectedly failed Device Test. Resetting.')
            self._sd_state = SerialDeviceStates.RESET
            return
        self._sd_state = SerialDeviceStates.INITIALIZE

    def _sd_initialize(self, wait: WaitFn) -> None:
        """Initialize State Tick"""
        init_gen = self.on_initialize(self._sd_stateless_write)  # pylint: disable=assignment-from-no-return
        if init_gen is not None:
            self._sd_process_wait_generator(init_gen, wait)
        self._sd_state = SerialDeviceStates.CONNECTED
        self.sd_ready.set()

    def _sd_connected(self) -> None:
        """Connected State Tick"""
        self._sd_get_data()
        messages = self._sd_process_data()
        for message in messages:
            #logger.debug('SerialDevice %s: Parsed: %s', self.name, message)
            self.handle_message(message, self._data_timestamp)
        #if self._buffer:
        #    logger.debug('SerialDevice %s: Remaining buffer: %s',
        #                 self.name, self._buffer.hex(sep=' '))

    def _sd_get_data(self) -> None:
        """Look for data waiting on the serial port and add it to the buffer."""
        new_data = self._serial.read_all()
        self._data_timestamp = time.time()
        self._buffer.extend(new_data)
        #if new_data:
        #    logger.debug('SerialDevice %s: received %d bytes: %s',
        #                 self.name, len(new_data), new_data.hex(sep=' '))

    def _sd_process_data(self) -> Messages:
        """Parse the data in the buffer according to the protocol."""
        received_messages = []
        start_index = 0
        while start_index < len(self._buffer):
            if self.START_BYTES is not None:
                next_index = self._buffer.find(self.START_BYTES, start_index)
                if next_index == -1:
                    break
            else:
                next_index = start_index
            try:
                message, message_len = self.parse_data(self._buffer[next_index:])
            except NotEnoughData:
                break
            except ParserError:
                start_index += 1
            else:
                if next_index != 0:
                    logger.warning('SerialDevice %s: Discarded data %s',
                                   self.name, self._buffer[:next_index].hex(' '))
                del self._buffer[:next_index+message_len]
                start_index = 0
                received_messages.append(message)
        if start_index > 0:
            logger.warning('SerialDevice %s: Discarded data %s',
                            self.name, self._buffer[:start_index].hex(' '))
            del self._buffer[:start_index]
        return received_messages

    def _sd_stateless_write(self, data: bytes, flush: bool = True) -> None:
        """Take the write lock and write binary data to serial device.
        
        Unlike the write method, this doesn't check the SerialDevice State.
        """
        with self._write_lock:
            self._serial.write(data)
            if flush:
                self._serial.flush()
            #logger.debug('SerialDevice %s: wrote %d bytes: %s',
            #             self.name, len(data), data.hex(sep=' '))

    def write(self, data: bytes, flush: bool = True) -> None:
        """Take the write lock and write binary data to serial device."""
        with self._write_lock:
            if self._sd_state != SerialDeviceStates.CONNECTED:
                # TODO: This should probably be a NotConnectedError or similar.
                raise SerialDeviceError('Cannot Write; Device is not connected.')
            self._serial.write(data)
            if flush:
                self._serial.flush()
            #logger.debug('SerialDevice %s: wrote %d bytes: %s',
            #             self.name, len(data), data.hex(sep=' '))

    def reinitialize(self, timeout: float) -> None:
        """Re-initialize the Serial Device.

        Force the SerialDevice to go through the device test (normally a part of
        the FIND_DEVICES state) and the INITIALIZE state again.
        """
        if self._sd_state != SerialDeviceStates.CONNECTED:
            raise RuntimeError('SerialDevice can only be reinitialized while it is connected.')

        self.sd_ready.clear()
        self._sd_state = SerialDeviceStates.REINITIALIZE

        self.wait_until_ready(timeout=timeout)

    def close(self) -> None:
        if self._sd_state == SerialDeviceStates.DISCONNECTED:
            return
        try:
            if self._sd_state == SerialDeviceStates.CONNECTED:
                def wait_adapter(timeout: Optional[float] = None) -> bool:
                    """Adapts time.sleep to a Device WaitFn."""
                    if timeout is None:
                        # TODO: timeout duration should be based on the device_thread period.
                        timeout = 0.5
                    time.sleep(timeout)
                    return False
                init_gen = self.on_close(self._sd_stateless_write)  # pylint: disable=assignment-from-no-return
                if init_gen is not None:
                    self._sd_process_wait_generator(init_gen, wait_adapter)
        finally:
            try:
                self._serial.close()
            finally:
                self.sd_ready.clear()
                self._sd_state = SerialDeviceStates.DISCONNECTED

    @property
    def _sd_state(self) -> None:
        return self._sd_state_

    @_sd_state.setter
    def _sd_state(self, state: SerialDeviceStates) -> None:
        if self._sd_state_ == state:
            return
        logger.info('SerialDevice %s: Changing state to %s',
                    self.name, state.name)
        self._sd_state_ = state

    def select_devices(
            self, listed_ports: list[ListPortInfo]) -> Iterable[ListPortInfo]:
        """Generator for selecting a device to connect to.

        This can (and probably should) be overridden.

        Args:
            listed_ports (Iterable[ListPortInfo]): an iterable of ports given by
                `serial.tools.list_ports`. Yield any/all of these to connect to.
        Yields:
            port to try to connect to.

        Note: A filtered list of ListPortInfo objects can also be returned.
        """
        for port in listed_ports:
            yield port

    @abc.abstractmethod
    def test_device(
            self,
            device_info: ListPortInfo,
            write: WriteDataFunction,
            ) -> PreConnectionGenerator:
        """Test the selected device to determine if it is the expected one.

        Yielding None is similar to requesting the next set of data:
        `(messages, data) = yield <wait_duration>`. The data that is sent to
        the generator after yielding consists of a tuple with Messages parsed
        through `parse_data()` and the received data itself.

        Yielding for more data will automatically wait for the period value set
        in the DeviceThread running this Device (i.e.: the default timeout set
        in the wait function passed in to the tick() method). Yielding a
        positive floating point value will wait for the time specified, useful
        especially if the device requires more time to respond than the normal
        tick period.

        Returns: Boolean indicating if the device is correct.
        """

    def device_selected(self, device_info: ListPortInfo) -> None:
        """ Called after the device has been tested and confirmed. """

    # NOTE: on_initialize is intentionally not abstract.
    def on_initialize(
            self, write: WriteDataFunction) -> Union[None, PreConnectionGenerator]:
        """
        After the connection has been made, optionally perform additional
        initialization before marking the SerialDevice ready to use.

        on_initialize can be used as a Generator similar to test_device.
        """

    @abc.abstractmethod
    def parse_data(self, data: bytearray) -> tuple[Message, int]:
        """
        Parse data into a valid message. Message can be anything, and is
        represented here by a Message TypeVar.

        This must return a tuple of the data and the number of bytes of data
        consumed.
        """

    @abc.abstractmethod
    def handle_message(self, message: Message, timestamp: float) -> None:
        """Handle successfully parsed messages."""

    # NOTE: on_close is intentionally not abstract.
    def on_close(
            self, write: WriteDataFunction) -> Union[None, PreConnectionGenerator]:
        """
        Called when the user calls this device's close() method if the device
        is in the Connected State.

        Allows for sending commands to cleanly shut device down.

        on_close can be used as a Generator similar to test_device.
        """
