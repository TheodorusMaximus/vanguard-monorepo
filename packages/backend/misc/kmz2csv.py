"""Grab the data from Aaron's KMZ files and export it as a csv.

Now it should also work with KML files from both the iPad and data2kml.py.
"""
import argparse
from io import StringIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import zipfile

from fastkml import KML, Placemark
from fastkml.geometry import LineString
import pandas as pd


Latitude = float
Longitude = float
Altitude = float
Coordinate = tuple[Longitude, Latitude, Altitude]
Coordinates = list[Coordinate]

NamedCoordinates = tuple[str, Coordinates]


def main():
    """Accept zipfile arg, output CSV."""
    parser = argparse.ArgumentParser(
        description='Convert KMZ data to CSV files.')
    parser.add_argument(
        'kmz', type=Path, help='kmz file (or parent dir of kmz files) to extract CSV from')
    args = parser.parse_args()

    kmz_path:Path = args.kmz
    if kmz_path.is_dir():
        results = kmz_path.rglob('*.kmz')
        kmz_paths = list(results)
    else:
        kmz_paths = [kmz_path]

    for kmz_path in kmz_paths:
        try:
            csv_data = process_kmz_file(kmz_path)
        except ValueError:
            print(f'Bad KMZ: {str(kmz_path)}')
        except NotImplementedError as exc:
            print(f'{kmz_path.name} failed: {exc}')
        else:
            csv_filename = kmz_path.with_suffix('.csv')
            with open(csv_filename, 'wt', encoding='utf-8', newline='') as file:
                file.write(csv_data)
            print(f'Wrote CSV: {csv_filename}')


def process_kmz_file(kmz_path: Path) -> str:
    """Unzip kmz, find data file and return its contents. Works with kml files."""
    if not (kmz_path.exists() and kmz_path.is_file()):
        raise ValueError('kmz argument not a valid file!')

    with TemporaryDirectory() as temp_dir:
        temp_dir = Path(temp_dir)

        try:
            with zipfile.ZipFile(kmz_path, mode='r') as zip_:
                zip_.extractall(path=temp_dir)
        except zipfile.BadZipFile:
            # Assume that a KML was passed in.
            return process_doc_kml(kmz_path)

        data_bin_path = temp_dir / 'data.bin'
        if data_bin_path.exists():
            return process_data_bin(data_bin_path)

        doc_kml_path = temp_dir / 'doc.kml'
        if doc_kml_path.exists():
            return process_doc_kml(doc_kml_path)

        raise ValueError(f'data.bin and doc.kml not present in {kmz_path}.')


def process_data_bin(path: Path) -> str:
    """Process the data.bin into the CSV format.
    
    Each line of data.bin looks like this:
    {"lat":40.58852,"lon":-105.13940,"alt":1739.43792,"ppm":86.03000,"alarming":0,"image":null}
    """
    with open(path, 'rt', encoding='utf-8') as file:
        data = file.read()
    header = 'lat,lon,alt,ppm,alarming,image'
    new_lines = [header]
    for line in data.splitlines():
        line = line[1:-1]  # discard the { and }.
        new_line, _ = re.subn('".*?":', '', line)
        new_lines.append(new_line)
    return '\n'.join(new_lines) + '\n'


def process_doc_kml(path: Path) -> str:
    # pylint: disable=line-too-long
    """Process the doc.kml into the CSV format.

    Note: data2kml.py can also split up placemarks if they have too many
    coordinates for Google Earth to properly display. In that case, for example,
    "Gas Measurement" will be displayed as "Gas Measurement (x of y)".

    Example document format:

    <Document>
        ...
        <Placemark>
            <name>Gas Measurement</name>
            <LineString>
                ...
                <coordinates>-95.55203,30.05725,71.08000 ...</coordinates>
            </LineString>
        </Placemark>
        <Folder>
            <name>Points of Interest</name>
            <Placemark>
                <name>Gas: 130.36000 PPM-M</name>
                <visibility>1</visibility>
                <description>&lt;img src="images/1710768238958.jpg" height="480"/&gt;&lt;br/&gt;Time: 2024-03-18T13:23:58.958Z&lt;br/&gt;(lat=30.06022, lon=-95.55293)&lt;br/&gt;Gas Measurement (PPM-M): 130.36000&lt;br/&gt;</description>
                <Point>
                    <extrude>1</extrude>
                    <altitudeMode>absolute</altitudeMode>
                    <coordinates>-95.55293,30.06022,130.36000</coordinates>
                </Point>
            <Placemark>
        </Folder>
    </Document>
    """
    # pylint: enable=line-too-long
    kml = KML()
    kml.from_string(path.read_text('utf-8'))
    line_strings: list[NamedCoordinates] = []
    for feature in kml.features():
        get_kml_linestrings(feature, line_strings)

    named_coords: dict[str, Coordinates] = {}
    print('Found the following sets of coordinates:')
    for (name, coords) in line_strings:
        print(f' - {name}')
        named_coords[name] = coords

    if 'Airplane Tracker' not in named_coords or 'Gas Measurement Tracker' not in named_coords:
        # TODO: fix for trackers that are split by data2kml.py
        raise NotImplementedError(
            "KML parser didn't find expected Trackers (split trackers not implemented)")
    df1 = pd.DataFrame(
        named_coords['Airplane Tracker'],
        columns=['Longitude', 'Latitude', 'Altitude'])
    df2 = pd.DataFrame(
        named_coords['Gas Measurement Tracker'],
        columns=['Longitude', 'Latitude', 'PPM-M'])
    df = pd.merge(df1, df2, on=['Longitude', 'Latitude'])

    string_io = StringIO()
    df.to_csv(string_io, index=False)
    return string_io.getvalue()


def get_kml_linestrings(feature: KML, line_strings: list[NamedCoordinates]) -> None:
    """Search through a KML for Placemarks containing LineString geometries."""
    if not isinstance(feature, Placemark):
        for child_feature in feature.features():
            get_kml_linestrings(child_feature, line_strings)
        return
    if not isinstance(feature.geometry, LineString):
        return
    named_item = (feature.name, feature.geometry.coords)
    line_strings.append(named_item)


if __name__ == '__main__':
    main()
