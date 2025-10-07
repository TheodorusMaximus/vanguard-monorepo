"""Convert zip file reports to an interpolated CSV file.

Author: Nick Gunderson
"""
from collections import namedtuple
from datetime import datetime
import logging
import math
from pathlib import Path
from typing import Optional
import zipfile

from fastkml import kml, geometry
from fastkml.styles import Style, LineStyle
from haversine import haversine_vector, Unit
from more_itertools import sliced
import numpy as np
import pandas as pd
import typer


logger = logging.getLogger(__name__)
LOG_FILE_FORMAT = '%(asctime)s %(message)s (%(levelname)s)'
LOG_STREAM_FORMAT = '%(message)s (%(levelname)s)'

SPLIT_PASSES_BY_DIRECTION = True
JOIN_DIRECTIONAL_CHANGES = 1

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
        csv_file: Path,
        log_path: Optional[Path] = None,
        log_file_level: Optional[int] = None,
        ) -> None:
    """Do stuff with the app's CSV file."""
    if not (csv_file.exists() and csv_file.is_file()):
        print('Error: kml_file argument not a valid file!')
        return

    log_path = set_up_logging(log_path, log_file_level)

    try:
        handle_csv(csv_file)
    except ValueError as e:
        logger.error('%s', e)
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.exception('Uncaught exception: %s', e)
    finally:
        print()
        print(f'Log saved at: {log_path.absolute()}')


def set_up_logging(log_path: Optional[Path], log_file_level: Optional[int]) -> Path:
    """Set up logging and printing DEBUG logs to STDOUT and DEBUG to a file."""
    if log_path is None:
        log_path = Path('logs/') / Path(__file__).with_suffix('.log').name
    if log_file_level is None:
        log_file_level = logging.DEBUG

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


def handle_csv(csv_path:Path) -> None:
    """Process the report into the output dir."""
    logger.debug('- parsing csv file')
    logger.debug('  Path: %s', csv_path.absolute())
    df = pd.read_csv(csv_path)
    try:
        df = (df.drop_duplicates()
                .rename(columns={
                    'Longitude': 'lon',
                    'Latitude': 'lat',
                    'Altitude': 'alt',
                    #'PPM-M': 'ppm',
                    'Unix Time (Device)': 'time_ms',
                    })
                .drop(columns=[
                    'Time (Device)',
                    'Time (GPS)',
                    'Unix Time (GPS)',
                    ])
            )
    except KeyError:
        logger.warning('Standard Columns not present. Using column names from gps CSV.')
        df['time_ms'] = df['time'] * 1000
        df = df.drop(columns=['gps_time'])

    #min_lon = -102.11251
    #max_lon = -102.09287
    #min_lat = 31.69001
    #max_lat = 31.70060
    #df = df[df['lon'].between(min_lon, max_lon)]
    #df = df[df['lat'].between(min_lat, max_lat)]

    if SPLIT_PASSES_BY_DIRECTION:
        df[['prev_lon', 'prev_lat', 'prev_time_ms']] = df[['lon', 'lat', 'time_ms']].shift(1)
        #df = df.dropna()
        df['distance_mi'] = haversine_vector(
            df[['prev_lat', 'prev_lon']],
            df[['lat', 'lon']],
            Unit.MILES)
        df['time_delta_ms'] = df['time_ms'] - df['prev_time_ms']
        # 3_600_000 ms per hour
        df['speed_mph'] = df['distance_mi'] / (df['time_delta_ms'] / 3_600_000)
        df['tracking'] = np.arctan2(df['lat'] - df['prev_lat'], df['lon'] - df['prev_lon'])
        df['tracking_delta'] = (
            (df['tracking'] - df['tracking'].shift(1) + np.pi) % (2 * np.pi) - np.pi
        )
        df = df.dropna()
        add_split_by_tracking_data(df)
        df = df.drop(columns=['prev_lon', 'prev_lat', 'prev_time_ms', 'distance_mi'])
        print(df)
        print(df.describe())

    logger.debug('- building time index')
    df['datetime'] = pd.to_datetime(df['time_ms'], errors='raise', unit='ms')
    df = df.set_index('datetime')

    logger.debug('> outputting df to csv')
    sep = ' ' if ' ' in csv_path.name else '_'
    new_csv_path = csv_path.with_name(f'{csv_path.stem}{sep}intermediate.csv')
    logger.debug('  Path: %s', new_csv_path.absolute())
    df.to_csv(new_csv_path, index=False)

    if 'groups' in df.columns and df['groups'].max() > 0:
        logger.debug('> outputting df to csv by groups')
        for index, (_i, group) in enumerate(df.groupby(by='groups')):
            new_csv_path = csv_path.with_name(f'{csv_path.stem}{sep}intermediate{sep}{index}.csv')
            logger.debug('  Path: %s', new_csv_path.absolute())
            group.drop(columns=['groups'])
            group.to_csv(new_csv_path, index=False)


    # KML specifics
    features: list[KMLFeature] = []
    features.append(build_gps_coords(df))
    if 'groups' in df.columns and df['groups'].max() > 0:
        # TODO: we should just save the groups from the previous one.
        logger.debug('> building gps coords by group')
        for index, (_i, group) in enumerate(df.groupby(by='groups')):
            features.append(build_gps_coords(group, index))
    if 'PPM-M' in df.columns:
        features.append(build_gas_coords(df))
        features.extend(build_rolling_average(df))

    kml_path = csv_path.with_name(
        csv_path.stem + (' ' if ' ' in csv_path.name else '_') + 'ATA.kml')
    generate_kml(kml_path, features)

    logger.debug('> compressing KML into a KMZ')
    kmz_path = kml_path.with_suffix('.kmz')
    logger.debug('  Path: %s', kmz_path.absolute())
    with zipfile.ZipFile(kmz_path,
                         'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zip_:
        zip_.write(kml_path, 'doc.kml')
    kml_path.unlink()


def add_split_by_tracking_data(df: pd.DataFrame) -> None:
    """Add dir_change and groups to df to be able to split a path by direction."""
    cumu_tracking = 0
    passes = 0
    dataset = 0
    def inner(row: pd.DataFrame) -> int:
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
    df[['dir_change', 'groups']] = df.apply(inner, axis=1, result_type='expand')


def build_gps_coords(df: pd.DataFrame, group=None) -> KMLFeature:
    """Build up the GPS information to be used in the KML"""
    logger.debug('- building gps coords for kml')
    rec_array = df[['lon', 'lat', 'alt']].to_records(index=False)
    coords = rec_array.tolist()
    white_style = Style(styles=[LineStyle(color='FFFFFFFF')])
    if group is None:
        return (coords, 'Airplane Tracker', white_style, False)
    return (coords, f'Airplane Tracker - {group}', white_style, False)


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
        size = pd.Timedelta(minutes, unit='minutes')
        df['PPM-M-moving-average'] = df['PPM-M'].rolling(size, min_periods=1).mean()
        df['PPM-M-moving-std'] = df['PPM-M'].rolling(size, min_periods=1).std(ddof=0)

        coords = df[['lon', 'lat', 'PPM-M-moving-average']].to_records(index=False).tolist()
        blue_line_style = Style(styles=[LineStyle(color='FFFF0000')])
        out.append((coords, f'PPM-M Moving Average ({minutes}min)', blue_line_style, False))

        for std_dev_coeff in (1, 1.25, 1.5, 2):
            df['threshold'] = df['PPM-M-moving-average'] + df['PPM-M-moving-std'] * std_dev_coeff
            coords = df[['lon', 'lat', 'threshold']].to_records(index=False).tolist()
            blue_line_style = Style(styles=[LineStyle(color='FFFF0000')])
            out.append((
                coords,
                f'PPM-M Threshold ({minutes}min, {std_dev_coeff} std)',
                blue_line_style,
                False))

            df['filtered'] = df['PPM-M']
            df.loc[df['PPM-M'] < df['threshold'], 'filtered'] = 0.0
            coords = df[['lon', 'lat', 'filtered']].to_records(index=False).tolist()
            green_line_style = Style(styles=[LineStyle(color='FF00FF00')])
            # ATA: Automatic Threshold Alarm
            out.append(
                (coords, f'ATA ({minutes}min, {std_dev_coeff} std)', green_line_style, False))

        for mean_coeff in (1.25, 1.5, 1.75, 2):
            df['filtered'] = df['PPM-M']
            df.loc[df['PPM-M'] < mean_coeff * df['PPM-M-moving-average'], 'filtered'] = 0.0
            coords = df[['lon', 'lat', 'filtered']].to_records(index=False).tolist()
            orange_line_style = Style(styles=[LineStyle(color='FF00A5FF')])
            # ATA: Automatic Threshold Alarm
            out.append((coords, f'ATA ({minutes}min, {mean_coeff}*avg)', orange_line_style, False))

    return out


def generate_kml(kml_path: Path, features: KMLFeature) -> None:
    """Generate a KML file from the combined CSV information found compiled in df."""
    logger.debug('- generating KML from built features')
    logger.debug('  Path: %s', kml_path.absolute())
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
        geometry=line_string, extrude='ATA' in name or 'PPM' in name or 'Airplane' in name, altitude_mode='absolute')
    return geometry_


if __name__ == '__main__':
    typer.run(main)
