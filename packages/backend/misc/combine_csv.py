import argparse
from pathlib import Path

import pandas as pd


def main():
    """Accept zipfile arg, output CSV."""
    parser = argparse.ArgumentParser(
        description='Generate plots from CSV files.')
    parser.add_argument('csv_dir', type=Path, help='parent dir of csv files to combine.')
    parser.add_argument(
        '-o', '--output', type=Path, help='output filename (default based on folder name)')
    args = parser.parse_args()

    csv_path:Path = args.csv_dir
    if not csv_path.is_dir():
        raise ValueError('csv_dir must be a directory.')

    output = args.output
    if output is None:
        output = csv_path / (csv_path.name + '.csv')
    print(f'Output file: {output}')

    results = csv_path.glob('*.csv')
    csv_paths = list(results)

    combine_csv(csv_paths, output)


def combine_csv(csv_files: list[Path], output:Path) -> None:
    """Combine CSV files into a single one."""
    dfs = [pd.read_csv(csv_file) for csv_file in csv_files]
    df:pd.DataFrame = pd.concat(dfs, ignore_index=True)
    df.to_csv(output)


if __name__ == '__main__':
    main()
