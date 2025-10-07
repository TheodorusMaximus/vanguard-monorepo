"""The RMLD class to be used with the RMLDThread."""

import logging
from pathlib import Path
import time

import typer

from ..common import init_global_config
from ..devices import DeviceThread
from ..echo_server import MockEchoServer
from .. import reporting

from . import RMLD, MockRMLD


logger = logging.getLogger(__name__)


def main(mock_rmld: bool = False, duration: int = 30):
    """A simple "test" of the RMLD module."""
    init_global_config()

    log_path = Path('logs/rmld_test.txt')
    log_manager = reporting.LogManager()
    log_manager.start(log_path)
    logging.basicConfig(
        filename=log_manager.session_log,
        filemode='w',
        level=logging.DEBUG,
        format='%(asctime)s,%(levelname)s,%(message)s',
    )
    print(f'Logging to: {log_path.absolute()}')
    report = reporting.Report(log_manager)
    echo_server = MockEchoServer()

    try:
        # Stuff to test here:
        logger.debug('Before thread creation: %s s', time.time())
        if mock_rmld:
            rmld_device = MockRMLD(echo_server)
            rmld_thread = DeviceThread(rmld_device)
        else:
            rmld_device = RMLD(report, echo_server)
            rmld_thread = DeviceThread(rmld_device)
        logger.debug('Before starting thread..')
        logger.debug('measurements: %s', rmld_device.measurements())
        # rmld_thread.run()  # WARNING! For profiling only.
        rmld_thread.start()
        logger.debug('Waiting for valid data..')
        rmld_device.wait_for_fresh_data()
        logger.debug('After thread creation: %s s', time.time())

        start_time = time.time()
        measure_time = start_time + 2
        end_time = start_time + duration
        current_time = time.time()
        while current_time < end_time:
            # Start the self-test approximately 10 seconds after start_time.
            if start_time + 9 < current_time < start_time + 12:
                rmld_device.start_self_test()
            if current_time > measure_time:
                measure_time = current_time + 2
                reading = rmld_device.measurements()
                logger.debug('gas meas, time, status, average, f1: %s', reading)
                print(f'gas meas, time, status, average, f1: {reading}')
                print(f'Meas. taken. Remaining time: {round(end_time-current_time, 2)}')
            current_time = time.time()
            if measure_time > current_time:
                time.sleep(measure_time - current_time)
            current_time = time.time()
        reading = rmld_device.measurements()
        logger.debug('gas meas, time, status, average, f1: %s', reading)
        print(f'gas meas, time, status, average, f1: {reading}')
        print('measurement logged.')
    except KeyboardInterrupt:
        pass
    finally:
        report.generate(start_new_report=False)
        rmld_thread.stop()
        logger.debug('Final: %s s', time.time())
        print(f'Logged to: {log_path.absolute()}')


if __name__ == '__main__':
    typer.run(main)
