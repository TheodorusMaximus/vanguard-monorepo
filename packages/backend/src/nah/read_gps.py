"""Module to interface with the GPS."""
import calendar
import logging
from pathlib import Path  # for MockGPSThread
import random
import threading
import time
from typing import Optional

import gps

from .common import Coordinate3D, Seconds
from .echo_server import EchoServer
from .reporting import Report, CSVDataLogger


logger = logging.getLogger(__name__)


class GPSThread(threading.Thread):
    """Monitor GPS data from gpsd and provide an interface to the main thread.

    Note: Readings within a half second of each other are discarded.

    Argument report is **only** optional when __init__ is called from
    MockGPSThread.__init__
    """
    def __init__(
            self,
            report: Optional[Report],
            echo_server: EchoServer,
            coord: Coordinate3D = None) -> None:
        self._should_stop = threading.Event()

        self.coordinate_lock = threading.Lock()
        self._fresh_event = threading.Event()
        self._coordinate = coord
        self.coordinate_time:Seconds = 0.0
        self.status = 'Uninitialized'
        self.time_offset:Seconds = 0.0

        self.tpv_report = None

        self.session = None
        self.devices = []

        self._echo_server = echo_server
        if report is not None:
            self._data_logger = CSVDataLogger(
                'gps_data.csv.bz2',
                60,
                'time,mode,lat,lon,alt,altHAE,geoidSep,gps_time'.split(','),
            )
            report.register_data_logger(self._data_logger, 'GPS')

        super().__init__(daemon=True, name='GPSThread')

    def run(self) -> None:
        """Run thread polling the gpsd for new coordinates."""
        prev_status = ''
        while not self._should_stop.is_set():
            try:
                if self.status != prev_status:
                    logger.info('GPS status change: %s', self.status)
                    prev_status = self.status

                if self.session is None:
                    self.session = gps.gps()
                    self.session.stream(flags=gps.WATCH_JSON)

                report = next(self.session)
                self._handle_report(report)
            except ConnectionRefusedError:
                self.status = 'GPS Error: Disconnected'
                self._should_stop.wait(timeout=5)  # Prevent the logs from blowing up.
            except Exception as e:  # pylint: disable=broad-except, invalid-name
                self.session = None
                self.status = 'GPS Error: General Error'
                logger.exception('Error in GPS runtime: %s', e)
                self._should_stop.wait(timeout=5)  # Prevent the logs from blowing up.
        if self.session is not None:
            del self.session

    def _handle_report(self, report) -> None:
        """Handle GPS message."""
        if report['class'] == 'TPV':
            self._handle_TPV_report(report)
        elif report['class'] == 'DEVICE':
            self._handle_DEVICE_report(report)
        elif report['class'] == 'DEVICES':
            self._handle_DEVICES_report(report)

    def _handle_TPV_report(self, report) -> None:  # pylint: disable=invalid-name
        """Handle TPV message; gives information about current position."""
        time_ = time.time()
        if (time_ - self.coordinate_time) < 0.5:
            return

        lon = getattr(report, 'lon', '')
        lat = getattr(report, 'lat', '')
        alt = getattr(report, 'altMSL', '')
        alt_hae = getattr(report, 'altHAE', '')
        geoid_sep = getattr(report, 'geoidSep', '')
        tpv_time = getattr(report, 'time', 'N/A')

        if report['mode'] == 1:
            self.status = 'GPS Error: No Fix'
        elif report['mode'] in (2, 3):
            with self.coordinate_lock:
                self.status = 'Okay'
                self._coordinate = Coordinate3D(lon, lat, alt)
                self.coordinate_time = time_
                self.tpv_report = report
                self._fresh_event.set()
        elif report['mode'] == 0:
            self.status = 'GPS Error: Unknown mode (0)'
        else:
            self.status = 'GPS Error: Unlisted mode'
            logger.warning('Malformed TPV report received: %r', report)

        csv_data = [
            time_,
            report['mode'],
            lat,
            lon,
            round(alt, 2) if alt else alt,
            round(alt_hae, 2) if alt_hae else alt_hae,
            round(geoid_sep, 2) if geoid_sep else geoid_sep,
            tpv_time,
        ]
        self._data_logger.buffer_data(csv_data)

        gps_time = 0.0
        if tpv_time != 'N/A':
            gps_time = self.parse_timestring(tpv_time)
            new_offset = gps_time - time_
            if abs(new_offset - self.time_offset) > 60:
                self.time_offset = new_offset
                logger.info('GPS: time offset from the system by %d seconds.', self.time_offset)
        status_code = 2  # other error
        if self.status == 'Okay':
            status_code = 0
        elif 'No Fix' in self.status:
            status_code = 1
        elif 'Disconnected' in self.status:
            status_code = 3
        self._echo_server.send_gps_data(
            lat if lat else 0.0,
            lon if lon else 0.0,
            alt if alt else 0.0,
            gps_time,
            status_code,
            time_)

    def _handle_DEVICE_report(self, report) -> None:  # pylint: disable=invalid-name
        """Handle DEVICE message; indicates change in attached devices."""
        path = getattr(report, 'path', None)
        activated = getattr(report, 'activated', None)
        if activated and path not in self.devices:
            self.devices.append(path)
            logger.info('GPS Device Connected: %s', path)
        elif not activated and path in self.devices:
            self.devices.remove(path)
            if not self.devices:
                logger.info('GPS Device Disconnected: %s', path)
                self.status = 'GPS Error: Disconnected'
        logger.info('GPS Device Info: %s', report)

    def _handle_DEVICES_report(self, report) -> None:  # pylint: disable=invalid-name
        """Handle the initial DEVICES message. Devices given are the only ones attached."""
        devices = report['devices']
        new_devices = []
        for device in devices:
            path = device['path']
            new_devices.append(path)
            if path not in self.devices:
                logger.info('GPS Device Connected: %s', path)
                logger.info('GPS Device Info: %s', device)
            else:
                self.devices.remove(path)
        for path in self.devices:
            logger.info('GPS Device Disconnected: %s', path)
        self.devices = new_devices
        if not self.devices:
            self.status = 'GPS Error: Disconnected'

    def stop(self) -> None:
        """Stop and wait for this thread to complete.

        After this, the fresh_coordinates property will always return True."""
        self._should_stop.set()
        self._fresh_event.set()
        self.join()

    def get_coord_ts_status(self) -> tuple[Coordinate3D, Seconds, str]:
        """Get a timestamped coordinate and current status."""
        with self.coordinate_lock:
            self._fresh_event.clear()
            return (self._coordinate, self.coordinate_time, self.status)

    @property
    def fresh_coordinates(self) -> bool:
        """Returns True if new coordinates have been received."""
        return self._fresh_event.is_set()

    @staticmethod
    def parse_timestring(timestring: str) -> float:
        """Convert GPSd timestamps to Unix time."""
        unix_time = calendar.timegm(time.strptime(timestring, '%Y-%m-%dT%H:%M:%S.%fZ'))
        _, ms = timestring.split('.')
        if len(ms[:-1]) != 3:
            raise ValueError(f'Invalid number of ms digits ({len(ms[:-1])}) in {timestring}.')
        ms = int(ms[:-1], 10)  # ms_time is in the RE format r'\d{3}Z'
        return unix_time + (ms / 1000)


class MockGPSThread(GPSThread):
    """Mock GPS Thread used in testing that gets its coordinates from a file."""
    def __init__(
            self,
            filename: str,
            additional_height: float,
            echo_server: EchoServer,
            randomize_errors: bool,
            ) -> None:
        logger.debug('Adding %s m to Mock GPS altitude coords', additional_height)
        file = Path(filename)

        if file.suffix.lower() == '.kml':
            timestamped_points = self.parse_kml(file, additional_height)
        elif '.csv' in file.suffixes:
            timestamped_points = self.parse_csv(file, additional_height)
        else:
            raise ValueError(f'csv, kml file types not detected: {filename}')

        if not timestamped_points:
            raise RuntimeError(f'Timestamped data not found within {filename}')

        timestamped_points.sort(key=lambda x: x[0])
        self.points = timestamped_points

        self.randomize_errors = randomize_errors

        self.coord_offset = 0
        self.coord_offset_delta = 1 / 180  # 20 seconds ~ 1/3 mile

        # The Condition object's wait() is used to block this thread for a given
        # amount of time.
        self.condition_update = threading.Condition()

        super().__init__(None, echo_server)

    @staticmethod
    def parse_csv(csv_filename: Path, additional_height:float) -> list[tuple[float, Coordinate3D]]:
        """Parse a CSV file to get timestamped GPS data."""
        # pylint: disable=import-outside-toplevel
        import bz2
        import csv
        # pylint: enable=import-outside-toplevel
        timestamped_coords = []
        try:
            if '.bz2' in csv_filename.suffixes:
                file = bz2.open(csv_filename, 'rt', compresslevel=5)
            else:
                file = open(csv_filename, 'rt', encoding='utf-8')
            reader = csv.reader(file)
            _ = next(reader)  # discard header row
            for row in reader:
                if row[1] not in ('2', '3'):  # mode
                    continue
                timestamp = float(row[0])
                lat = float(row[2])
                lon = float(row[3])
                alt = float(row[4]) + additional_height
                coord = Coordinate3D(lon=lon, lat=lat, alt=alt)
                timestamped_coords.append((timestamp, coord))
        finally:
            file.close()
        return timestamped_coords

    @staticmethod
    def parse_kml(kml_filename: Path, additional_height:float) -> list[tuple[float, Coordinate3D]]:
        """Parse a KML file to get timestamped GPS data. (Obsolete)"""
        # pylint: disable=import-outside-toplevel
        import re
        from fastkml import kml
        # pylint: enable=import-outside-toplevel
        with open(kml_filename, 'rb') as file:
            data = file.read()
        k = kml.KML()
        k.from_string(data)

        doc:kml.Document = list(k.features())[0]
        known_folder = [folder for folder in doc.features() if folder.name=='Known Points'][0]

        timestamped_points = []

        for feature in known_folder.features():
            feature:kml.Placemark
            if 'Point' in feature.name:
                try:
                    match = re.search(r'Timestamp: (\d+\.\d+)', feature.description)
                    timestamp = float(match.group(1))
                    # Just grab the coordinates from the description
                    match = re.search(
                        r'Coord.*: (-?\d+\.\d+), (-?\d+\.\d+), (-?\d+\.\d+)',
                        feature.description)
                    lat = float(match.group(1))
                    lon = float(match.group(2))
                    alt = float(match.group(3)) + additional_height
                    timestamped_points.append((timestamp, Coordinate3D(lon, lat, alt)))
                except:  # pylint: disable=bare-except
                    logger.exception('Failed parsing point.')
        return timestamped_points

    def run(self) -> None:
        """Grab coordinates from file until they run out."""
        while not self._should_stop.is_set():
            offset = time.time() - self.points[0][0]
            for timestamp, coordinate in self.points:
                current_time = time.time()
                target_time = timestamp + offset
                while current_time < (target_time) and not self._should_stop.is_set():
                    wait_time = target_time - current_time
                    if wait_time > 5:
                        with self.condition_update:
                            self.status = 'GPS Error: No Fix'
                            self.condition_update.wait(5)
                        wait_time -= 5
                    else:
                        with self.condition_update:
                            self.condition_update.wait(wait_time)
                    current_time = time.time()
                if self._should_stop.is_set():
                    break
                with self.coordinate_lock:
                    self.status = 'Okay'
                    if self.randomize_errors and random.uniform(0, 10) <= 1:
                        self._coordinate = Coordinate3D(0, 0, 0)
                        self.coordinate_time = 0
                    else:
                        self._coordinate = Coordinate3D(
                            *(element+self.coord_offset for element in coordinate))
                        self.coordinate_time = target_time
                    self._fresh_event.set()
                status_code = 2  # other error
                if self.status == 'Okay':
                    status_code = 0
                elif 'No Fix' in self.status:
                    status_code = 1
                elif 'Disconnected' in self.status:
                    status_code = 3
                self._echo_server.send_gps_data(
                    coordinate.lat,
                    coordinate.lon,
                    coordinate.alt,
                    target_time,
                    status_code,
                    current_time)
            self.coord_offset += self.coord_offset_delta


def standalone_test():
    """Test GPS Functionality."""
    # pylint: disable=W,E,R,C,I
    USE_MOCK_GPS = False

    from pathlib import Path

    from .echo_server import MockEchoServer
    from .reporting import LogManager
    from .common import init_global_config

    init_global_config()
    log_manager = LogManager()
    log_manager.start(Path('logs/gps_test.txt'))
    logging.basicConfig(
        filename=log_manager.session_log,
        filemode='w',
        level=logging.DEBUG,
        format='%(asctime)s,%(levelname)s,%(message)s'
    )
    report = Report(log_manager)

    if USE_MOCK_GPS:
        t = MockGPSThread('tests/regular_route.kml', 100)
    else:
        t = GPSThread(report, MockEchoServer())
    print(f'New Coord: {t.get_coord_ts_status()}')
    t.start()
    start_time = time.time()
    while time.time() < start_time + 15:
        # in this example, you could replace the polling with:
        # t._fresh_event.wait()
        # TODO? make _fresh_event public?
        if t.fresh_coordinates:
            print(f'New Coord: {t.get_coord_ts_status()}')
    t.stop()
    # pylint: enable=W,E,R,C,I


if __name__ == '__main__':
    standalone_test()
