"""Thread to periodically update Device objecs and allow them to stop properly."""
import logging
import threading
from typing import Optional

from .device import Device, StopSignaled


logger = logging.getLogger(__name__)


class DeviceThread(threading.Thread):
    """Runner for ABC Device objects.

    Period in-between runs is settable (default: 0.1 s) or can be None, in which
    case the Device should use the wait method during its tick call to prevent
    high CPU usage.
    """
    def __init__(self,
                 device: Device,
                 period: Optional[float] = 0.1,
                 *,
                 name: Optional[str] = None,
                 daemon: Optional[bool] = True) -> None:
        if period is not None and period <= 0.0:
            raise ValueError(f'period cannot be negative. (received: {period})')
        self.period = period
        self.device = device

        self._should_stop = threading.Event()

        super().__init__(name=name, daemon=daemon)

    def run(self) -> None:
        def decorated_wait(timeout: Optional[float] = self.period) -> bool:
            """Changes the default timeout of self._should_stop.wait to this thread's period."""
            return self._should_stop.wait(timeout)
        try:
            while not self._should_stop.is_set():
                self.device.tick(decorated_wait)
                if self.period is not None:
                    # FUTURE: This is good enough, but we could make it more accurate.
                    self._should_stop.wait(self.period)
        except StopSignaled:
            pass
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.exception('DeviceThread-breaking unhandled exception: %s', e)
        finally:
            self._should_stop.set()

        # Attempt to clean-up device. If the normal loop failed, this may also fail.
        try:
            self.device.close()
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.exception('DeviceThread: Unhandled exception during cleanup: %s', e)

    def stop(self) -> None:
        """Stop and wait for this thread to complete."""
        self._should_stop.set()
        self.join()
