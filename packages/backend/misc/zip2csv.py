"""Convert zip file reports to an interpolated CSV file.

Author: Nick Gunderson
"""

import bz2
from collections import namedtuple
from dataclasses import dataclass
from datetime import datetime
import logging
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, Optional, Union
import zipfile

from fastkml import kml, geometry
from fastkml.styles import Style, LineStyle
from haversine import haversine_vector, inverse_haversine_vector, Unit
from more_itertools import sliced
from natsort import natsorted, ns
import numpy as np
import pandas as pd
import typer
from typing_extensions import Annotated


logger = logging.getLogger(__name__)
LOG_FILE_FORMAT = '%(asctime)s %(message)s (%(levelname)s)'
LOG_STREAM_FORMAT = '%(message)s (%(levelname)s)'

# The following flags really complicate everything with multiple dependencies throughout.
# In general, it's easier to think about what they effect to know how they
# affect everything else.
# 'speed_mph' is needed by INCLUDE_SPEED_MPH and SPLIT_PASSES_BY_DIRECTION.
# EXCLUDE_DATA_AT_LESS_THAN_40MPH obviously needs 'speed_mph'.
# 'tracking' is needed by SPLIT_PASSES_BY_DIRECTION and INCLUDE_LASER_TRACKING.

INCLUDE_AGL_COORDS = False

INCLUDE_ALL_RMLD_DATA = False

INCLUDE_SPEED_MPH = True
EXCLUDE_DATA_AT_LESS_THAN_40MPH = True

SPLIT_PASSES_BY_DIRECTION = False
JOIN_DIRECTIONAL_CHANGES = 1
INCLUDE_TRACKING_DEG_IN_CSV = False

DOWNSAMPLE_TO_1_HZ = False

INCLUDE_LASER_TRACKING = False
LASER_TRACKING_USES_PITCH = True

COMBINE_MULTI_GEOMETRIES = False

DEFAULT_PITCH_DEG = -6.0
GROUND_ALTITUDE = 282.0  # TODO: dynamically find the location's elevation


# Google Earth will only display a line that is at most 32763 coords.
MAX_COORDS_LENGTH = 32763


OffsetSeconds = float
LogOffsetsType = list[tuple[datetime, OffsetSeconds]]

Longitude = float
Latitude = float
Altitude = float

Coordinate3D = namedtuple('Coordinate3D', ('lon', 'lat', 'alt'))
Coordinates = list[Coordinate3D]


@dataclass
class KMLFeature:
    """Coordinates and customization options to place in KML file."""

    coords: Coordinates
    name: str
    style: Optional[Style]
    visible: bool
    altitude_mode: Literal[
        'absolute', 'relativeToGround', 'relativeToSeaFloor', 'clampToGround', 'clampToSeaFloor'
    ]


def main(
    zip_file: Path,
    output_dir: Optional[Path] = None,
    log_path: Optional[Path] = None,
    log_file_level: Annotated[
        Optional[int],
        typer.Option(
            help='Only affects log-file: 10-DEBUG 20-INFO 30-WARNING 40-ERROR 50-CRITICAL'
        ),
    ] = None,
) -> None:
    """Convert Vanguard Pipeline Inc report.zip to corresponding interpolated CSVs."""
    if not (zip_file.exists() and zip_file.is_file()):
        print('Error: zip_file argument not a valid file!')
        return

    if output_dir is None:
        output_dir = zip_file.parent / zip_file.stem

    if not output_dir.exists() or not output_dir.is_dir():
        output_dir.mkdir()

    log_path = set_up_logging(log_path, log_file_level)

    try:
        handle_zip(zip_file, output_dir)
    except ValueError as e:
        logger.error('%s', e)
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.exception('Uncaught exception: %s', e)
    finally:
        print()
        print(f'Log saved at: {log_path.absolute()}')


def set_up_logging(log_path: Optional[Path], log_file_level: Optional[int]) -> Path:
    """Set up logging and printing DEBUG logs to STDOUT and INFO to a file."""
    if log_path is None:
        log_path = Path('logs/zip2csv.log')
    if log_file_level is None:
        log_file_level = logging.INFO

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.DEBUG)
    sh_formatter = logging.Formatter(LOG_STREAM_FORMAT)
    stream_handler.setFormatter(sh_formatter)

    file_handler = logging.FileHandler(log_path, 'w', encoding='utf-8')
    file_handler.setLevel(log_file_level)
    fh_formatter = logging.Formatter(LOG_FILE_FORMAT)
    file_handler.setFormatter(fh_formatter)

    logging.basicConfig(
        format=LOG_FILE_FORMAT,
        level=logging.DEBUG,
        handlers=[stream_handler, file_handler],
    )

    return log_path


def handle_zip(zip_path: Path, output_dir: Path) -> None:
    """Unzip the data and get the reports to output_dir"""
    with TemporaryDirectory() as temp_dir:
        temp_dir = Path(temp_dir)

        with zipfile.ZipFile(zip_path, mode='r') as zip_:
            zip_.extractall(path=temp_dir)

        logs_dir = temp_dir / 'logs'
        if not logs_dir.exists():
            raise ValueError(f'logs directory not present in {zip_path}.')
        log_offsets = parse_logs(logs_dir)
        logger.info('Log offsets found:')
        for log_offset in log_offsets:
            logger.info('- %s', log_offset)

        for report_dir in natsorted(temp_dir.glob('report*'), alg=ns.PATH):
            offset = find_log_offset(report_dir, log_offsets)
            if offset is None:
                logger.info('x %s has no suitable offset. Skipping.', report_dir.name)
                continue
            logger.info('Log offset for %s: %f', report_dir.name, offset)
            try:
                process_report(report_dir, offset, output_dir)
            except ValueError as error:
                logger.exception('x %s failed with error: %r', report_dir.name, error)
            except FileExistsError:
                logger.error('x Error: Output reports already exist! (Delete them to regenerate.)')
                break


def parse_logs(log_dir: Path) -> LogOffsetsType:
    """
    Parse the logs, return a reverse sorted list of tuples containing datetime
    of the log timestamp and the log's offset.
    """
    log_offsets = []
    for file in natsorted(log_dir.glob('log*'), alg=ns.PATH):
        try:
            offset = find_offset(file)
        except ValueError as error:
            logger.info('%s', error)
            continue
        # sample log name: log_79_20230811_103400.txt
        # Strip out everything before the actual timestamp.
        log_name = file.name.split('_', maxsplit=2)[-1]
        timestamp = datetime.strptime(log_name, '%Y%m%d_%H%M%S.txt')
        log_offsets.append((timestamp, offset))
    log_offsets.sort(key=lambda x: x[0], reverse=True)
    return log_offsets


def find_offset(path: Union[str, Path]) -> float:
    """Find the RMLD offset from a log file."""
    path = Path(path)
    offset = None
    with open(path, 'rt', encoding='utf8') as file:
        for line in file:
            if 'RMLD Calculated time-offset:' in line:
                time_str = line.split()[-1]
                offset = float(time_str)
    if offset is None:
        raise ValueError(f'RMLD time offset not found in log file "{path}"')
    return offset


def find_log_offset(report_dir: Path, log_offsets: LogOffsetsType) -> Optional[float]:
    """Choose the correct offset based on the directory timestamp."""
    # find the correct log offset
    timestamp = report_dir.name.split(' ', maxsplit=2)[-1]
    timestamp = datetime.strptime(timestamp, '%Y-%m-%d %H-%M-%S')
    for log_timestamp, offset in log_offsets:
        if log_timestamp <= timestamp:
            break
    else:
        return None
    return offset


def process_report(report_dir: Path, offset: float, output_dir: Path) -> None:
    """Process the report into the output dir."""
    output_report_dir = output_dir / report_dir.name

    rmld_file = report_dir / 'raw_data.txt.bz2'
    if not rmld_file.exists():
        logger.warning('x %s is missing its RMLD file. Skipping.', report_dir.name)
        return
    rmld_df = parse_raw_rmld(rmld_file, offset)

    output_report_dir.mkdir(exist_ok=True)
    rmld_df.to_csv(output_report_dir / 'out_rmld.csv', index=False)

    gps_file = report_dir / 'gps_data.csv.bz2'
    if not gps_file.exists():
        logger.warning('x %s is missing its GPS file. Skipping.', report_dir.name)
        return
    gps_df = parse_gps(gps_file)
    if gps_df.empty:
        logger.warning('x %s did not obtain a GPS fix. Skipping.', report_dir.name)
        return
    # gps_df.to_csv(output_report_dir / 'out_gps.csv', index=False)

    gimbal_file = report_dir / 'gimbal_data.csv.bz2'
    if not gimbal_file.exists():
        logger.warning('x %s is missing its Gimbal file. Skipping.', report_dir.name)
        return
    gimbal_df = parse_gimbal(gimbal_file)
    # gimbal_df.to_csv(output_report_dir / 'out_gimbal.csv', index=False)

    rf_file = report_dir / 'rangefinder_0.csv.bz2'
    rf_df = parse_rangefinder(rf_file)
    # rf_df.to_csv(output_report_dir / 'out_rf.csv', index=False)

    # CSV Specifics

    logger.debug('- merging gimbal data to rmld')
    done = False
    while not done:
        try:
            df = pd.merge_asof(
                rmld_df,
                gimbal_df,
                on='unix_time',
                direction='nearest',
                tolerance=2 / 40.0,  # type: ignore
            )
        except ValueError as error:
            if 'left keys' not in error.args[0]:
                raise
            if not rmld_df['unix_time'].is_monotonic_increasing:
                logger.warning('  Non-monotonically increasing RMLD timestamp values found.')
                # Two possibilities:
                # 1) A rounding error on the ms caused the
                #    950+ ms to round to 000 without changing the seconds. (This
                #    is a special case missed by the is_unique check below.)
                # 2) A power interruption likely happened, causing the offsets
                #    to reset. The log would have multiple offsets, however this
                #    function cannot see them.
                # Apply simple fix for case 1 and if it is still not
                # monotonically increasing, then throw an error for case 2.
                prev_time = rmld_df['unix_time'].shift(1)
                rmld_df.loc[(prev_time - rmld_df['unix_time']).between(0.05, 1), 'unix_time'] += 1.0
                del prev_time
                if not rmld_df['unix_time'].is_monotonic_increasing:
                    raise ValueError(
                        'Offsets were likely reset in RMLD Data. Not handled yet.'
                    ) from error
            if not rmld_df['unix_time'].is_unique:
                logger.warning('  Non-unique RMLD timestamp values found.')
                # The RMLD rounds ms to the nearest 100. This is likely a timing
                # issue that rarely causes duplicate and missed intervals. Since
                # we don't expect more than 2 duplicated values at a time,
                # adding 50 ms to the second value should be sufficient. It
                # should be less than 50 ms off (the second duplicate first
                # rounds down and then gets 50ms added).
                duplicates = rmld_df['unix_time'].duplicated(keep='first')
                rmld_df.loc[duplicates, 'unix_time'] += 0.050
            else:
                raise
        else:
            done = True
    del done
    # Depending on the timestamp differences between the RMLD and Gimbal, there
    # may be unusable rows.
    df = df.dropna(subset=['airplane_roll'])  # type: ignore

    logger.debug('- merging gps data in')
    # pd.merge_ordered is not used because it can't add an indicator. The
    # indicator is used later to add the gps timestamps to the nearest reading.
    df = pd.merge(gps_df, df, how='outer', on='unix_time', indicator='_gps_merge')
    logger.debug('- merging rf data in')
    # NOTE: because the rangefinder doesn't give readings at less than 10m, this
    # will extend the first reading it gets all the way back and the last
    # reading all the way forward.
    df = pd.merge_asof(df, rf_df, on='unix_time', direction='nearest')
    df = df.sort_values('unix_time')

    if EXCLUDE_DATA_AT_LESS_THAN_40MPH and (INCLUDE_SPEED_MPH or SPLIT_PASSES_BY_DIRECTION):
        df = df.loc[df['speed_mph'].first_valid_index() : df['speed_mph'].last_valid_index()]

    logger.debug('- building time index')
    df['datetime'] = pd.to_datetime(df['unix_time'], errors='raise', unit='s')
    df = df.set_index('datetime')
    df = df.infer_objects(copy=False)  # type: ignore

    logger.debug('- interpolating coords based on time')
    df[['lat', 'lon', 'alt']] = df[['lat', 'lon', 'alt']].interpolate('time')

    ffill_columns = ['mode']
    if INCLUDE_SPEED_MPH or SPLIT_PASSES_BY_DIRECTION:
        ffill_columns.append('speed_mph')
    if INCLUDE_LASER_TRACKING or SPLIT_PASSES_BY_DIRECTION:
        ffill_columns.append('tracking')
        if INCLUDE_TRACKING_DEG_IN_CSV:
            ffill_columns.append('tracking_deg')
    if SPLIT_PASSES_BY_DIRECTION:
        ffill_columns.append('dir_change')
        ffill_columns.append('groups')
    df[ffill_columns] = df[ffill_columns].ffill()
    # There may still be rows at the beginning that aren't completely filled. Remove them.
    df = df.dropna(subset=['mode'])

    if rf_df.empty:
        df = calculate_altitude_and_rangefinder(df)
    else:
        df = calculate_altitude(df)

    # df.to_csv(output_dir / (report_dir.name + '.after_interpolate.csv'), index=False)

    df = df.query('_gps_merge != "left_only"')
    df = df.drop(columns=['_gps_merge', 'gps_time'])
    # df = df.dropna()
    df['mode'] = df['mode'].astype(int)

    if INCLUDE_LASER_TRACKING:
        logger.debug('- calculating laser coords')
        df = calculate_laser_coords(df)

    if DOWNSAMPLE_TO_1_HZ:
        # Downsampling before adding the gps timestamps because pd.merge_asof
        # changes the index type.
        # df = df.resample('1s').apply(lambda x: x.loc[x['PPM-M'].idxmax()])
        df['datetime'] = pd.to_datetime(df['unix_time'], errors='raise', unit='s')
        df['rounded_second'] = df['datetime'].dt.floor('s')
        df = df.loc[df.groupby('rounded_second')['PPM-M'].idxmax()]
        df = df.drop(columns=['datetime', 'rounded_second'])

    logger.debug('- adding gps timestamps back in')
    # Tolerance of 1/2 * 1/(10 Hz) chosen. Since RMLD data is 10 Hz. This should
    # point to one obvious closest row.
    df = pd.merge_asof(
        df,
        gps_df[['unix_time', 'gps_time']],
        on='unix_time',
        direction='nearest',
        tolerance=1 / 20,  # type: ignore
    )
    df = df.fillna('N/A')
    if df.empty:
        raise ValueError('Final df empty. Check RMLD offset and laser angle data.')

    df = df.drop(columns=['rf_dist_m_at_0_roll'])

    logger.debug('> outputting df to csv')
    df.to_csv(
        output_dir / (report_dir.name + (' ' if ' ' in report_dir.name else '_') + 'full.csv'),
        index=False,
    )

    # KML specifics

    kml_path = output_dir / (report_dir.name + '.kml')
    features: list[KMLFeature] = []
    features.append(build_gps_coords(df))
    if INCLUDE_AGL_COORDS:
        features.append(build_agl_coords(df))
    if INCLUDE_LASER_TRACKING:
        features.append(build_laser_coords(df))
    else:
        features.append(build_gas_coords(df))
    if INCLUDE_ALL_RMLD_DATA:
        features.append(build_f1_coords(df))
    if SPLIT_PASSES_BY_DIRECTION and df['groups'].max() > 0:
        logger.debug('> building KML features by group')
        for index, (_i, group) in enumerate(df.groupby(by='groups')):
            features.append(build_gps_coords(group, index))
            if INCLUDE_AGL_COORDS:
                features.append(build_agl_coords(group, index))
            if INCLUDE_LASER_TRACKING:
                features.append(build_laser_coords(group, index))
            else:
                features.append(build_gas_coords(group, index))
            if INCLUDE_ALL_RMLD_DATA:
                features.append(build_f1_coords(group, index))

    generate_kml(kml_path, features)
    logger.debug('> compressing KML into a KMZ')
    with zipfile.ZipFile(
        kml_path.with_suffix('.kmz'), 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5
    ) as zip_:
        zip_.write(kml_path, 'doc.kml')
    kml_path.unlink()


def parse_raw_rmld(rmld_path: Path, offset: float) -> pd.DataFrame:
    """Parse raw RMLD data into timestamped gas measurements."""
    logger.debug('- parsing raw rmld file')
    with bz2.open(rmld_path, 'rt', compresslevel=5) as file:
        try:
            if INCLUDE_ALL_RMLD_DATA:
                df = pd.read_csv(
                    file,
                    sep=r'\s+',
                    usecols=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 22, 23],
                    names=[
                        'rowtype',
                        'PPM-M',
                        'F1',
                        'F2',
                        'F2_I',
                        'F2_Q',
                        'SysFaultFlags',
                        'SysRegFlags',
                        'InstStFlags',
                        'SelfTestFlags',
                        'LaserDCCurr',
                        'LaserModCurr',
                        'LaserTemp',
                        'PreampDCV',
                        's',
                        'ms',
                    ],
                )
            else:
                df = pd.read_csv(
                    file, sep=r'\s+', usecols=[0, 1, 22, 23], names=['rowtype', 'PPM-M', 's', 'ms']
                )
        except pd.errors.ParserError:
            logger.warning('RMLD Parser error. Trying old format.')
            try:
                if INCLUDE_ALL_RMLD_DATA:
                    df = pd.read_csv(
                        file,
                        sep=r'\s+',
                        usecols=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 21, 22],
                        names=[
                            'rowtype',
                            'PPM-M',
                            'F1',
                            'F2',
                            'F2_I',
                            'F2_Q',
                            'SysFaultFlags',
                            'SysRegFlags',
                            'InstStFlags',
                            'LaserDCCurr',
                            'LaserModCurr',
                            'LaserTemp',
                            'PreampDCV',
                            's',
                            'ms',
                        ],
                    )
                else:
                    df = pd.read_csv(
                        file,
                        sep=r'\s+',
                        usecols=[0, 1, 21, 22],
                        names=['rowtype', 'PPM-M', 's', 'ms'],
                    )
            except EOFError as e:
                raise ValueError('Corrupted bz2 archive. May be fixable.') from e
        except EOFError as e:
            raise ValueError('Corrupted bz2 archive. May be fixable.') from e
    df['unix_time'] = df['s'] + df['ms'] / 1000 + offset
    df = df.query('rowtype == "!DAT"').drop(columns=['rowtype', 's', 'ms'])
    return df


def parse_gps(gps_path: Path) -> pd.DataFrame:
    """Parse GPS data."""
    logger.debug('- parsing gps file')
    with bz2.open(gps_path, 'rt', compresslevel=5) as file:
        df = pd.read_csv(file)
    df = df.query('mode > 1').rename(columns={'time': 'unix_time'})
    try:
        # These columns were added in 1.4.0 but aren't used for this analysis.
        df = df.drop(columns=['altHAE', 'geoidSep'])
    except KeyError:
        pass
    if df.empty:
        return df
    df['time_ms'] = df['unix_time'] * 1000
    if INCLUDE_SPEED_MPH or SPLIT_PASSES_BY_DIRECTION or INCLUDE_LASER_TRACKING:
        df[['prev_lon', 'prev_lat', 'prev_time_ms']] = df[['lon', 'lat', 'time_ms']].shift(1)
        df = df.dropna()
        if INCLUDE_SPEED_MPH or SPLIT_PASSES_BY_DIRECTION:
            df['distance_mi'] = haversine_vector(
                df[['prev_lat', 'prev_lon']], df[['lat', 'lon']], Unit.MILES
            )
            df['time_delta_ms'] = df['time_ms'] - df['prev_time_ms']
            # 3_600_000 ms per hour
            df['speed_mph'] = df['distance_mi'] / (df['time_delta_ms'] / 3_600_000)
            if EXCLUDE_DATA_AT_LESS_THAN_40MPH:
                df = df.query('speed_mph >= 40')
                if df.empty:
                    return df
            df = df.drop(columns=['distance_mi', 'time_delta_ms'])
        if SPLIT_PASSES_BY_DIRECTION or INCLUDE_LASER_TRACKING:
            df = calculate_tracking(df)
            if INCLUDE_TRACKING_DEG_IN_CSV:
                df['tracking_deg'] = np.rad2deg(df['tracking']) % 360.0
            if SPLIT_PASSES_BY_DIRECTION:
                df['tracking_delta'] = (df['tracking'] - df['tracking'].shift(1) + np.pi) % (
                    2 * np.pi
                ) - np.pi
                df = df.fillna(0)
                add_split_by_tracking_data(df)
                df = df.drop(columns=['tracking_delta'])
        df = df.drop(columns=['prev_lon', 'prev_lat', 'prev_time_ms'])
    df = df.drop(columns=['time_ms'])
    return df


def calculate_tracking(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate tracking based on current and previous lat/lons."""
    # Formulas obtained from:
    # https://www.igismap.com/formula-to-find-bearing-or-heading-angle-between-two-points-latitude-longitude/
    delta_lon = np.deg2rad(df['lon'] - df['prev_lon'])
    prev_lat = np.deg2rad(df['prev_lat'])
    lat = np.deg2rad(df['lat'])
    x = np.cos(lat) * np.sin(delta_lon)
    y = np.cos(prev_lat) * np.sin(lat) - np.sin(prev_lat) * np.cos(lat) * np.cos(delta_lon)
    df['tracking'] = np.arctan2(x, y)
    return df


def add_split_by_tracking_data(df: pd.DataFrame) -> None:
    """Use the tracking directional information to group the data."""
    # TODO: Much of this could probably be done with vector ops, rolling windows, etc.
    cumu_tracking = 0
    passes = 0
    dataset = 0

    def inner(row: dict) -> list[int]:
        nonlocal cumu_tracking
        nonlocal passes
        nonlocal dataset
        if row['speed_mph'] < 40:
            return [passes, dataset]
        cumu_tracking += row['tracking_delta']
        if -math.pi < cumu_tracking < math.pi:
            return [passes, dataset]
        cumu_tracking = 0
        passes += 1
        if passes % JOIN_DIRECTIONAL_CHANGES:
            return [passes, dataset]
        dataset += 1
        return [passes, dataset]

    # TODO: Using apply is slow..... https://stackoverflow.com/a/73643899/19123103
    df[['dir_change', 'groups']] = df.apply(inner, axis=1, result_type='expand')


def parse_gimbal(gimbal_path: Path) -> pd.DataFrame:
    """Parse gimbal data and provide a clear laser angle."""
    logger.debug('- parsing gimbal file')
    with bz2.open(gimbal_path, 'rt', compresslevel=5) as file:
        df = pd.read_csv(file)
    df = df.rename(columns={'time': 'unix_time', 'imu_deg': 'imu_roll_deg'})
    df['airplane_roll'] = df['imu_roll_deg'] - df['frame_deg']
    if 'imu_pitch_deg' not in df.columns:
        df['imu_pitch_deg'] = DEFAULT_PITCH_DEG
    if 'imu_yaw_deg' in df.columns:
        df = df.drop(columns=['imu_yaw_deg'])
    df = df.drop(columns=['frame_deg'])
    return df


def parse_rangefinder(rf_path: Path) -> pd.DataFrame:
    """Parse the rangefinder file if available."""
    logger.debug('- parsing rangefinder file')
    try:
        with bz2.open(rf_path, 'rt', compresslevel=5) as file:
            df = pd.read_csv(file)
        df = df.rename(columns={'timestamp': 'unix_time', 'distance_m': 'rf_dist_m'})
    except FileNotFoundError:
        df = pd.DataFrame(columns=['unix_time', 'rf_dist_m'], dtype='float64')
    return df


def calculate_altitude(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate 'alt_agl_m' for df using the rangefinder and gimble info."""
    df['rf_dist_m_at_0_roll'] = df['rf_dist_m'] * np.cos(np.deg2rad(df['airplane_roll']))
    df['alt_agl_m'] = df['rf_dist_m_at_0_roll'] * np.cos(np.deg2rad(df['imu_pitch_deg']))
    return df


def calculate_altitude_and_rangefinder(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate 'alt_agl_m' and rangefinder based on hardcoded altitude."""
    df['alt_agl_m'] = df['alt'] - GROUND_ALTITUDE
    df['rf_dist_m_at_0_roll'] = df['alt_agl_m'] / np.cos(np.deg2rad(df['imu_pitch_deg']))
    # Leaving this uncommented because it's calculated, not obtained, and
    # nothing downstream currently uses it.
    # df['rf_dist_m'] = df['rf_dist_m_at_0_roll'] / np.cos(np.deg2rad(df['airplane_roll']))
    return df


def calculate_laser_coords(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate the coordinates where the laser is pointing."""
    # Positive laser is to the left of the plane.
    # inverse_haversine_vector needs heading in radians (i.e.: North == 0, SE == 3/4*pi, etc.)
    direction_left = df['tracking'] - np.pi / 2
    if LASER_TRACKING_USES_PITCH:
        dist_forward_m = df['rf_dist_m_at_0_roll'] * np.sin(np.deg2rad(-df['imu_pitch_deg']))
        dist_left_m = df['rf_dist_m_at_0_roll'] * np.tan(np.deg2rad(df['imu_roll_deg']))
        direction_forward = df['tracking']
        laser_coords = inverse_haversine_vector(
            df[['lat', 'lon']], dist_forward_m, direction_forward, Unit.METERS
        )
        forward_df = pd.DataFrame(zip(*laser_coords), columns=['lat', 'lon'], index=df.index)
        laser_coords = inverse_haversine_vector(
            forward_df[['lat', 'lon']], dist_left_m, direction_left, Unit.METERS
        )
    else:
        distance_m = df['alt_agl_m'] * np.tan(np.deg2rad(df['imu_roll_deg']))
        laser_coords = inverse_haversine_vector(
            df[['lat', 'lon']], distance_m, direction_left, Unit.METERS
        )
    df[['llat', 'llon']] = pd.DataFrame(zip(*laser_coords), columns=['lat', 'lon'], index=df.index)
    return df


def build_gps_coords(df: pd.DataFrame, index: Optional[int] = None) -> KMLFeature:
    """Build up the GPS information to be used in the KML"""
    logger.debug('- building gps coords for kml')
    if DOWNSAMPLE_TO_1_HZ:
        # Records already downsampled; use all of them
        rec_array = df[['lon', 'lat', 'alt']].to_records(index=False)
    else:
        rec_array = df.query('gps_time != "N/A"')[['lon', 'lat', 'alt']].to_records(index=False)
    coords = rec_array.tolist()
    name = 'Airplane Tracker'
    if index is not None:
        name += f' - {index}'
    if INCLUDE_LASER_TRACKING:
        white_line = Style(styles=[LineStyle(color='FFFFFFFF', width=2)])
        alt_mode = 'clampToGround'
    else:
        white_line = Style(styles=[LineStyle(color='FFFFFFFF')])
        alt_mode = 'absolute'
    visible = INCLUDE_LASER_TRACKING and index is None
    return KMLFeature(coords, name, style=white_line, visible=visible, altitude_mode=alt_mode)


def build_agl_coords(df: pd.DataFrame, index: Optional[int] = None) -> KMLFeature:
    """Build up the AGL information to be used in the KML"""
    logger.debug('- building AGL coords for kml')
    coords = df[['lon', 'lat', 'alt_agl_m']].to_records(index=False).tolist()
    name = 'AGL Tracker'
    if index is not None:
        name += f' - {index}'
    white_line = Style(styles=[LineStyle(color='FFFFFFFF')])
    return KMLFeature(
        coords, name, style=white_line, visible=False, altitude_mode='relativeToGround'
    )


def build_gas_coords(df: pd.DataFrame, index: Optional[int] = None) -> KMLFeature:
    """Build up the gas measurements information to be used in the KML"""
    logger.debug('- building gas coords for kml')
    coords = df[['lon', 'lat', 'PPM-M']].to_records(index=False).tolist()
    name = 'Gas Measurement Tracker'
    if index is not None:
        name += f' - {index}'
    yellow_line = Style(styles=[LineStyle(color='FF00FFFF')])
    return KMLFeature(
        coords, name, style=yellow_line, visible=index is None, altitude_mode='absolute'
    )


def build_f1_coords(df: pd.DataFrame, index: Optional[int] = None) -> KMLFeature:
    """Build up the F1 measurements information to be used in the KML"""
    logger.debug('- building F1 coords for kml')
    if INCLUDE_LASER_TRACKING:
        coords = df[['llon', 'llat', 'F1']].to_records(index=False).tolist()
    else:
        coords = df[['lon', 'lat', 'F1']].to_records(index=False).tolist()
    name = 'Raw F1 Tracker'
    if index is not None:
        name += f' - {index}'
    green_line = Style(styles=[LineStyle(color='FF00FF00')])
    return KMLFeature(coords, name, style=green_line, visible=False, altitude_mode='absolute')


def build_laser_coords(df: pd.DataFrame, index: Optional[int] = None) -> KMLFeature:
    """Build up the laser angle information to be used in the KML"""
    logger.debug('- building laser coords for kml')
    coords = df[['llon', 'llat', 'PPM-M']].to_records(index=False).tolist()
    name = 'Approx Laser Tracker'
    if index is not None:
        name += f' - {index}'
    red_line = Style(styles=[LineStyle(color='FF0000FF')])
    visible = index is None
    return KMLFeature(coords, name, style=red_line, visible=visible, altitude_mode='absolute')


def generate_kml(kml_path: Path, features: list[KMLFeature]) -> None:
    """Generate a KML file from the combined CSV information found compiled in df."""
    logger.debug('- generating KML from built features')
    kml_ = kml.KML()
    doc = kml.Document(name='Device Report')
    doc.isopen = 1
    kml_.append(doc)

    # KML colors: <color>AABBGGRR</color>
    # yellow_line_style = Style(styles=[LineStyle(color='FF00FFFF')])
    # aqua_line_style = Style(styles=[LineStyle(color='FFFFFF00')])
    # red_line_style = Style(styles=[LineStyle(color='FF0000FF')])

    for feature in features:
        if len(feature.coords) < 2:
            logger.warning('Skipping KML feature %s due to lack of coords', feature.name)
            continue
        for geometry_, new_name in create_geometries(feature):
            placemark = kml.Placemark(name=new_name)
            placemark.geometry = geometry_

            placemark.visibility = 1 if feature.visible else 0
            if feature.style is not None:
                placemark.append_style(feature.style)
            doc.append(placemark)

    # poi_folder = kml.Folder(name='Points of Interest')
    # _generate_poi_geometries(poi_folder)
    # doc.append(poi_folder)

    data = kml_.to_string()
    with open(kml_path, 'wt', encoding='utf-8') as file:
        file.write(data)


def create_geometries(
    feature: KMLFeature,
) -> list[tuple[geometry.Geometry, str]]:
    """Create named geometries from coordinates, splitting them as necessary."""
    named_geometries: list[tuple[geometry.Geometry, str]] = []
    if len(feature.coords) <= MAX_COORDS_LENGTH:
        geometry_ = build_geometry(feature.coords, feature.altitude_mode)
        named_geometries.append((geometry_, feature.name))
    elif COMBINE_MULTI_GEOMETRIES:
        geometry_ = build_multi_geometry(feature.coords, feature.altitude_mode)
        named_geometries.append((geometry_, feature.name))
    else:
        coord_groups = list(sliced(feature.coords, MAX_COORDS_LENGTH))
        for index, coord_group in enumerate(coord_groups):
            geometry_ = build_geometry(coord_group, feature.altitude_mode)
            new_name = feature.name + f' ({index+1} of {len(coord_groups)})'
            named_geometries.append((geometry_, new_name))
    return named_geometries


def build_geometry(coords: list[Coordinate3D], altitude_mode: str) -> geometry.Geometry:
    """Build a KML Geometry from coords."""
    line_string = geometry.LineString(coords)
    geometry_ = geometry.Geometry(geometry=line_string, extrude=True, altitude_mode=altitude_mode)
    return geometry_


def build_multi_geometry(
    coords: list[Coordinate3D], altitude_mode: str
) -> geometry.Geometry:
    """Build a multi-geometry for large coord-sets."""
    coord_groups = list(sliced(coords, MAX_COORDS_LENGTH))
    geometries = []
    for coord_group in coord_groups:
        line_string = geometry.LineString(coord_group)
        geometries.append(line_string)
    multi_line_string = geometry.MultiLineString(geometries)
    return geometry.Geometry(geometry=multi_line_string, extrude=True, altitude_mode=altitude_mode)


if __name__ == '__main__':
    typer.run(main)
