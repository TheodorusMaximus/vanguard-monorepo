"""This is the real entry-point to the program."""
import argparse
import logging
from pathlib import Path
from threading import Condition

from .__about__ import version as nah_version
from .echo_server import EchoServer
from . import common as nah_common
from .controller import ControllerThread
from .reporting import LogManager, Report, MaxFilesizeHandler
from . import server


logger = logging.getLogger(__name__)


LOG_FORMAT = '%(asctime)s,%(levelname)s,%(message)s'
MAX_LOGGING_FILESIZE = 1 * 1024 * 1024


def main(name: str) -> None:
    """ The main entry-point to the program. Go forth, do great things! """
    nah_common.init_global_config()
    args = parse_cmd_line_args()

    log_manager = LogManager()

    set_up_logging(args, log_manager)

    try:
        logger.info('Starting main program %s (Version: %s)', name, nah_version)

        pod_designation = nah_common.config.get_and_ensure('pod_designation', 'Unset')
        logger.info('Pod Designation: %s', pod_designation)

        report = Report(log_manager)

        echo_server = EchoServer()

        controller_thread = ControllerThread(args, report, echo_server)
        controller_thread.start()

        ui = server.EndpointsServer(name, controller_thread)  # pylint: disable=invalid-name
        ui.start()

        try:
            cv = Condition()  # pylint: disable=invalid-name
            while True:
                with cv:
                    ui.tick()
                    echo_server.run_tasks()
                    if echo_server.is_finished:
                        raise KeyboardInterrupt
                    cv.wait(0.05)
        except KeyboardInterrupt:
            pass
        finally:
            controller_thread.stop()
            echo_server.stop()
            report.generate(start_new_report=False)
            ui.quit()
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.exception('Uncaught exception in the main thread: %r', e)
    logger.info('%s finished.', name)


def parse_cmd_line_args() -> argparse.Namespace:
    """Set up and Parsing of the Command-Line Args."""
    parser = argparse.ArgumentParser(description='Pipeline Gas Leak Detector')
    logging_group = parser.add_argument_group('Logging')
    logging_group.add_argument(
        '--log-level', type=int, default=20,
        help='Set logging level: 10-DEBUG, 20-INFO, 30-WARNING, 40-ERROR, 50-CRITICAL',
    )
    logging_group.add_argument(
        '--log-path', '-l', default=None, type=Path,
        help='Specify the log path instead of auto-generating one.',
    )
    logging_group.add_argument(
        '--quiet', '-q', action='store_true',
        help='Do not print logs to STDOUT.',
    )

    testing_group = parser.add_argument_group('Testing')
    testing_group.add_argument(
        '--mock-gps', '-G',
        default=None, nargs='?', const='output/test_output.kml',
        help='Mock GPS Values from data in MOCK_GPS (default: output/test_output.kml).',
    )
    MOCK_HEIGHT_DEFAULT=0  # pylint: disable=invalid-name
    testing_group.add_argument(
        '--mock-height', '-H',
        type=float, default=MOCK_HEIGHT_DEFAULT,
        help=f'Mock GPS height in meters (default: {MOCK_HEIGHT_DEFAULT}m).',
    )
    testing_group.add_argument(
        '--mock-random-errors', action='store_true',
        help='Mock GPS random 0,0,0 coordinate errors.',
    )
    testing_group.add_argument(
        '--mock-rmld', '-R', action='store_true',
        help='Create a Mock RMLD Device that gives somewhat random values based on execution time.',
    )
    testing_group.add_argument(
        '--mock-rf', action='store_true',
        help='Create a Mock Rangefinder Device that gives'
             ' somewhat random values based on execution time.',
    )
    return parser.parse_args()


def set_up_logging(args: argparse.Namespace, log_manager: LogManager) -> Path:
    """Set up logging and printing logs to STDOUT.

    Returns the Path object of the log file used.
    """
    if args.log_path is not None:
        log_file = log_manager.start(args.log_path)
    else:
        log_file = log_manager.start()

    rot_file_handler = MaxFilesizeHandler(
        log_file, 'a', maxBytes=MAX_LOGGING_FILESIZE, backupCount=0)
    logging.basicConfig(
        format=LOG_FORMAT,
        level=args.log_level,
        handlers=[rot_file_handler],
        )

    if not args.quiet:
        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(args.log_level)
        sh_formatter = logging.Formatter(LOG_FORMAT)
        stream_handler.setFormatter(sh_formatter)
        logger.addHandler(stream_handler)
        del stream_handler, sh_formatter

    return log_file


if __name__ == '__main__':
    main('unnamed')
