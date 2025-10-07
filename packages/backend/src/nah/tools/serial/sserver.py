"""Pass Serial data as a TCP Client."""
from functools import partial
from typing import Awaitable

import trio
try:
    from trio_serial import SerialStream
except ImportError:
    from trio_serial_windows import SerialStream
import typer


def main(
        serial_port: str,
        baudrate: int,
        port: int = 8079,
    ) -> None:
    """Create a TCP Server for a serial device."""
    try:
        trio.run(_main, serial_port, baudrate, port)
    except KeyboardInterrupt:
        pass


async def _main(serial_port: str, baudrate: int, port: int) -> None:
    """Set up serial port and proxy port."""
    serial_port = escape_port_name(serial_port)
    async with SerialStream(serial_port, baudrate=baudrate) as serial_port_stream:
        async with trio.open_nursery() as nursery:
            from_network_send_channel, process_from_network_channel = trio.open_memory_channel(64)
            to_network_send_channel, process_to_network_channel = trio.open_memory_channel(64)

            network_handler_ = partial(
                network_handler, from_network_send_channel, process_to_network_channel)

            nursery.start_soon(
                receive_serial_data, serial_port_stream, to_network_send_channel)
            nursery.start_soon(
                send_serial_data, serial_port_stream, process_from_network_channel)
            nursery.start_soon(serve_tcp_single_listener, network_handler_, port)


async def receive_serial_data(
        port: SerialStream,
        forward_to_network: trio.MemorySendChannel,
        ) -> None:
    """Get serial data from the port and pass it off to the network handler."""
    while True:
        data = await port.receive_some()
        await forward_to_network.send(data)


async def send_serial_data(
        port: SerialStream,
        process_from_network: trio.MemorySendChannel,
        ) -> None:
    """Send serial data received from the network."""
    async for data in process_from_network:
        await port.send_all(data)


async def network_handler(
        from_network_channel: trio.MemorySendChannel,
        to_network_channel: trio.MemoryReceiveChannel,
        socket_stream: trio.SocketStream,
        ) -> None:
    """Start network tasks, handing them the current connection's trio.SocketStream."""
    async with trio.open_nursery() as nursery:
        nursery.start_soon(network_reader, from_network_channel, socket_stream)
        nursery.start_soon(network_writer, to_network_channel, socket_stream)


async def network_reader(
        from_network_channel: trio.MemorySendChannel,
        socket_stream: trio.SocketStream,
        ) -> None:
    """Read from the connected network and pass off the data."""
    while True:
        data = await socket_stream.receive_some()
        if data:
            await from_network_channel.send(data)


async def network_writer(
        to_network_channel: trio.MemoryReceiveChannel,
        socket_stream: trio.SocketStream,
        ) -> None:
    """Write data to the connected network."""
    async for data in to_network_channel:
        await socket_stream.send_all(data)


#  START: Single Listener Pattern
async def serve_tcp_single_listener(handler: Awaitable, port: int):
    """TCP Server that only accepts a single listener at a time."""
    while True:
        try:
            async with trio.open_nursery() as nursery:
                with trio.CancelScope() as cancel_scope:
                    handler_ = partial(stop_listening, handler, cancel_scope)
                    await trio.serve_tcp(handler_, port, handler_nursery=nursery)
        except trio.BrokenResourceError:
            print('Connection to the client was broken. Listening for next client...')
        except KeyboardInterrupt:  # pylint: disable=try-except-raise
            raise
        except Exception as exc:  # pylint: disable=broad-exception-caught
            print(f'TCP Server exception raised: {exc!r}')


async def stop_listening(
        handler: Awaitable,
        cancel_server_scope: trio.CancelScope,
        socket_stream: trio.SocketStream,
    ) -> None:
    """Cancel the listening server and then handle the accepted listener."""
    cancel_server_scope.cancel()
    await handler(socket_stream)
#  END: Single Listener Pattern


def escape_port_name(port: str) -> str:
    """Checks for COM ports 10 or larger and automatically escapes them."""
    if 'COM' not in port:
        return port
    if '\\\\.\\' in port:
        return port
    number = int(port.rsplit('COM')[-1])
    if number >= 10:
        port = '\\\\.\\' + port
        print(f'Serial port escaped as: {port}')
    return port


if __name__ == '__main__':
    typer.run(main)
