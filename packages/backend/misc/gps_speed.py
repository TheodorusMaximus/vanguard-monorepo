"""Calculate Speed in MPH for the GPS data."""

import bz2
from pathlib import Path

from haversine import haversine_vector, Unit
import pandas as pd
import typer

# MS_PER_HOUR = 60 (minutes / hour) * 60 (seconds / minute) * 1000 (ms / second)
MS_PER_HOUR = 60 * 60 * 1000


def main(gps_path: Path) -> None:
    """Add speed column to the GPS data and write a new CSV."""
    try:
        df = parse_gps(gps_path)
    except Exception as e:  # pylint: disable=broad-exception-caught
        print(f'Error! {e}')
    else:
        output_path = gps_path.with_name(f'{gps_path.stem}_with_speed{"".join(gps_path.suffixes)}')
        df.to_csv(output_path, index=False)
        print(f'Finished! Output written to: {output_path.absolute()}')


def parse_gps(gps_path: Path) -> pd.DataFrame:
    """Parse GPS data."""
    if gps_path.suffix.lower() == '.bz2':
        with bz2.open(gps_path, 'rt', compresslevel=5) as file:
            df = pd.read_csv(file)
    elif gps_path.suffix.lower() == '.csv':
        df = pd.read_csv(gps_path)
    else:
        raise ValueError('Invalid GPS file provided. Expected csv or bz2 extension.')

    df = df.query('mode > 1')
    if df.empty:
        raise ValueError('Empty ')

    # NOTE: Copied over from zip2csv.. I'm not sure why I converted the time to ms.
    df['time_ms'] = df['time'] * 1000
    df[['prev_lon', 'prev_lat', 'prev_time_ms']] = df[['lon', 'lat', 'time_ms']].shift(1)
    df = df.dropna()
    df['distance_mi'] = haversine_vector(
        df[['prev_lat', 'prev_lon']], df[['lat', 'lon']], Unit.MILES
    )
    df['time_delta_ms'] = df['time_ms'] - df['prev_time_ms']
    df['speed_mph'] = df['distance_mi'] / (df['time_delta_ms'] / MS_PER_HOUR)

    df = df.drop(columns=['distance_mi', 'time_delta_ms'])
    df = df.drop(columns=['prev_lon', 'prev_lat', 'prev_time_ms'])
    df = df.drop(columns=['time_ms'])
    return df


if __name__ == '__main__':
    typer.run(main)
