"""
Handle Messages as a SerialDevice Mixin.

Lets the user define what a periodic message should be and provides a retry
mechanism by looking for an expected result.
"""
import abc
from collections import deque
from collections.abc import Callable
from contextlib import contextmanager
import logging
import threading
import time
from typing import NamedTuple, Optional, TypeVar

from .parsing import Message
from .serial_device import SerialDevice


logger = logging.getLogger(__name__)


PeriodicMessage = TypeVar('PeriodicMessage')

class TimestampedMessage(NamedTuple):
    """Timestamp - Message pair."""
    timestamp: float
    message: Message

class TimestampedPeriodicMessage(NamedTuple):
    """Timestamp - PeriodicMessage pair."""
    timestamp: float
    message: PeriodicMessage

ResponseCallback = Callable[[Message], bool]


class ExpectedResponseError(Exception):
    """Expected Response was not received Error."""


class MessageHandlerMixin(SerialDevice):
    """ Provide more flexibility over message handling such as separate periodic
    message parsing and handling call and response scenarios.
    """
    def __init__(
            self,
            retry_count: int = 3,
            periodic_messages_enabled: bool = False,
            periodic_message_timeout: float = 5,
            periodic_buffer_len: int = 1000,
            general_buffer_len: int = 1000,
            **kwargs) -> None:
        """
        kwargs:
            retry_count (int): The number of times to retry when waiting for a response.
            periodic_messages_enabled (bool): An indicator that the periodic
                messages should be enabled; it doesn't actually enable the
                messages.
            periodic_message_timeout (float): Tries to re-enable periodic
                messages after this many seconds elapses of not receiving any.
            buffer_len (int): Size of the circular buffers used for periodic and general messages.
        """
        super().__init__(**kwargs)

        self._retry_count = retry_count
        self.periodic_messages_state = periodic_messages_enabled
        self._periodic_messages_temporarily_flipped = False
        self.periodic_message_timeout = periodic_message_timeout
        self.last_periodic_message = 0.0

        self._periodic_buffer_len = periodic_buffer_len
        self._periodic_messages: deque[TimestampedPeriodicMessage] = deque(
            maxlen=periodic_buffer_len)
        self.periodic_messages_ready = threading.Event()

        self._general_buffer_len = general_buffer_len
        self._general_messages: deque[TimestampedMessage] = deque(maxlen=general_buffer_len)
        self.general_messages_ready = threading.Event()

        self._response_callback: Optional[ResponseCallback] = None
        self._response_received = threading.Event()
        self._received_response: Optional[TimestampedMessage] = None

    def _sd_connected(self) -> None:
        super()._sd_connected()
        if ((self.periodic_messages_state and not self._periodic_messages_temporarily_flipped)
            or (not self.periodic_messages_state and self._periodic_messages_temporarily_flipped)
        ):
            current_time = time.time()
            if current_time - self.last_periodic_message > self.periodic_message_timeout:
                logger.info('%s: Periodic Messages are stale. Sending start command.', self.name)
                with self._write_lock:
                    self.last_periodic_message = current_time
                    self.periodic_messages_start_command()

    def write_wait_response(
            self,
            data: bytes,
            response_callback: ResponseCallback,
            flush: bool = True,
            retry_count: Optional[int] = None,
            timeout: float = 1.5,
            ) -> TimestampedMessage:
        """Write data and wait for a valid response (as checked by response_callback).
        
        Args:
            data (bytes): data to pass through to SerialDevice.Write()
            response_callback (ResponseCallback): determines if the response was appropriate.
            flush (bool): passed through to SerialDevice.Write()
            retry_count (Optional[int]): If not None, override the retry_count set in __init__.
            """
        if retry_count is None:
            retry_count = self._retry_count
        elif not (isinstance(retry_count, int) and retry_count > 0):
            raise ValueError(f'retry_count must be a positive int (not {retry_count!r})')
        with self._write_lock:
            for _attempt in range(retry_count):
                try:
                    self._response_received.clear()
                    self._response_callback = response_callback
                    self.write(data, flush=flush)
                    # TODO: Use a timeout value from either SerialDevice or one from the __init__.
                    response_received = self._response_received.wait(timeout=timeout)
                    if response_received:
                        return self._received_response
                finally:
                    self._response_callback = None
                    self._received_response = None
            raise ExpectedResponseError

    def handle_message(self, message: Message, timestamp: float) -> None:
        try:
            periodic_message = self.is_periodic(message, timestamp)
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.exception(
                '%s: Unhandled exception in is_periodic(): %s, message=%r', self.name, e, message)
            return
        if periodic_message is not None:
            try:
                self.handle_periodic_message(periodic_message, timestamp)
            except Exception as e:  # pylint: disable=broad-exception-caught
                logger.exception(
                    '%s: Unhandled exception in handle_periodic_message(): %s,'
                    ' message=%r, periodic_message=%r', self.name, e, message, periodic_message)
            self.last_periodic_message = timestamp
            return
        if self._response_callback is not None:
            try:
                expected_response = self._response_callback(message)
            except Exception as e:  # pylint: disable=broad-exception-caught
                logger.exception(
                    '%s: Unhandled exception in response callback: %s, message=%r',
                    self.name, e, message)
            else:
                if expected_response:
                    self._received_response = TimestampedMessage(
                        timestamp=timestamp, message=message)
                    self._response_received.set()
        try:
            self.handle_general_message(message, timestamp)
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.exception(
                '%s: Unhandled exception in handle_general_message(): %s, message=%r',
                self.name, e, message)

    def start_periodic_messages(self) -> None:
        """Start periodic messaging and also set the internal flag."""
        with self._write_lock:
            if self.periodic_messages_state and not self._periodic_messages_temporarily_flipped:
                return
            self.periodic_messages_start_command()
            self.last_periodic_message = time.time()
            self.periodic_messages_state = True
            self._periodic_messages_temporarily_flipped = False

    def stop_periodic_messages(self) -> None:
        """Stop periodic messaging and also set the internal flag."""
        with self._write_lock:
            if not self.periodic_messages_state:
                return
            self.periodic_messages_stop_command()
            self.periodic_messages_state = False

    @contextmanager
    def periodic_messages_enabled(self):
        """A context manager that enables periodic messaging within the block.
        
        Raises a RuntimeError if the periodic messages are currently enabled.
        """
        if self.periodic_messages_state:
            raise RuntimeError('Messages already enabled. Context state undefined.')
        try:
            self.start_periodic_messages()
            self._periodic_messages_temporarily_flipped = True
            yield
        finally:
            self.stop_periodic_messages()
            self._periodic_messages_temporarily_flipped = False

    @contextmanager
    def periodic_messages_disabled(self):
        """A context manager that disables periodic messaging within the block.
        
        Raises a RuntimeError if the periodic messages are currently disabled.
        """
        if not self.periodic_messages_state:
            raise RuntimeError('Messages already disabled. Context state undefined.')
        try:
            self.stop_periodic_messages()
            self._periodic_messages_temporarily_flipped = True
            yield
        finally:
            self.start_periodic_messages()
            self._periodic_messages_temporarily_flipped = False

    def handle_periodic_message(self, message: PeriodicMessage, timestamp: float) -> None:
        """ This is called with messages deemed periodic. They may already have
        been processed by is_periodic.

        By default, this simply adds the messages to the periodic message
        circular buffer. If the buffer is not used, this can be overridden in
        the derived class.

        Args:
            message (PeriodicMessage): Message as determined by or created in
                is_periodic(). 
            timestamp (float): Time when the serial message was received.
        """
        self._periodic_messages.append(
            TimestampedPeriodicMessage(timestamp=timestamp, message=message))
        self.periodic_messages_ready.set()

    def clear_periodic_messages(self) -> None:
        """Clear messages in the periodic message buffer."""
        # TODO: Put a lock around these?
        self._periodic_messages.clear()
        self.periodic_messages_ready.clear()

    def get_periodic_messages(self) -> list[TimestampedPeriodicMessage]:
        """Get all available periodic messages."""
        all_items = []
        while self._periodic_messages:
            all_items.append(self._periodic_messages.popleft())
        self.periodic_messages_ready.clear()
        return all_items

    def handle_general_message(self, message: Message, timestamp: float) -> None:
        """ This is called with messages not handled by the periodic message
        handler and also not waited on as a response.

        By default, this simply adds the messages to the general message
        circular buffer. If the buffer is not used, this can be overridden in
        the derived class.

        Args:
            message (Message): Message as parsed by parse_data().
            timestamp (float): Time when the serial message was received.
        """
        self._general_messages.append(TimestampedMessage(timestamp=timestamp, message=message))
        self.general_messages_ready.set()

    def clear_general_messages(self) -> None:
        """Clear messages in the general message buffer."""
        # TODO: Put a lock around these?
        self._general_messages.clear()
        self.general_messages_ready.clear()

    def get_general_messages(self) -> list[TimestampedMessage]:
        """Get all available general messages."""
        all_items = []
        while self._general_messages:
            all_items.append(self._general_messages.popleft())
        self.general_messages_ready.clear()
        return all_items

    @abc.abstractmethod
    def is_periodic(self, message: Message, timestamp: float) -> Optional[PeriodicMessage]:
        """ Determine if the parsed message is periodic. If so, return the
        PeriodicMessage (which may be `message` if no processing needs to be
        done to determine its periodicity). Otherwise, return None.

        Note: This is called on _every_ message received, so it should determine
        if the message is **not** periodical as succinctly as possible.
        
        Args:
            message (Message): Message as parsed by parse_data().
            timestamp (float): Time when the serial message was received.
        """

    def periodic_messages_start_command(self, **kwargs) -> None:
        """How to command the SerialDevice to start periodic messages.
        
        Note: When called from `start_periodic_messages`, no `kwargs` are provided.
        """

    def periodic_messages_stop_command(self, **kwargs) -> None:
        """How to command the SerialDevice to stop periodic messages.
        
        Note: When called from `start_periodic_messages`, no `kwargs` are provided.
        """
