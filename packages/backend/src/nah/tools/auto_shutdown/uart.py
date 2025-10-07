"""Detect when to shutdown based on the RPi UPSPack Standard V3P output."""
import subprocess
from typing import Optional

import trio
try:
    from trio_serial import SerialStream
except ImportError:
    from trio_serial_windows import SerialStream
import typer


def main(port: str = '/dev/ttyAMA0') -> None:
    """Detect and automatically shutdown system based on UPS power status."""
    trio.run(_main, port)


async def _main(port: str) -> None:
    """Auto Shutdown entry point."""
    async with SerialStream(port, baudrate=9600) as serial_port:
        async with trio.open_nursery() as nursery:
            nursery.start_soon(monitor_serial_port, serial_port, nursery)


async def monitor_serial_port(serial_port: SerialStream, nursery: trio.Nursery) -> None:
    """Monitor to see whether external power is applied to the UPS and signal accordingly.
    
    Serial data will have "Vin GOOD" or "Vin NG" if external power is or is not
    applied, respectively. Sample Data:
    b'$ SmartUPS V3.2P,Vin GOOD,BATCAP 100,Vout 5250 $\n'
    b'$ SmartUPS V3.2P,Vin NG,BATCAP 100,Vout 5250 $\n'
    """
    data = bytearray()
    cancel_shutdown: Optional[trio.Event] = None
    while True:
        new_data = await serial_port.receive_some()
        data.extend(new_data)
        lines = data.split(b'\n')
        for line in lines[:-1]:
            if cancel_shutdown is None:
                if b'NG' in line:
                    cancel_shutdown = trio.Event()
                    nursery.start_soon(shutdown, cancel_shutdown)
            elif b'GOOD' in line:
                cancel_shutdown.set()
                cancel_shutdown = None
        data = lines[-1]


async def shutdown(cancel_event: trio.Event) -> None:
    """Initiate a shutdown sequence after 5 seconds unless cancelled."""
    print('Power removed. Shutdown countdown started.')
    with trio.move_on_after(5):
        await cancel_event.wait()
        print('Power restored. Cancelling shutdown countdown.')
        return
    try:
        subprocess.run(['sudo', 'poweroff'], check=True)
    except FileNotFoundError:
        print('Shutdown failed. "sudo" not found.')
    except subprocess.CalledProcessError:
        print('Shutdown failed. Likely insufficient privileges.')


if __name__ == '__main__':
    typer.run(main)
