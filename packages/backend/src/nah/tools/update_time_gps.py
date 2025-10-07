"""This program tries to update the system time using GPS and RMLD times.

It must be run with super user privileges (`sudo`).

NOTE: Use the following commands to disable the NTP and change the time for testing.
`sudo timedatectl set-ntp false`
`sudo timedatectl set-time '2023-12-01 10:30:00'`

Author: Nick Gunderson (2022-2025)
"""

import calendar
from datetime import datetime
from pathlib import Path
import time
import threading

import gps

from nah.common import init_global_config
from nah.devices import DeviceThread
from nah.rmld.device import RMLDDevice


CONFIG_FILE_PATH = Path.cwd() / 'gps_time_config.json'
GPS_TIMEOUT_SEC = 30


class GPSTimeoutError(Exception):
    """This error raised when no message comes from GPSd for specified timeout."""


def main():
    """Entry point to the program."""
    config = init_global_config(CONFIG_FILE_PATH)
    print(f'config file location: {CONFIG_FILE_PATH}')
    current_time = time.clock_gettime(time.CLOCK_REALTIME)
    print(f'Prior system time: {current_time}')

    # Try to update to the previous update time
    old_update_time = config.get('update_time', 0.0)
    if old_update_time > current_time:
        try:
            time.clock_settime(time.CLOCK_REALTIME, old_update_time)
        except PermissionError:
            print('PermissionError: Clock not set. Run program with sudo.')
        else:
            print(f'Clock set to old update time: {old_update_time}')
    del old_update_time  # ensure it's not used later on.

    # Give time for the RMLD to connect in case we need the RTC value.
    rmld_device = RMLDDevice()
    rmld_thread = DeviceThread(rmld_device, 0.2, name='RMLD')
    rmld_thread.start()

    # Get the most recent GPS time.
    gps_time = None
    try:
        gps_session = gps.gps()
        gps_session.stream(flags=gps.WATCH_JSON)
    except Exception as e:  # pylint: disable=broad-exception-caught
        print(f'Failed to create gps session. Error: {e!r}')
        rmld_device.sd_ready.wait(6.0)
    else:
        gps_reports = GPSReports(gps_session)
        gps_human_time = ''
        gps_fix_count = 0
        current_time = time.clock_gettime(time.CLOCK_REALTIME)
        final_time = current_time + GPS_TIMEOUT_SEC
        while current_time < final_time:
            try:
                report = gps_reports.get_report(final_time)
            except GPSTimeoutError:
                break

            if report['class'] == 'TPV':
                if 'time' in report:
                    # Time in ISO 8601 format (e.g.: "2022-11-15T18:19:57.000Z").
                    gps_human_time = report['time']
                    time_str = report['time'].split('.')
                    struct_time = time.strptime(time_str[0], '%Y-%m-%dT%H:%M:%S')
                    gps_time = calendar.timegm(struct_time)
                    gps_time += int(time_str[1][0:3]) / 1000  # add ms back in.

                # GPSd recommends 3 consecutive 3D fixes before using time.
                # https://gpsd.io/gpsd_json.html#_tpv
                if report['mode'] == 3:  # 3D fix
                    gps_fix_count += 1
                else:
                    gps_fix_count = 0

                if gps_fix_count >= 3:
                    # 3 consecutive 3D fixes. Break out early.
                    break

            current_time = time.clock_gettime(time.CLOCK_REALTIME)
        gps_reports.soft_stop()

    rmld_time = None
    if rmld_device.sd_ready.is_set():
        rmld_time = rmld_device.time

    if gps_time is not None:
        try:
            time.clock_settime(time.CLOCK_REALTIME, gps_time)
        except PermissionError:
            print('PermissionError: Clock not set. Run program with sudo.')
        else:
            print(f'Clock set to new GPS time: {gps_time}')
        with config:
            config['update_time'] = gps_time
            config['readable_time'] = gps_human_time
            config['update_source'] = 'GPS'
            config['time_updated'] = True
        if rmld_time is not None:
            # Assume that the GPS Time is more accurate.
            error = abs(gps_time - rmld_time)
            FIVE_MINUTES = 300  # pylint: disable=invalid-name
            if error > FIVE_MINUTES:
                rmld_device.time = gps_time
    elif rmld_time is not None and rmld_time > current_time:
        try:
            time.clock_settime(time.CLOCK_REALTIME, rmld_time)
        except PermissionError:
            print('PermissionError: Clock not set. Run program with sudo.')
        else:
            print(f'Clock set to new RMLD time: {rmld_time}')
        with config:
            config['update_time'] = rmld_time
            config['readable_time'] = datetime.fromtimestamp(rmld_time).isoformat()
            config['update_source'] = 'RMLD'
            config['time_updated'] = True
    else:
        config['time_updated'] = False

    rmld_thread.stop()
    print(f'Update time variables: {current_time=} {gps_time=} {rmld_time=}')


class GPSReports(threading.Thread):
    """Get GPS Reports in another thread."""

    def __init__(self, gps_session):
        self.session = gps_session
        self._report = None
        self._report_cv = threading.Condition()
        self._fresh = False

        self.running = True

        super().__init__(name='GPS Reports', daemon=True)
        self.start()

    def run(self):
        while self.running:
            report = next(self.session)
            with self._report_cv:
                self._report = report
                self._fresh = True
                self._report_cv.notify()

    def get_report(self, final_time):
        """Get report by final_time else raise GPSTimeoutError."""
        report = None
        timed_out = False
        with self._report_cv:
            while self.running and not self._fresh:
                current_time = time.time()
                timed_out = not self._report_cv.wait(final_time - current_time)
                if timed_out:
                    raise GPSTimeoutError
            report = self._report
            self._fresh = False
        return report

    def soft_stop(self):
        """Like a typical stop(), but this one might not happen."""
        self.running = False


if __name__ == '__main__':
    main()
