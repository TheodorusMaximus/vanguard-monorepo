"""Recursively find csv files in given folder and run csv2plots.py on them."""
from functools import partial
from pathlib import Path
from traceback import print_exc

import typer
from typing_extensions import Annotated

from csv2plots import plot, Filters, HistogramFunc


def main(
        directory: Path,
        width: Annotated[
            int,
            typer.Option(help='Image Width: Image should be a multiple of 700x500 pixels')
            # Image size constraints are especially true for the mapbox geo-scatter plot.
            ] = 700,
        height: Annotated[
            int,
            typer.Option(help='Image Height: Image should be a multiple of 700x500 pixels')
            ] = 500,
        png: Annotated[
            bool,
            typer.Option(help='Output PNG Files'),
            ] = True,
        svg: Annotated[
            bool,
            typer.Option(help='Output SVG Files'),
            ] = False,
        ) -> None:
    """Created plots using csv2plots.py from CSVs found recursively in
    directory. A batch_commands.txt is also written to directory with equivalent
    commands to csv2plots.py for easy command manipulation.
    """
    if not directory.is_dir():
        raise ValueError('Argument "directory" is not a directory.')
    with open(directory / 'batch_commands.txt', 'wt', encoding='utf-8') as command_file:
        command_file.write(f'Finding CSVs in {directory.absolute()}:\n\n')
        for csv_path in directory.glob('**/*.csv'):
            plotter = partial(plot, csv_path, width=width, height=height, png=png, svg=svg)
            print(f'Batch plotter found "{csv_path.name}".')
            command_file.write(f'{csv_path.relative_to(directory)}:\n')
            command_file.write(
                f'python misc\\csv2plots.py plot "{csv_path.absolute()}"'
                f' --width {width} --height {height}'
                f' --{"" if png else "no-"}png'
                f' --{"" if svg else "no-"}svg'
                ' --line-plot --geo-plot'
                ' -f invalid -f one_std_dev -f two_std_dev'
                '\n')
            try:
                plotter(
                    line_plot=True,
                    geo_plot=True,
                    specified_filters=[Filters.INVALID, Filters.ONE_STD_DEV, Filters.TWO_STD_DEV],
                    )
            except Exception as e:  # pylint: disable=broad-exception-caught
                print_exc()
                print(f'{csv_path.relative_to(directory)} line/geo plot failed with error: {e}')
            command_file.write(
                f'python misc\\csv2plots.py plot "{csv_path.absolute()}"'
                f' --width {width} --height {height}'
                f' --{"" if png else "no-"}png'
                f' --{"" if svg else "no-"}svg'
                ' --heatmap-plot'
                ' --histfunc avg --histfunc max'
                ' -f invalid -f one_std_dev -f two_std_dev'
                '\n')
            try:
                plotter(
                    heatmap_plot=True,
                    hist_funcs=[HistogramFunc.AVG, HistogramFunc.MAX],
                    specified_filters=[Filters.INVALID, Filters.ONE_STD_DEV, Filters.TWO_STD_DEV],
                    )
                command_file.write('\n')
            except Exception as e:  # pylint: disable=broad-exception-caught
                print_exc()
                print(f'{csv_path.relative_to(directory)} heatmap failed with error: {e}')


if __name__ == '__main__':
    typer.run(main)
