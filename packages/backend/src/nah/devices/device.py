"""Device interface and helpers to be used with DeviceThread."""
import abc
from typing import Callable, Optional


WaitFn = Callable[[Optional[float]], bool]
"""
WaitFn defaults its timeout to use the DeviceThread's period. Returns a flag
signifying that the underlying Device Thread is trying to close.
"""


class DeviceError(Exception):
    """General Device Error"""


class StopSignaled(DeviceError):
    """Wait signaled that the Device Thread is stopping.
    
    Any function that passes along a WaitFn may want to catch this if additional
    cleanup is needed. Generally, this is not needed because the Devices stop
    method will still be called.
    """


class Device(abc.ABC):
    """A Device interface to be used with DeviceThread."""
    @abc.abstractmethod
    def tick(self, wait: WaitFn) -> None:
        """Advance the device execution one tick. To be used by DeviceThread."""

    @abc.abstractmethod
    def close(self) -> None:
        """Attempt to safely close the device. To be used by DeviceThread."""
