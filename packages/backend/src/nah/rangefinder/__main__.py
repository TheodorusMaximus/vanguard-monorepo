"""Simple application to read the values from the rangefinder and save them to a
log that can be interpreted as a CSV.

The rf_struct module was hacked together for this purpose (but is currently being fixed).
"""

import logging
from pathlib import Path
import time
from typing import Optional

import typer

from ..common import init_global_config
from .. import devices
from .. import echo_server
from .. import reporting

from .rf_struct import Rangefinder
from .mock_rf import MockRangefinder


logger = logging.getLogger(__name__)


def main(  # pylint: disable=too-many-arguments
    port: Optional[str] = None,
    baud_rate: Optional[int] = None,
    log_path: Optional[Path] = None,
    aiming_laser: bool = False,
    continuous_measurements: bool = True,
    address: int = 0x00,
    new_address: Optional[int] = None,
    connection_timeout: int = 10,
    mock_rf: bool = False,
) -> None:
    """Read continuous measurements from the rangefinder, (not currently) stored in log file."""
    init_global_config()

    LOG_FORMAT = '%(asctime)s,%(levelname)s,%(message)s'  # pylint: disable=invalid-name
    if log_path is None:
        log_name = time.strftime('rangefinder_%Y%m%d_%H%M%S.txt')
        log_path = Path(log_name)
    logging.basicConfig(filename=log_path, format=LOG_FORMAT, level=logging.DEBUG)
    print(f'Logging to: {log_path.absolute()}')

    log_manager = reporting.LogManager()
    log_manager.start(log_path)

    report = reporting.Report(log_manager)

    if not mock_rf:
        rangefinder = Rangefinder(
            report,
            echo_server.MockEchoServer(),
            port=port,
            baud_rate=baud_rate,
            init_continuous=continuous_measurements,
            init_aiming_laser=aiming_laser,
            address=address,
        )
        rangefinder_thread = devices.DeviceThread(rangefinder, 0.075)
        rangefinder_thread.start()
    else:
        logger.warning('Using the MockRangefinder. Values are made up.')
        rangefinder_thread = rangefinder = MockRangefinder()

    print(f'Connecting to rangefinder ({connection_timeout}s timeout)...', end='', flush=True)
    if not rangefinder.sd_ready.wait(timeout=connection_timeout):
        print('Connection Failed. Quitting...')
        rangefinder_thread.stop()
        return
    print('connected!')

    try:
        if new_address is not None:
            rangefinder.set_address(new_address)

        try:
            version = rangefinder.get_version()
        except devices.ExpectedResponseError:
            print('Failed to get version information.')
        else:
            print(f'Client: Version info = {version}')

        while True:
            if rangefinder.periodic_messages_ready.wait(1):
                for timestamp, message in rangefinder.get_periodic_messages():
                    print(f'{timestamp:.03f}: {message.distance_m:.1f}m')
    except KeyboardInterrupt:
        print('Shutting Down. Please Wait.')
    finally:
        rangefinder_thread.stop()
        print(f'Log location: {log_path.absolute()}')


if __name__ == '__main__':
    typer.run(main)
