"""Convert data from the NAH Raspberry Pi program to KML for easy viewing.

Author: Nick Gunderson
Copyright: 2023
"""
#! python3

import argparse
import bz2
import csv
from functools import partial
from pathlib import Path
from typing import Optional, TypedDict
from warnings import warn
from zipfile import ZipFile, ZIP_DEFLATED

from fastkml import kml, geometry
from fastkml.styles import Style, LineStyle
from more_itertools import sliced

from nah.airplane import Airplane
from nah.common import Coordinate3D, Coordinates, Seconds, GasMeas


# Google Earth will only display a line that is at most 32763 coords.
MAX_COORDS_LENGTH = 32761


Longitude = float
Latitude = float


class GPSData(TypedDict):
    """Basically one line of the GPS CSV file with compiled coords."""
    time: Seconds
    mode: int
    lat: Latitude
    lon: Longitude
    alt: float
    gps_time: str
    coords: Coordinate3D


gps_field_conv = {
    'time': float,
    'mode': int,
    'lat': float,
    'lon': float,
    'alt': float,
    'gps_time': str,
}


class RMLDData(TypedDict):
    """Relevant Line from RMLD Data CSV."""
    ppm: GasMeas
    time: Seconds
    adj_time: Seconds


def main():
    """Main entry-point to convert the NAH files to KML for easy viewing."""
    parser = argparse.ArgumentParser(description='Convert NAH data files to KML')
    parser.add_argument('gps_file', type=Path, help='GPS CSV or BZ2')
    parser.add_argument('-r', '--rmld-file', type=Path,
                        help='RMLD CSV or BZ2. If not given, only provide GPS Airplane Path.')
    offset_group = parser.add_mutually_exclusive_group()
    offset_group.add_argument('-o', '--rmld-offset',
                              action='store', type=float, dest='offset',
                              help='Time offset of RMLD data relative to GPS.')
    offset_group.add_argument('-l', '--offset-from-log',
                              action='store', type=find_offset, dest='offset',
                              help='Get RMLD time offset from log.')
    parser.add_argument('-e', '--extrapolate', action='store_true',
                        help='Extrapolate all gas points')
    parser.add_argument('-z', '--kmz', action='store_true', help='Save output as KMZ.')
    args = parser.parse_args()
    gps_file: Path = args.gps_file
    rmld_file: Optional[Path] = args.rmld_file
    offset: Optional[float] = args.offset

    data2kml(gps_file, rmld_file, offset, args.extrapolate, args.kmz)


def data2kml(
        gps_file: Path,
        rmld_file: Optional[Path],
        offset: Optional[float] = None,
        extrapolate: bool = False,
        kmz: bool = True,
        ):
    """Convert NAH files to KML. Output file based on GPS filename."""
    named_coords: list[tuple[Coordinates, str]] = []
    gps_data = parse_gps_file(gps_file)
    named_coords.append((generate_airplane_coords(gps_data), 'Airplane Tracker'))

    if rmld_file is not None:
        if offset is None:
            print('RMLD offset not provided. Using 0.0 s.')
            offset = 0.0
        elif offset in (float('inf'), float('-inf')):
            raise ValueError('--rmld-offset may not be (+/-) infinity.')
        rmld_data = parse_rmld_file(rmld_file, offset=offset)
        named_coords.append((generate_gas_coords(gps_data, rmld_data), 'Gas Measurement Tracker'))
        if extrapolate:
            named_coords.append(
                (extrapolate_gas_coords(gps_data, rmld_data),
                 'Extrapolated Gas Measurement Tracker'))

    named_geometries = create_geometries(named_coords)
    build_and_write_kml(named_geometries, gps_file, kmz)


def build_and_write_kml(
        named_geometries: list[tuple[geometry.Geometry, str]],
        gps_file: Path,
        kmz: bool):
    """Write the geometries to the output file."""
    kml_object = generate_kml(named_geometries)
    if kmz:
        kmz_output_file = gps_file.with_suffix('.kmz')
        print(kmz_output_file)
        with ZipFile(kmz_output_file, 'w', ZIP_DEFLATED) as zip_file:
            zip_file.writestr('doc.kml', data=kml_object)
    else:
        kml_output_file = gps_file.with_suffix('.kml')
        print(kml_output_file)
        with open(kml_output_file, 'wt', encoding='utf8') as file:
            file.write(kml_object)


def parse_gps_file(gps_file: Path) -> list[GPSData]:
    """Pull GPS Data from gps_file."""
    if gps_file.suffix.lower() == '.bz2':
        open_func = partial(bz2.open, compresslevel=5)
    else:
        open_func = partial(open, encoding='utf8')

    gps_data = []
    with open_func(gps_file, 'rt') as file:
        file_iter = iter(file)
        gps_fieldnames = next(file_iter).strip().split(',')
        for name in gps_fieldnames:
            if name not in gps_field_conv:
                warn(f'Field "{name}" not in type conv dictionary. Using default type str.')
                gps_field_conv[name] = str

        reader = csv.DictReader(file_iter, gps_fieldnames)
        try:
            for line in reader:
                line: GPSData
                # Convert the CSV fields to actual types.
                for (key, value) in line.items():
                    try:
                        line[key] = gps_field_conv[key](value)
                    except ValueError:
                        if line['mode'] not in (1, '1'):
                            warn(f'Failed to parse GPS line: {line}.')
                        break
                else:
                    line['coords'] = Coordinate3D(line['lon'], line['lat'], line['alt'])
                    gps_data.append(line)
        except EOFError:
            warn(f'GPS file {gps_file} corrupted')
    return gps_data


def parse_rmld_file(rmld_file: Path, offset: Optional[Seconds] = None) -> list[RMLDData]:
    """Pull RMLD Data from rmld_file and apply offset to the timestamps."""
    fault_warned = False
    if rmld_file.suffix.lower() == '.bz2':
        open_func = partial(bz2.open, compresslevel=5)
    else:
        open_func = partial(open, encoding='utf8')

    if offset is None:
        offset = 0.0

    rmld_data: list[RMLDData] = []
    with open_func(rmld_file, 'rt') as file:
        reader = csv.reader(file, delimiter=' ', skipinitialspace=True)
        try:
            for line in reader:
                entry: RMLDData = {}
                try:
                    entry['ppm'] = GasMeas(line[1])

                    sys_faults = int(line[6], base=16)

                    sec = int(line[-2])
                    msec = int(line[-1])
                    entry['time'] = Seconds(sec + msec/1000)
                    entry['adj_time'] = entry['time'] + offset
                except ValueError:
                    warn(f'RMLD Row failed to parse: {line}')
                    continue
                rmld_data.append(entry)
                if not fault_warned and sys_faults:
                    warn(f'RMLD file {rmld_file} shows fault readings/flags.')
                    fault_warned = True
        except EOFError:
            warn(f'RMLD file {rmld_file} corrupted.')
    return rmld_data


def create_geometries(
        named_coords: list[tuple[Coordinates,str]],
        ) -> list[tuple[geometry.Geometry,str]]:
    """Create named geometries from coordinates, splitting them as necessary."""
    named_geometries: list[tuple[geometry.Geometry,str]] = []
    for (coords, name) in named_coords:
        if len(coords) <= MAX_COORDS_LENGTH:
            geometry_ = build_geometry(coords)
            named_geometries.append((geometry_, name))
        else:
            coord_groups = list(sliced(coords, MAX_COORDS_LENGTH))
            for index,coord_group in enumerate(coord_groups):
                geometry_ = build_geometry(coord_group)
                new_name = name + f' ({index+1} of {len(coord_groups)})'
                named_geometries.append((geometry_, new_name))
    return named_geometries


def generate_kml(named_geometries: list[tuple[geometry.Geometry, str]]) -> str:
    """Generate KML file from the geometries."""
    kml_ = kml.KML()
    doc = kml.Document(name='Device Report')
    doc.isopen = 1
    kml_.append(doc)

    # Yellow color for gas line; KML colors: <color>AABBGGRR</color>
    yellow_line_style = Style(styles=[LineStyle(color='FF00FFFF')])
    aqua_line_style = Style(styles=[LineStyle(color='FFFFFF00')])

    names = [name for (_, name) in named_geometries]
    only_airplane_data = not any('Gas' in geometry_name for geometry_name in names)
    for (geometry_, name) in named_geometries:
        placemark = kml.Placemark(name=name)
        placemark.geometry = geometry_

        if only_airplane_data:
            placemark.visibility = 1
        elif 'Gas' in name and 'Extrapolated' not in name:
            placemark.visibility = 1
        else:
            placemark.visibility = 0

        if 'Gas' in name:
            if 'Extrapolated' in name:
                placemark.append_style(aqua_line_style)
            else:
                placemark.append_style(yellow_line_style)
        doc.append(placemark)

    #poi_folder = kml.Folder(name='Points of Interest')
    #_generate_poi_geometries(poi_folder)
    #doc.append(poi_folder)

    data = kml_.to_string()
    return data


def generate_airplane_coords(gps_data: list[GPSData]) -> Coordinates:
    """Generate the airplane LineStrings from the GPS data."""
    coordinates = list(map(lambda x: x['coords'], gps_data))
    airplane_coords = list(map(lambda x: (x.lon, x.lat, x.alt), coordinates))
    return airplane_coords


def generate_gas_coords(
        gps_data: list[GPSData], rmld_data: list[RMLDData]) -> geometry.Geometry:
    """Generate the gas LineStrings from GPS and RMLD Data.

    Gas maximums are plotted at each GPS point.
    """
    if not gps_data:
        raise ValueError('No GPS data available.')
    if not rmld_data:
        raise ValueError('No RMLD data available.')

    geo_coords = []
    gps_iter = iter(gps_data)
    rmld_iter = iter(rmld_data)
    rmld_point = next(rmld_iter)
    while rmld_point is not None:
        try:
            gps_point = next(gps_iter)
        except StopIteration:
            break

        if rmld_point['adj_time'] >= gps_point['time']:
            continue

        max_point = rmld_point
        while rmld_point['adj_time'] < gps_point['time']:
            if rmld_point['ppm'] > max_point['ppm']:
                max_point = rmld_point
            try:
                rmld_point = next(rmld_iter)
            except StopIteration:
                rmld_point = None
                break

        coord = gps_point['coords']
        geo_coords.append((coord.lon, coord.lat, max_point['ppm']))
        del coord
    return geo_coords


def build_geometry(
        gas_coords: list[tuple[Longitude, Latitude, RMLDData]]) -> geometry.Geometry:
    """Generate the extrapolated gas LineStrings from GPS and RMLD Data.

    RMLD points prior to the first GPS point are extrapolated based on the first
    two GPS points. RMLD points after the last GPS point are extrapolated based
    on the last two GPS points.

    The GPS list must have at least two GPS points.
    """
    line_string = geometry.LineString(gas_coords)
    extrap_geom = geometry.Geometry(
        geometry=line_string, extrude=True, altitude_mode='absolute')
    return extrap_geom


def extrapolate_gas_coords(
        gps_data: list[GPSData],
        rmld_data: list[RMLDData],
        ) -> list[tuple[Longitude, Latitude, RMLDData]]:
    """Extrapolated gas coordinates from GPS and RMLD Data.

    RMLD points prior to the first GPS point are extrapolated based on the first
    two GPS points. RMLD points after the last GPS point are extrapolated based
    on the last two GPS points.

    The GPS list must have at least two GPS points.
    """
    # TODO: This function should be tested individually. There are many edge cases.
    if len(gps_data) < 2:
        raise ValueError('GPS Data must have at least two points.')
    if not rmld_data:
        raise ValueError('No RMLD data available.')

    gas_coords = []
    gps_iter = iter(gps_data)
    rmld_iter = iter(rmld_data)

    gps_point = next(gps_iter)
    airplane = Airplane()
    airplane.set_coords(gps_point['coords'], gps_point['time'])

    rmld_point = next(rmld_iter)
    for gps_point in gps_iter:
        airplane.set_coords(gps_point['coords'], gps_point['time'])

        while rmld_point['adj_time'] < gps_point['time']:
            e_coord = airplane.extrapolate(rmld_point['adj_time'])
            gas_coords.append((e_coord.lon, e_coord.lat, rmld_point['ppm']))

            try:
                rmld_point = next(rmld_iter)
            except StopIteration:
                rmld_point = None
                break

        if rmld_point is None:
            break
    else:
        for rmld_point in rmld_iter:
            e_coord = airplane.extrapolate(rmld_point['adj_time'])
            gas_coords.append((e_coord.lon, e_coord.lat, rmld_point['ppm']))
    return gas_coords


def _generate_poi_geometries(folder: kml.Folder, poi_data) -> None:
    """Generate POI geometries and append them directly to the KML folder."""
    for (coord, gas_meas, image_path_str, time_str) in poi_data:
        point = geometry.Point(coord.lon, coord.lat, gas_meas)
        point_geom = geometry.Geometry(
            geometry=point, extrude=True, altitude_mode='absolute')
        description = ''
        if image_path_str:
            description += (
                f'<img src="{image_path_str}" width="640" height="480"></img>'
                f'<br />'
            )
        description += (
            f'Time: {time_str}<br />'
            f'(lat={round(coord.lat, 6)}, lon={round(coord.lon, 6)})<br />'
            f'Gas Measurement (PPM): {round(gas_meas, 1)}<br />'
        )
        placemark = kml.Placemark(
            name=f'Gas: {round(gas_meas, 1)} ppm',
            description=description,
        )
        placemark.geometry = point_geom
        folder.append(placemark)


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


if __name__ == '__main__':
    main()
