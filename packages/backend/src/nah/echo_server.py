"""Emulate an echo server serving data such as GPS and PPM-M data."""

from collections import deque
from functools import partial
import json
import logging
import time
from typing import Awaitable, Callable, TypeVar

from exceptiongroup import BaseExceptionGroup, catch
import trio

from .__about__ import version


logger = logging.getLogger(__name__)

PORT = 8082
PROTOCOL = 2

RetT = TypeVar('RetT')


class EchoServer:
    """Start echo_server_main using Trio guest mode and handle the event loop."""

    # Ideally, this would be a singleton. I don't think you want more than one
    # guest mode session running at a time. This one in particular has a fixed
    # port.
    #
    # The following gist helped immensely with getting Trio guest mode working:
    # https://gist.github.com/guilledk/7bfb3ac6cd64c6a933abccd548283508
    def __init__(self) -> None:
        self._is_finished = False
        self._task_queue = deque()
        self._data = deque(maxlen=660)  # 660: about a minute's worth of data.

        self._cancel_scope = trio.CancelScope()
        trio.lowlevel.start_guest_run(
            self._cancelable_task,
            echo_server_main,
            self._data,
            run_sync_soon_threadsafe=self._schedule_function_callback,
            done_callback=self._done_callback,
        )

    def run_tasks(self) -> None:
        """Run through the accumulated tasks. Should be done every time through the event loop."""
        if self._is_finished:
            return
        while True:
            try:
                task = self._task_queue.popleft()
                task()
            except IndexError:
                break

    def stop(self) -> None:
        """Stop the EchoServer."""
        if not self._cancel_scope.cancel_called:
            self._cancel_scope.cancel()
        self.run_tasks()
        self._is_finished = True

    @property
    def is_finished(self) -> bool:
        """Flag to determine if the echo server has finished running."""
        return self._is_finished

    def _send_data(self, data: bytes) -> None:
        """Provide data to be sent to the EchoServer's client."""
        self._data.append(data)

    def _schedule_function_callback(self, task_callback):
        if self._is_finished:
            raise RuntimeError('Tasks are being scheduled for finished EchoServer.')
        self._task_queue.append(task_callback)

    def _done_callback(self, message):
        logger.info('Trio tasks finished with: %s', message)
        self._is_finished = True

    async def _cancelable_task(self, async_fn: Callable[..., Awaitable[RetT]], *args) -> RetT:
        """Starting task. It allows all the async code to be cancelled from one point."""
        with self._cancel_scope:
            return await async_fn(*args)

    def send_ppmm_data(self, ppmm: float, status: int, time_: float) -> None:
        """Send a PPMM message from the echo server."""
        self._send_data(get_ppmm_data(ppmm, status, time_))

    def send_gps_data(
        self,
        lat: float,
        lon: float,
        alt: float,
        gps_time: float,
        status: int,
        time_: float,
    ) -> None:
        """Send a GPS message from the echo server."""
        self._send_data(get_gps_data(lat, lon, alt, gps_time, status, time_))

    def send_rangefinder_data(self, dist_m: float, time_: float) -> None:
        """Send a RF message from the echo server."""
        self._send_data(get_rangefinder_data(dist_m, time_))

    def send_gimbal_data(
        self,
        time_: float,
        imu_deg: float,
        imu_pitch_deg: float,
        imu_yaw_deg: float,
        frame_deg: float,
    ) -> None:
        """Send an Angle message from the echo server."""
        self._send_data(get_gimbal_data(time_, imu_deg, imu_pitch_deg, imu_yaw_deg, frame_deg))


def general_exception_handler(excgroup: BaseExceptionGroup) -> None:
    """Print messages for unhandled exceptions."""
    for exc in excgroup.exceptions:
        logger.exception('Echo Server raised unhandled exception: %r', exc)


async def echo_server_main(data_deque: deque):
    """Listen for and accept connections. Provide framework for one-client-at-a-time."""
    running = True

    def handle_keyboard_interrupt(_excgroup: BaseExceptionGroup) -> None:
        """Kill the running while loop."""
        nonlocal running
        running = False

    while running:
        with catch(
            {
                trio.BrokenResourceError: lambda excg: logger.info(
                    'Echo Server: Client disconnected.'
                ),
                KeyboardInterrupt: handle_keyboard_interrupt,
                Exception: general_exception_handler,
            }
        ):
            async with trio.open_nursery() as nursery:
                with trio.CancelScope() as cancel_scope:
                    logger.info('Echo Server: Listening for client on port %d', PORT)
                    _handle_client = partial(handle_client, cancel_scope, data_deque)
                    await trio.serve_tcp(_handle_client, PORT, handler_nursery=nursery)
                logger.info('Echo Server: Client connected. Server stopped listening.')


async def handle_client(
    server_cancel_scope: trio.CancelScope, data_deque: deque, socket_stream: trio.SocketStream
) -> None:
    """Send client Server Message and start up data sender and mock data providers."""
    server_cancel_scope.cancel()  # Signal server to stop listening.
    await socket_stream.send_all(get_server_data())
    async with trio.open_nursery() as nursery:
        nursery.start_soon(data_sender, data_deque, socket_stream)
        nursery.start_soon(data_from_client, socket_stream)


async def data_sender(data_deque: deque, socket_stream: trio.SocketStream) -> None:
    """Send queued data."""
    while True:
        try:
            data = data_deque.popleft()
            await socket_stream.send_all(data)
        except IndexError:
            await trio.sleep(0.05)  # NOTE: Using a value of 0 here causes an infinite loop!


async def data_from_client(socket_stream: trio.SocketStream) -> None:
    """Ignore the data that is received."""
    async for _data in socket_stream:
        pass


def get_server_data() -> bytes:
    """Build a server message."""
    message = json.dumps(
        {
            'type': 'Server',
            'sw_version': version,
            'protocol': PROTOCOL,
            'time': round(time.time(), 3),
        }
    )
    return (message + '\n').encode('utf-8')


def get_ppmm_data(ppmm: float, status: int, time_: float) -> bytes:
    """Build a PPMM message."""
    message = json.dumps(
        {
            'type': 'PPMM',
            'ppmm': round(ppmm, 1),
            'status': status,
            'time': round(time_, 3),
        }
    )
    return (message + '\n').encode('utf-8')


def get_gps_data(
    lat: float, lon: float, alt: float, gps_time: float, status: int, time_: float
) -> bytes:
    """Build a GPS message."""
    message = json.dumps(
        {
            'type': 'GPS',
            'lat': round(lat, 6),
            'lon': round(lon, 6),
            'alt': round(alt, 2),
            'gps_time': round(gps_time, 0),
            'status': status,
            'time': round(time_, 3),
        }
    )
    return (message + '\n').encode('utf-8')


def get_rangefinder_data(dist_m, time_: float) -> bytes:
    """Build a RF message."""
    message = json.dumps(
        {
            'type': 'RF',
            'id': 1,
            'dist_m': round(dist_m, 1),
            'time': round(time_, 3),
        }
    )
    return (message + '\n').encode('utf-8')


def get_gimbal_data(
    time_: float,
    imu_deg: float,
    imu_pitch_deg: float,
    imu_yaw_deg: float,
    frame_deg: float,
) -> bytes:
    """Build an Angle message."""
    message = json.dumps(
        {
            'type': 'Angle',
            'imu_deg': round(imu_deg, 4),
            'imu_pitch_deg': round(imu_pitch_deg, 4),
            'imu_yaw_deg': round(imu_yaw_deg, 4),
            'frame_deg': round(frame_deg, 4),
            'time': round(time_, 3),
        }
    )
    return (message + '\n').encode('utf-8')


class MockEchoServer:
    """Merely contains the methods that are normally called from users."""

    def send_ppmm_data(self, ppmm: float, status: int, time_: float) -> None:
        """Send a PPMM message from the echo server."""

    def send_gps_data(
        self,
        lat: float,
        lon: float,
        alt: float,
        gps_time: float,
        status: int,
        time_: float,
    ) -> None:
        """Send a GPS message from the echo server."""

    def send_rangefinder_data(self, dist_m: float, time_: float) -> None:
        """Send a RF message from the echo server."""

    def send_gimbal_data(
        self,
        time_: float,
        imu_deg: float,
        imu_pitch_deg: float,
        imu_yaw_deg: float,
        frame_deg: float,
    ) -> None:
        """Send an Angle message from the echo server."""


def sample_usage() -> None:
    """Provides sample usage for the EchoServer class."""
    echo_server = EchoServer()
    max_run_time_in_seconds = 10.0  # to demonstrate cancelling the server.
    start_time = time.time()
    GPS_PERIOD = 1.0  # pylint: disable=invalid-name
    RMLD_PERIOD = 0.1  # pylint: disable=invalid-name
    next_gps_message = start_time + GPS_PERIOD
    next_rmld_message = start_time + RMLD_PERIOD
    while not echo_server.is_finished:
        current_time = time.time()
        if current_time - start_time > max_run_time_in_seconds:
            logger.debug('Echo Server: Max time exceeded. Cancelling.')
            echo_server.stop()
            break
        if current_time > next_gps_message:
            next_gps_message += GPS_PERIOD
            echo_server.send_gps_data(10, 12, 14, round(time.time()), 0, time.time())
        if current_time > next_rmld_message:
            next_rmld_message += RMLD_PERIOD
            echo_server.send_ppmm_data(15, 0, time.time())
        echo_server.run_tasks()
        time.sleep(0.05)
    # Note: After Trio guest mode ends, Ctrl-C doesn't really work as expected
    # (e.g.: during a time.sleep() call).


if __name__ == '__main__':
    sample_usage()
