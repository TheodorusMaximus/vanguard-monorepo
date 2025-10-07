"""Standalone program for viewing gimbal angles. Controls the gimbal in a sweep pattern."""
import logging
from pathlib import Path
import time
from typing import Optional

import typer

from .basecam import Gimbal, UrlGimbal
from .commands import ResponseCommands
from .constants import CmdRealtimeDataCustomFlags
from .logging_gimbal import LoggingGimbal
from . import sweep

from ..common import init_global_config
from ..devices import DeviceThread
from ..echo_server import MockEchoServer
from ..reporting import LogManager, Report


logger = logging.getLogger(__name__)


def main(
        logging_gimbal: bool = True,
        url: Optional[str] = None,
        interval_ms: Optional[int] = 25,
        log_path: Optional[Path] = None,
        test_periodic: bool = False,
        sweeper: bool = True,
        pattern: sweep.Patterns = sweep.Patterns.DUMB_SINE.name,
        test_pause_sweeper: bool = False,
        ) -> None:
    """Print angle measurements to the screen."""
    init_global_config()
    if log_path is None:
        log_name = time.strftime('gimbal_%Y%m%d_%H%M%S.txt')
        log_path = Path(log_name)
    log_manager = LogManager()
    log_manager.start(log_path)
    LOG_FORMAT = '%(asctime)s,%(levelname)s,%(message)s'  # pylint: disable=invalid-name
    logging.basicConfig(filename=log_path, format=LOG_FORMAT, level=logging.DEBUG)
    print('Logger Enabled')

    flags = (
        0
        | CmdRealtimeDataCustomFlags.IMU_ANGLES
        | CmdRealtimeDataCustomFlags.TARGET_ANGLES
        | CmdRealtimeDataCustomFlags.TARGET_SPEED
        | CmdRealtimeDataCustomFlags.FRAME_CAM_ANGLE
    )

    if logging_gimbal:
        report = Report(log_manager)
        gimbal = LoggingGimbal(report, interval_ms, MockEchoServer(), flags)
    elif url is not None:
        gimbal = UrlGimbal(url, interval_ms, flags)
    else:
        gimbal = Gimbal(interval_ms, flags)

    gimbal_thread = DeviceThread(gimbal, period=0.05)
    gimbal_thread.start()
    print('Gimbal thread started')

    if test_periodic:
        periodic_stop_time = time.time() + 5
        periodic_resume_time = periodic_stop_time + 5
    else:
        periodic_stop_time = None
        periodic_resume_time = None

    if sweeper and test_pause_sweeper:
        sweeper_pause_time = time.time() + 5
        sweeper_resume_time = sweeper_pause_time + 5
    else:
        sweeper_pause_time = None
        sweeper_resume_time = None

    if sweeper:
        sweeper_thread = sweep.Sweeper(gimbal, 20, 0.75, pattern)
        sweeper_thread.start()
        print(f'Sweeper thread started with pattern {pattern.name}')

    try:
        while True:
            most_recent_periodic_message = None
            while gimbal.processed_messages:
                message = gimbal.processed_messages.pop()
                received_command = message['command']
                if received_command == ResponseCommands.CMD_REALTIME_DATA_CUSTOM:
                    print(
                        'Angles:  '
                        f'IMU: {message["IMU_ANGLES"][0]:5.1f}'
                        f'  TGT: {message["TARGET_ANGLES"][0]:5.1f}'
                        f'  SPD: {message["TARGET_SPEED"][0]:6.1f}'
                        f'  CAM: {message["FRAME_CAM_ANGLE"][0]:5.1f}'
                        f'  TS_MS: {message["TIMESTAMP_MS"]:5d}ms'
                        f'  TS: ..{message["timestamp"] % 1000 :07.3f}'
                        f'  Rcv: ..{message["received"] % 1000 :07.3f}'
                    )
                    most_recent_periodic_message = message
                elif received_command != ResponseCommands.CMD_CONFIRM:
                    print(f'Received response code {ResponseCommands(received_command).name}'
                          f' ({received_command})')
            if most_recent_periodic_message is not None:
                logger.debug(
                    'Most recent angles:  TS:..%07.3f  IMU: %5.1f  CAM: %5.1f',
                    most_recent_periodic_message['timestamp'] % 1000,
                    most_recent_periodic_message['IMU_ANGLES'][0],
                    most_recent_periodic_message['FRAME_CAM_ANGLE'][0],
                )
            current_time = time.time()
            if periodic_stop_time is not None and current_time >= periodic_stop_time:
                periodic_stop_time = None
                gimbal.stop_periodic_messages()
                print('Gimbal: Stopping periodic messages')
            if periodic_resume_time is not None and current_time >= periodic_resume_time:
                periodic_resume_time = None
                gimbal.start_periodic_messages()
                print('Gimbal: Starting periodic messages')
            if sweeper_pause_time is not None and current_time >= sweeper_pause_time:
                sweeper_pause_time = None
                sweeper_thread.pause()
                print('Sweeper: pausing sweep')
            if sweeper_resume_time is not None and current_time >= sweeper_resume_time:
                sweeper_resume_time = None
                sweeper_thread.resume()
                print('Sweeper: resuming sweep')
            time.sleep(0.05)
    except KeyboardInterrupt:
        print('Leaving already?')
        logger.info('KeyboardInterrupt received.')
    except TimeoutError:
        print('TimeoutError: Check that the device is connected and not already in use.')
    finally:
        if logging_gimbal:
            report.generate(start_new_report=False)
        try:
            # Pausing the sweeper centers the gimbal and restores RC.
            if sweeper:
                sweeper_thread.pause()
            if gimbal.ready.is_set():
                print('Commanded to center and restore RC')
                logger.info('Commanded to center and restore RC')
                time.sleep(0.7)
        except RuntimeError:
            pass
        finally:
            gimbal_thread.stop()
            print(f'Log location: {log_path.absolute()}')


if __name__ == '__main__':
    typer.run(main)
