"""Convert zip file reports to KML files. Must be run from parent dir."""
import argparse
from datetime import datetime
from pathlib import Path
from pprint import pprint
from tempfile import TemporaryDirectory
from typing import Optional
import zipfile

from data2kml import data2kml, find_offset


OffsetSeconds = float
LogOffsetsType = list[tuple[datetime, OffsetSeconds]]


def main():
    """Accept zipfile arg, output reports."""
    parser = argparse.ArgumentParser(
        description='Convert zip data to KML files using data2kml.py.'
                    ' Run from parent directory.')
    parser.add_argument('zip', type=Path, help='NAH Report zip file.')
    parser.add_argument('-o', '--output-dir', type=Path, default=None,
                        help='Output directory (default: folder next to zip with same name)')
    args = parser.parse_args()

    zip_:Path = args.zip
    if not (zip_.exists() and zip_.is_file()):
        raise ValueError('zip argument not a valid file!')

    if args.output_dir is None:
        output_dir = zip_.parent / zip_.stem
    else:
        output_dir = args.output_dir

    if not output_dir.exists() or not output_dir.is_dir():
        output_dir.mkdir()

    handle_zip(zip_, output_dir)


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
        print('Log offsets:')
        pprint(log_offsets)

        for report_dir in temp_dir.glob('report*'):
            offset = find_log_offset(report_dir, log_offsets)
            if offset is None:
                print(f'{report_dir.name} has no suitable offset. Skipping.')
                continue
            print(f'Log offset for {report_dir.name}: {offset}')
            try:
                generate_report(report_dir, offset, output_dir)
            except ValueError as error:
                print(f'{report_dir.name} failed with error: {error}')
            except FileExistsError:
                print('Error: Output reports already exist! (Delete them to regenerate.)')
                break


def parse_logs(log_dir:Path) -> LogOffsetsType:
    """
    Parse the logs, return a reverse sorted list of tuples containing datetime
    of the log timestamp and the log's offset.
    """
    log_offsets = []
    for file in log_dir.glob('log*'):
        try:
            offset = find_offset(file)
        except ValueError as error:
            print(error)
            continue
        # sample log name: log_79_20230811_103400.txt
        # Strip out everything before the actual timestamp.
        log_name = file.name.split('_', maxsplit=2)[-1]
        timestamp = datetime.strptime(log_name, '%Y%m%d_%H%M%S.txt')
        log_offsets.append((timestamp, offset))
    log_offsets.sort(key=lambda x: x[0], reverse=True)
    return log_offsets


def generate_report(report_dir:Path, offset:float, output_dir:Path) -> None:
    """Generate the report into the output dir."""
    rmld_file = report_dir / 'raw_data.txt.bz2'
    if not rmld_file.exists():
        print(f'{report_dir.name} is missing its RMLD file. Skipping.')
        return
    gps_file = report_dir / 'gps_data.csv.bz2'
    if not gps_file.exists():
        print(f'{report_dir.name} is missing its GPS file. Skipping.')
        return

    # Get regular report
    data2kml(gps_file, rmld_file, offset, extrapolate=False, kmz=False)
    kml_file = gps_file.with_suffix('.kml')
    if not kml_file.exists():
        print(f'{report_dir.name} failed to generate a KML file. Skipping.')
        return
    renamed_kml = output_dir / (report_dir.name + '.kml')
    kml_file.rename(renamed_kml)

    # Now get extrapolated report
    if True:  # pylint: disable=using-constant-test
        kml_file = gps_file.with_suffix('.kml')
        data2kml(gps_file, rmld_file, offset, extrapolate=True, kmz=False)
        if not kml_file.exists():
            print(f'{report_dir.name} failed to generate a KML file. Skipping.')
            return
        renamed_kml = output_dir / f'extrapolated {report_dir.name}.kml'
        kml_file.rename(renamed_kml)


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


if __name__ == '__main__':
    main()
