"""The controller collects and holds the data. It is its own thread."""

import logging
from threading import Thread, Timer, Event
import subprocess
import time

from .airplane import Airplane
from . import common
from .devices import DeviceThread
from .echo_server import EchoServer
from .gimbal import LoggingGimbal
from .pipeline import Pipeline
from .rangefinder import Rangefinder, MockRangefinder
from .read_gps import GPSThread, MockGPSThread
from .reporting import Report, RuntimeLogger
from . import rmld
from .tracker import Tracker


logger = logging.getLogger(__name__)


class ControllerThread(Thread):
    """Process the sensor data and act as an interface for the GUI."""

    def __init__(self, args, report: Report, echo_server: EchoServer, period=0.1) -> None:
        self.runtime_logger = RuntimeLogger()

        self._should_stop = Event()
        self.period = period  # Wait self.period between loops. Actual period is slightly higher.
        self.report = report
        self.airplane = Airplane()
        self.pipeline = Pipeline()
        self.pipeline.load_from_config()

        if args.mock_rmld:
            self.rmld = rmld.MockRMLD(echo_server)
            self.rmld_thread = DeviceThread(
                self.rmld,
                period=1 / rmld.MOCK_SAMPLES_PER_S,
                name='Mock_RMLD_Thread',
            )
        else:
            self.rmld = rmld.RMLD(report, echo_server)
            self.rmld_thread = DeviceThread(
                self.rmld,
                period=1 / rmld.SAMPLES_PER_S,
                name='RMLD_Thread',
            )
        self.rmld_thread.start()

        if args.mock_gps:
            self.gps_thread = MockGPSThread(
                args.mock_gps, args.mock_height, echo_server, args.mock_random_errors
            )
        else:
            self.gps_thread = GPSThread(report, echo_server)
        self.gps_thread.start()

        # Give the RMLD a chance to lock onto a device before the gimbal looks.
        self.rmld.wait_for_fresh_data(3)

        self.gimbal = LoggingGimbal(report, 25, echo_server)  # 25 -> 40 Hz
        self.gimbal_thread = DeviceThread(self.gimbal, name='Gimbal Thread')
        self.gimbal_thread.start()
        self.gimbal.ready.wait(3)

        if args.mock_rf:
            self.rangefinder = self.rangefinder_thread = MockRangefinder(report=report)
        else:
            # FUTURE: Set the Main Rangefinder address=1
            self.rangefinder = Rangefinder(report, echo_server)
            self.rangefinder_thread = DeviceThread(self.rangefinder, name='Main Rangefinder')
        self.rangefinder_thread.start()

        self.gps_coords = common.Coordinate3D(0.0, 0.0, 0.0)
        self.gps_timestamp = 0.0
        self.gps_status = 'Initializing...'

        self.tracker = Tracker(self.airplane, self.gimbal, self.pipeline)

        super().__init__(name='Controller Thread', daemon=True)

    def run(self) -> None:
        while not self._should_stop.is_set():
            try:
                # TODO: This whole loop body should be placed in a try/except block.
                if self.gps_thread.fresh_coordinates:
                    coords, timestamp, status = self.gps_thread.get_coord_ts_status()
                    self.gps_timestamp = timestamp
                    self.gps_coords = coords
                    self.gps_status = status
                    self.airplane.set_coords(coords, timestamp)
                else:
                    self.gps_status = self.gps_thread.status

                self.airplane.angles = self.gimbal.plane_angles
                self.airplane.laser_angles = self.gimbal.laser_angles

                rangefinder_readings = self.rangefinder.get_periodic_messages()
                if rangefinder_readings:
                    # Just use the most recent rangefinder reading.
                    rf_timestamp, rf_message = rangefinder_readings[-1]
                    self.airplane.set_rangefinder(rf_message.distance_m, rf_timestamp)

                # TODO: _laser_coord should be included in the sensors output for
                # the KML output, but also needs to be aligned with the maximum RMLD
                # reading.
                _laser_coord, _laser_coord_0_roll = self.airplane.laser_coord()
                # NOTE: self.airplane.laser_coord() must be called before tracker.perform
                self.tracker.perform()

                self._should_stop.wait(self.period)
            except Exception as e:  # pylint: disable=broad-exception-caught
                logger.exception('Uncaught exception in the controller thread: %r', e)

    def stop(self) -> None:
        """Stop and wait for the thread to finish."""
        self._should_stop.set()
        self.join()

        self.runtime_logger.update()
        self.gps_thread.stop()
        self.rmld_thread.stop()
        self.gimbal_thread.stop()
        self.rangefinder_thread.stop()

    def delete_report_data(self) -> None:
        """Delete reporting data."""
        self.report.delete_report_data()

    def get_airplane_stats(self) -> tuple[common.Coordinate3D, float]:
        """Get airplane extrapolated position and speed."""
        return (self.airplane.extrapolate(), self.airplane.speed_mph)

    def initiate_rmld_selftest(self) -> None:
        """Command the RMLD to initiate a self-test."""
        self.rmld.start_self_test()

    def initiate_shutdown(self) -> None:
        """Spawn a thread that will initiate a shutdown in 3 seconds.

        Program must be run with root privilege to work.
        """
        self.report.generate(start_new_report=False)
        timer = Timer(3.0, shutdown)
        timer.start()


def time_since(timestamp: common.Seconds) -> str:
    """Return a human readable string of the difference between timestamp and now."""
    return f'{round(time.time()-timestamp, 1)} seconds'


def shutdown() -> None:
    """Command the Raspberry Pi to shutdown."""
    try:
        subprocess.run(['sudo', 'poweroff'], check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        logger.exception('Shutdown failed.')
