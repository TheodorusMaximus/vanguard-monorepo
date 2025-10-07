"""Module for quickly getting devices set up and communicating."""
from .device import Device, WaitFn, DeviceError

from .serial_device import SerialDevice
from .config_mixin import ConfigMixin
from .message_handler_mixin import MessageHandlerMixin, ExpectedResponseError
from .message_handler_mixin import ResponseCallback, TimestampedMessage, TimestampedPeriodicMessage

from .parsing import NotEnoughData, ParserError

from .device_thread import DeviceThread
