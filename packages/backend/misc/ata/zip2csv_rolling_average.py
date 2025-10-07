"""Convert zip file reports to an interpolated CSV file.

Author: Nick Gunderson
"""
import bz2
from collections import namedtuple
from datetime import datetime
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Optional
import zipfile

from fastkml import kml, geometry
from fastkml.styles import Style, LineStyle
from haversine import inverse_haversine_vector, Unit
from more_itertools import sliced
from natsort import natsorted, ns
import numpy as np
import pandas as pd
import typer


logger = logging.getLogger(__name__)
LOG_FILE_FORMAT = '%(asctime)s %(message)s (%(levelname)s)'
LOG_STREAM_FORMAT = '%(message)s (%(levelname)s)'


# Google Earth will only display a line that is at most 32763 coords.
MAX_COORDS_LENGTH = 32763


OffsetSeconds = float
LogOffsetsType = list[tuple[datetime, OffsetSeconds]]

Longitude = float
Latitude = float
Altitude = float

Coordinate3D = namedtuple('Coordinate3D', ('lon', 'lat', 'alt'))
Coordinates = list[Coordinate3D]

KMLFeature = tuple[Coordinates, str, Style, bool]


def main(
        zip_file: Path,
        output_dir: Optional[Path] = None,
        log_path: Optional[Path] = None,
        log_file_level: Optional[int] = None,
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


def handle_zip(zip_path:Path, output_dir:Path):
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


def parse_logs(log_dir:Path) -> LogOffsetsType:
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


def find_offset(path: str) -> float:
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


def find_log_offset(report_dir:Path, log_offsets:LogOffsetsType) -> Optional[float]:
    """Choose the correct offset based on the directory timestamp."""
    # find the correct log offset
    timestamp = report_dir.name.split(' ', maxsplit=2)[-1]
    timestamp = datetime.strptime(timestamp, '%Y-%m-%d %H-%M-%S')
    for (log_timestamp, offset) in log_offsets:
        if log_timestamp <= timestamp:
            break
    else:
        return None
    return offset


def process_report(report_dir:Path, offset:float, output_dir:Path) -> None:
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
    if gps_df.query('mode >= 2').empty:
        logger.warning('x %s did not obtain a GPS fix. Skipping.', report_dir.name)
        return
    #gps_df.to_csv(output_report_dir / 'out_gps.csv', index=False)

    gimbal_file = report_dir / 'gimbal_data.csv.bz2'
    if not gimbal_file.exists():
        # TODO: Process if this file is not available?
        logger.warning('x %s is missing its Gimbal file. Skipping.', report_dir.name)
        return
    gimbal_df = parse_gimbal(gimbal_file)
    #gimbal_df.to_csv(output_report_dir / 'out_gimbal.csv', index=False)

    # CSV Specifics

    logger.debug('- merging gimbal data to rmld')
    df = pd.merge_asof(rmld_df, gimbal_df, on='unix_time', direction='nearest', tolerance=2/40.0)
    # pd.merge_ordered is not used because it can't add an indicator:
    logger.debug('- merging gps data in')
    df = pd.merge(gps_df, df, how='outer', on='unix_time', indicator=True)
    #df = pd.merge(gps_df, rmld_df, how='outer', on='unix_time', indicator=True)
    df = df.sort_values('unix_time')

    logger.debug('- building time index')
    df['datetime'] = pd.to_datetime(df['unix_time'], errors='raise', unit='s')
    df = df.set_index('datetime')
    df['mode'] = df['mode'].ffill()

    df = df.infer_objects(copy=False)
    logger.debug('- interpolating coords based on time')
    df[['lat', 'lon', 'alt']] = df[['lat', 'lon', 'alt']].interpolate('time')
    #df.to_csv(output_dir / (report_dir.name + '.after_interpolate.csv'), index=False)
    df = df.query('_merge != "left_only"')
    df = df.drop(columns=['_merge', 'gps_time'])
    df = df.dropna()
    df['mode'] = df['mode'].astype(int)
    # Tolerance of 1/2 * 1/(10 Hz) chosen. Since RMLD data is 10 Hz. This should
    # point to one obvious closest row.
    logger.debug('- adding gps timestamps back in')
    df = pd.merge_asof(df, gps_df[['unix_time', 'gps_time']],
                       on='unix_time', direction='nearest', tolerance=1/20)
    df = df.fillna('N/A')
    if df.empty:
        raise ValueError('Final df empty. Check RMLD offset laser angle data.')

    logger.debug('> outputting df to csv')
    df.to_csv(output_dir / (
        report_dir.name
        + (' ' if ' ' in report_dir.name else '_')
        + 'full.csv'), index=False)

    # KML specifics

    # To accurately get the laser angle, the ground elevation needs to be either
    # 1) offset here, or 2) hardcoded below.
    #FIXED_ALTITUDE = 793
    #gps_df['alt'] = gps_df['alt'] - FIXED_ALTITUDE
    #df['alt'] = df['alt'] - FIXED_ALTITUDE
    kml_path = output_dir / (report_dir.name + '.kml')
    features: list[KMLFeature] = []
    features.append(build_gps_coords(gps_df))
    features.append(build_gas_coords(df))
    features.extend(build_rolling_average(df))
    #features.append(build_laser_coords(df))
    generate_kml(kml_path, features)
    logger.debug('> compressing KML into a KMZ')
    with zipfile.ZipFile(kml_path.with_suffix('.kmz'),
                         'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zip_:
        zip_.write(kml_path, 'doc.kml')
    kml_path.unlink()


def parse_raw_rmld(rmld_path: Path, offset: float) -> pd.DataFrame:
    """Parse raw RMLD data into timestamped gas measurements."""
    logger.debug('- parsing raw rmld file')
    with bz2.open(rmld_path, 'rt', compresslevel=5) as file:
        try:
            df = pd.read_csv(
                file,
                sep=r'\s+',
                usecols=[0, 1, 22, 23],
                names=['rowtype', 'PPM-M', 's', 'ms'])
        except pd.errors.ParserError:
            try:
                df = pd.read_csv(
                    file,
                    sep=r'\s+',
                    usecols=[0, 1, 21, 22],
                    names=['rowtype', 'PPM-M', 's', 'ms'])
            except EOFError as e:
                raise ValueError('Corrupted bz2 archive. May be fixable.') from e
        except EOFError as e:
            raise ValueError('Corrupted bz2 archive. May be fixable.') from e
    df['unix_time'] = df['s'] + df['ms']/1000 + offset
    df = (df.query('rowtype == "!DAT"')
            .drop(columns=['rowtype', 's', 'ms'])
         )
    df = df[['unix_time', 'PPM-M']]
    return df


def parse_gps(gps_path: Path) -> pd.DataFrame:
    """Parse GPS data."""
    logger.debug('- parsing gps file')
    with bz2.open(gps_path, 'rt', compresslevel=5) as file:
        df = pd.read_csv(file)
    df = (df.query('mode >= 1')
            .rename(columns={'time': 'unix_time'})
            #.drop(columns=['gps_time'])
         )
    return df


def parse_gimbal(gimbal_path: Path) -> pd.DataFrame:
    """Parse gimbal data and provide a clear laser angle."""
    logger.debug('- parsing gimbal file')
    with bz2.open(gimbal_path, 'rt', compresslevel=5) as file:
        df = pd.read_csv(file)
    df = (df.rename(columns={
                'time': 'unix_time',
                'imu_deg': 'laser_deg'})
            .drop(columns=['frame_deg'])
         )
    return df


def build_gps_coords(df: pd.DataFrame) -> KMLFeature:
    """Build up the GPS information to be used in the KML"""
    logger.debug('- building gps coords for kml')
    rec_array = df.query('mode >= 2')[['lon', 'lat', 'alt']].to_records(index=False)
    coords = rec_array.tolist()
    white_style = Style(styles=[LineStyle(color='FFFFFFFF')])
    return (coords, 'Airplane Tracker', white_style, False)


def build_gas_coords(df: pd.DataFrame) -> KMLFeature:
    """Build up the gas measurements information to be used in the KML"""
    logger.debug('- building gas coords for kml')
    coords = df[['lon', 'lat', 'PPM-M']].to_records(index=False).tolist()
    yellow_line_style = Style(styles=[LineStyle(color='FF00FFFF')])
    return (coords, 'Gas Measurement Tracker', yellow_line_style, True)


def build_rolling_average(df: pd.DataFrame) -> list[KMLFeature]:
    """Add a filtered rolling average to the dataframe."""
    out = []
    for minutes in (0.25, 0.5, 1, 2, 4, 5):
        FREQ_HZ = 10  # pylint: disable=invalid-name
        SECONDS_PER_MINUTE = 60  # pylint: disable=invalid-name
        size = int(FREQ_HZ * minutes * SECONDS_PER_MINUTE)
        #simple_moving_average = maverage.Simple(size)
        #def apply_sma(row):
        #    simple_moving_average.input(row['PPM-M'])
        #    #print(f'{simple_moving_average.average=}')
        #    return simple_moving_average.average
        #df['PPM-M-moving-average'] = df.apply(apply_sma, axis=1)
        df['PPM-M-moving-average'] = df['PPM-M'].rolling(size, min_periods=1).mean()
        df['PPM-M-moving-std'] = df['PPM-M'].rolling(size, min_periods=1).std(ddof=0)

        coords = df[['lon', 'lat', 'PPM-M-moving-average']].to_records(index=False).tolist()
        blue_line_style = Style(styles=[LineStyle(color='FFFF0000')])
        out.append((coords, f'PPM-M Moving Average ({minutes}min)', blue_line_style, False))

        for std_dev_coeff in (1, 1.25, 1.5, 2):
            df['threshold'] = df['PPM-M-moving-average'] + df['PPM-M-moving-std'] * std_dev_coeff
            coords = df[['lon', 'lat', 'threshold']].to_records(index=False).tolist()
            blue_line_style = Style(styles=[LineStyle(color='FFFF0000')])
            out.append((coords, f'PPM-M Threshold ({minutes}min, {std_dev_coeff} std)', blue_line_style, False))

            df['filtered'] = df['PPM-M']
            df.loc[df['PPM-M'] < df['threshold'], 'filtered'] = 0.0
            coords = df[['lon', 'lat', 'filtered']].to_records(index=False).tolist()
            green_line_style = Style(styles=[LineStyle(color='FF00FF00')])
            # ATA: Automatic Threshold Alarm
            out.append((coords, f'ATA ({minutes}min, {std_dev_coeff} std)', green_line_style, False))

        for mean_coeff in (1.25, 1.5, 1.75, 2):
            df['filtered'] = df['PPM-M']
            df.loc[df['PPM-M'] < mean_coeff * df['PPM-M-moving-average'], 'filtered'] = 0.0
            coords = df[['lon', 'lat', 'filtered']].to_records(index=False).tolist()
            orange_line_style = Style(styles=[LineStyle(color='FF00A5FF')])
            # ATA: Automatic Threshold Alarm
            out.append((coords, f'ATA ({minutes}min, {mean_coeff}*avg)', orange_line_style, False))

    return out


def build_laser_coords(df: pd.DataFrame) -> KMLFeature:
    """Build up the laser angle information to be used in the KML"""
    logger.debug('- building laser coords for kml')
    #original_df = df
    shifted_coords = df[['lat', 'lon', 'alt']].shift(-1)
    shifted_coords = shifted_coords.rename(
        columns={'lat': 'slat', 'lon': 'slon', 'alt': 'salt'})
    df = pd.concat([df, shifted_coords], axis=1)
    # TODO: Using apply is slow..... https://stackoverflow.com/a/73643899/19123103
    df[['llat', 'llon']] = get_laser_coords(df)
    # TODO: dynamically find the locations elevation
    df['lalt'] = 292.0
    df = df.dropna()
    coords = df[['llon', 'llat', 'lalt']].to_records(index=False).tolist()
    red_line_style = Style(styles=[LineStyle(color='FF0000FF')])
    return (coords, 'Approx Laser Tracker', red_line_style, True)


def get_laser_coords(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate the coordinates where the laser is pointing."""
    # bearing calc adapted from SO: https://stackoverflow.com/a/5060108/2884107

    # Positive laser is to the left of the plane. This takes into account the
    # bearing shift and point to the left.
    laser_dir_rad = -np.arctan2(df['slat'] - df['lat'], df['slon'] - df['lon'])

    distance_m = (df['alt'] - 292.0) * np.tan(np.deg2rad(df['laser_deg']))
    #distance_m = df['alt'] * np.tan(np.deg2rad(laser_dir))

    laser_coords = inverse_haversine_vector(
        df[['lat', 'lon']], distance_m, laser_dir_rad, Unit.METERS)
    return pd.DataFrame(zip(*laser_coords), columns=['lat', 'lon'])


def generate_kml(kml_path: Path, features: KMLFeature) -> None:
    """Generate a KML file from the combined CSV information found compiled in df."""
    logger.debug('- generating KML from built features')
    kml_ = kml.KML()
    doc = kml.Document(name='Device Report')
    doc.isopen = 1
    kml_.append(doc)

    # KML colors: <color>AABBGGRR</color>
    #yellow_line_style = Style(styles=[LineStyle(color='FF00FFFF')])
    #aqua_line_style = Style(styles=[LineStyle(color='FFFFFF00')])
    #red_line_style = Style(styles=[LineStyle(color='FF0000FF')])

    for (coords, name, style, visible) in features:
        for (geometry_, new_name) in create_geometries(coords, name):
            placemark = kml.Placemark(name=new_name)
            placemark.geometry = geometry_

            placemark.visibility = 1 if visible else 0
            if style is not None:
                placemark.append_style(style)
            doc.append(placemark)

    #poi_folder = kml.Folder(name='Points of Interest')
    #_generate_poi_geometries(poi_folder)
    #doc.append(poi_folder)

    data = kml_.to_string()
    with open(kml_path, 'wt', encoding='utf-8') as file:
        file.write(data)


def create_geometries(
        coords: Coordinates,
        name: str,
        ) -> list[tuple[geometry.Geometry,str]]:
    """Create named geometries from coordinates, splitting them as necessary."""
    named_geometries: list[tuple[geometry.Geometry, str]] = []
    if len(coords) <= MAX_COORDS_LENGTH:
        geometry_ = build_geometry(coords, name)
        named_geometries.append((geometry_, name))
    else:
        coord_groups = list(sliced(coords, MAX_COORDS_LENGTH))
        for index,coord_group in enumerate(coord_groups):
            geometry_ = build_geometry(coord_group, name)
            new_name = name + f' ({index+1} of {len(coord_groups)})'
            named_geometries.append((geometry_, new_name))
    return named_geometries


def build_geometry(
        coords: list[Coordinate3D], name: str) -> geometry.Geometry:
    """Build a KML Geometry from coords."""
    line_string = geometry.LineString(coords)
    geometry_ = geometry.Geometry(
        geometry=line_string, extrude='ATA' in name or 'PPM' in name, altitude_mode='absolute')
    return geometry_


if __name__ == '__main__':
    typer.run(main)
