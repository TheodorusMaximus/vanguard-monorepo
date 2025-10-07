"""Emulate an echo server serving random GPS and PPM-M data.

Goals:
- [x] Call the echo server from synchronous code.
- [x] Pass data from synchronous code into a circular buffer.
- [x] Grab the data from within the async code and forward it.
- [x] Listen for new clients when the previous one disconnects.
- [x] Provide a mechanism to cancel the task from sync code (a _really_ nice-to-have)
- [ ] (Impl.) change prints to use logger.

Note: Some goals required a mutex lock. They were changed to not require one because
they now use `collections.deque` for the circular buffer, which is thread-safe.
"""
from collections import deque
from functools import partial
import itertools
import json
import random
import time
import traceback
from typing import Awaitable, Callable, TypeVar

import trio

from nah.__about__ import version


PORT = 8082
PROTOCOL = 1
RetT = TypeVar('RetT')

longitude_counter = itertools.count(-90, 0.00017)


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
            done_callback=self._done_callback)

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

    def send_data(self, data: bytes) -> None:  # TODO: make this _send_data
        """Provide data to be sent to the EchoServer's client."""
        self._data.append(data)

    def _schedule_function_callback(self, task_callback):
        if self._is_finished:
            raise RuntimeError('Finished EchoServer is getting tasks scheduled.')
        self._task_queue.append(task_callback)

    def _done_callback(self, message):
        print(f'TODO: Log Me! done_callback called! {message}')
        self._is_finished = True

    async def _cancelable_task(
            self,
            async_fn: Callable[..., Awaitable[RetT]],
            *args) -> RetT:
        """Starting task. It allows all the async code to be cancelled from one point."""
        with self._cancel_scope:
            return await async_fn(*args)


async def echo_server_main(data_deque: deque):
    """Listen for and accept connections. Provide framework for one-client-at-a-time."""
    while True:
        try:
            async with trio.open_nursery() as nursery:
                with trio.CancelScope() as cancel_scope:
                    print(f'Echo Server: Listening for client on port {PORT}')
                    _handle_client = partial(handle_client, cancel_scope, data_deque)
                    await trio.serve_tcp(_handle_client, PORT, handler_nursery=nursery)
                print('Echo Server: Client connected. Server stopped listening.')
        except trio.BrokenResourceError:
            print('Echo Server: Client disconnected.')
        except KeyboardInterrupt:
            break
        except Exception as e:  # pylint: disable=broad-exception-caught
            print(traceback.format_exc())
            print(f'Echo Server raised exception: {e!r}')


async def handle_client(
        server_cancel_scope: trio.CancelScope,
        data_deque: deque,
        socket_stream: trio.SocketStream) -> None:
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


def get_ppmm_data() -> bytes:
    """Build a PPMM message."""
    message = json.dumps(
        {
            'type': 'PPMM',
            'ppmm': round(random.triangular(30, 200, 60), 1),
            'status': 0,
            'time': round(time.time(), 3),
        }
    )
    return (message + '\n').encode('utf-8')


def get_gps_data() -> bytes:
    """Build a GPS message."""
    message = json.dumps(
        {
            'type': 'GPS',
            'lat': round(random.triangular(44.9, 45.1), 6),
            'lon': round(next(longitude_counter), 6),
            'alt': round(random.triangular(295, 305), 2),
            'gps_time': round(time.time(), 0),
            'status': 0,
            'time': round(time.time(), 3),
        }
    )
    return (message + '\n').encode('utf-8')


def main() -> None:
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
            print('Echo Server: Max time exceeded. Cancelling.')
            echo_server.stop()
            break
        if current_time > next_gps_message:
            next_gps_message += GPS_PERIOD
            echo_server.send_data(get_gps_data())
        if current_time > next_rmld_message:
            next_rmld_message += RMLD_PERIOD
            echo_server.send_data(get_ppmm_data())
        echo_server.run_tasks()
        time.sleep(0.05)
    # Note: After Trio guest mode ends, Ctrl-C doesn't really work as expected
    # (e.g.: during a time.sleep() call).


if __name__ == '__main__':
    main()
