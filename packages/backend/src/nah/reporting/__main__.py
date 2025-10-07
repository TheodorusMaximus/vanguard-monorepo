from pathlib import Path

from ..common import GasMeas, Coordinate3D, init_global_config

from .csv_data_logger import CSVDataLogger
from .data_logger import DataLogger
from .log_manager import LogManager
from .report import Report


def test_code():
    """Function to test stuff during development."""
    #  pylint: disable=W,E,I,C,R
    init_global_config()
    log_manager = LogManager()
    log_manager.start()
    report = Report(log_manager)

    gps_data_logger = CSVDataLogger(
        'gps_data.csv.bz2',
        60,
        'time,mode,lat,lon,alt,gps_time'.split(','),
    )
    report.register_data_logger(gps_data_logger, 'GPS Data Logger')

    rmld_data_logger = DataLogger('raw_data.txt.bz2', 10)
    report.register_data_logger(rmld_data_logger, 'RMLD Data Logger')

    extra_logger = DataLogger('fake_dataset.txt.bz2', 1, b'Message:\r\n--------\r\n')
    report.register_data_logger(extra_logger, 'Extra Logger')
    extra_logger.buffer_data(b'This data set is fake!\r\n')

    empty_logger = DataLogger('empty_dataset.txt.bz2', 1)
    report.register_data_logger(empty_logger, 'Empty Logger')

    empty_init_data_logger = DataLogger(
        'empty_init_dataset.txt.bz2', 1, b'This should not write\r\n'
    )
    report.register_data_logger(empty_init_data_logger, 'Empty Init Data Logger')

    map_data = list(
        map(
            lambda x: (
                Coordinate3D(lon=-94.137 - x / 100, lat=45.238 + x / 100, alt=10 * x + 10),
                GasMeas((x / 10) * 200),
            ),
            range(20),
        )
    )
    for t, (coord, gas_meas) in enumerate(map_data):
        gps_data_logger.buffer_data((t, 3, coord.lat, coord.lon, coord.alt, ''))
        rmld_data_logger.buffer_data(
            b'!DAT '
            + str(gas_meas).encode('ascii')
            + b'0.0 0.0 0.0 0.0 0x00000000 0x00000000 0x00000000 0.0 0.0 0.0 0.0 0.0 0 0.0 0.0 0.0'
            b' 0x00000000 0.0 0.0 0.0 '
            + str(t // 10).encode('ascii')
            + b' '
            + str((t % 10) * 100).encode('ascii')
            + b'\r\n'
        )
    report.generate(start_new_report=False, package_path=Path('reports/report.zip'))
    # report.generate(start_new_report=False, package_path=None)

    print('Iterating Log Paths:')
    for path in log_manager.iter_log_paths():
        print(' -', path)
    #  pylint: enable=W,E,I,C,R


if __name__ == '__main__':
    test_code()
