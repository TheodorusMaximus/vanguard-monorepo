"""Grab the data from the CSV files and generate plots."""
from enum import Enum
from functools import partial
from math import ceil, log2
from pathlib import Path
from typing import List, Union, Callable

import pandas as pd
import plotly.express as px
import typer
from typing_extensions import Annotated
# Package Requirements:
# - pandas
# - pyarrow
# - plotly
# - kaleido
# - typer
# Log plots in plotly: https://plotly.com/python/log-plot/
# Static image export in plotly: https://plotly.com/python/static-image-export/

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help='Generate plots from Vanguard Pipeline Inspection Inc CSV files.',
)


# CSV Column Headers
LABEL_LON = 'Longitude'
LABEL_LAT = 'Latitude'
LABEL_PPM = 'PPM-M'
DISPLAY_LABEL_PPM = LABEL_PPM


def filter_out_none(df: pd.DataFrame) -> None:  # pylint: disable=unused-argument
    """Don't apply a filter to the data."""

def filter_out_invalid(df: pd.DataFrame) -> None:
    """Filter out invalid (-1) values."""
    df.query(f'`{LABEL_PPM}` >= 0', inplace=True)

def filter_out_below_one_std_dev(df: pd.DataFrame) -> None:
    """Keep values at or above one standard deviation above the mean."""
    df.query(f'`{LABEL_PPM}` >= {df[LABEL_PPM].mean() + df[LABEL_PPM].std()}', inplace=True)

def filter_out_below_two_std_dev(df: pd.DataFrame) -> None:
    """Keep values at or above two standard deviations above the mean."""
    df.query(f'`{LABEL_PPM}` >= {df[LABEL_PPM].mean() + 2*df[LABEL_PPM].std()}', inplace=True)

def filter_out_below_constant(df: pd.DataFrame, value: float = 0.0) -> None:
    """Filter out a value below a constant."""
    df.query(f'`{LABEL_PPM}` >= {value}', inplace=True)


class Filters(str, Enum):
    """Pre-built filters to apply to the data."""
    NONE = 'none'
    INVALID = 'invalid'
    ONE_STD_DEV = 'one_std_dev'
    TWO_STD_DEV = 'two_std_dev'


FILTER_CONVERSION = {
    Filters.NONE: filter_out_none,
    Filters.INVALID: filter_out_invalid,
    Filters.ONE_STD_DEV: filter_out_below_one_std_dev,
    Filters.TWO_STD_DEV: filter_out_below_two_std_dev,
}


class HistogramFunc(str, Enum):
    """Function to apply to the 2D Histogram (Heatmap) data.
    
    https://plotly.com/python/reference/histogram2d/#histogram2d-histfunc
    """
    AVG = 'avg'
    MAX = 'max'
    MIN = 'min'
    SUM = 'sum'
    COUNT = 'count'


class HistogramNorm(str, Enum):
    """How to normalize the 2D Histogram (Heatmap) data.

    https://plotly.com/python/reference/histogram2d/#histogram2d-histnorm
    """
    NONE = ''
    PERCENT = 'percent'
    PROBABILITY = 'probability'
    DENSITY = 'density'
    PROBABILITY_DENSITY = 'probability density'


@app.command()
def plot(  # pylint: disable=dangerous-default-value
        csv: Path,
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
        line_plot: Annotated[
            bool,
            typer.Option(help='Create a line plot of the data'),
            ] = False,
        log_plot: Annotated[
            bool,
            typer.Option(help='Create a log plot of the data'),
            ] = False,
        geo_plot: Annotated[
            bool,
            typer.Option(help='Create a geo-scatter plot of the data'),
            ] = False,
        heatmap_plot: Annotated[
            bool,
            typer.Option(help='Create a density heatmap plot of the data'),
            ] = False,
        hist_funcs: Annotated[
            List[HistogramFunc],
            typer.Option(
                '--histfunc',
                help='Heatmap: Apply func to PPM data. --heatmap-plot must be specified.',
                ),
            ] = [HistogramFunc.MAX],
        histnorm: Annotated[
            HistogramNorm,
            typer.Option(
                help='Heatmap: Apply normalization to PPM data. --heatmap-plot must be specified.')
        ] = HistogramNorm.NONE,
        histbins: Annotated[
            int,
            typer.Option(
                help='Heatmap: Attempt to specify bins used. --heatmap-plot must be specified.')
        ] = 0,
        all_filters: Annotated[
            bool,
            typer.Option(
                '--all',
                help='All the filters listed under --filter.',
                ),
            ] = False,
        specified_filters: Annotated[
            List[Filters],
            typer.Option(
                '--filter', '-f',
                help='Filter out data',
                ),
            ] = [],
        fixed_filters: Annotated[
            List[float],
            typer.Option(
                '--fixed-filter',
                help='Filter out values less than the provided value.'
                ),
            ] = [],
        ):
    """Create plots for every CSV and filter passed in."""
    if csv.is_dir():
        results = csv.rglob('*.csv')
        csv_paths = list(results)
    elif csv.exists():
        csv_paths = [csv]
    else:
        print(f'Provided CSV does not exist! ({csv})')
        return

    if not any([line_plot, log_plot, geo_plot, heatmap_plot]):
        print('No plotting types specified! Exiting.')
        return

    if not any([png, svg]):
        print('Please specify output file type. Exiting.')
        return

    filters: list[tuple[Union[Filters, Callable], str]] = []
    if all_filters:
        for filter_ in Filters:
            filters.append((FILTER_CONVERSION[filter_], filter_.value))
    for spec_filter in specified_filters:
        if spec_filter.value not in [filter_[1] for filter_ in filters]:
            filters.append((FILTER_CONVERSION[spec_filter], spec_filter.value))
        del spec_filter
    for value in fixed_filters:
        name = f'const_{value}'
        if name not in [filter_[1] for filter_ in filters]:
            new_const_filter = partial(filter_out_below_constant, value=value)
            filters.append((new_const_filter, name))
        del name, value
    if not filters:
        print('No filters specified! Exiting.')
        return

    for csv_path in csv_paths:
        print(f'Processing {csv_path}...')

        try:
            df = get_dataframe(csv_path)
        except ValueError:
            print(f'ERROR: Bad CSV ({csv_path})')
            continue

        for filter_, name in filters:
            print(f'Processing {csv_path.name}: {width}x{height} filter {name}')
            folder = csv_path.parent / csv_path.stem
            folder.mkdir(exist_ok=True)
            base_path = folder / f'{csv_path.stem}-{width}x{height}-filter_{name}'

            # Just get the dataframe again the first time for simplicity's sake.
            df = get_dataframe(csv_path)
            filter_(df)

            if line_plot:
                print(' - Line Plot...', end='', flush=True)
                fig = px.line(df, y=LABEL_PPM, labels={'y':DISPLAY_LABEL_PPM})
                if png:
                    print('png...', end='', flush=True)
                    fig.write_image(base_path.with_name(f'{base_path.name}.PPM_line.png'))
                if svg:
                    print('svg...', end='', flush=True)
                    fig.write_image(base_path.with_name(f'{base_path.name}.PPM_line.svg'))
                print('done!')
                del fig

            if log_plot:
                print(' - Log Plot...', end='', flush=True)
                fig = px.line(df, y=LABEL_PPM, labels={'y':DISPLAY_LABEL_PPM}, log_y=True)
                if png:
                    print('png...', end='', flush=True)
                    fig.write_image(base_path.with_name(f'{base_path.name}.PPM_log.png'))
                if svg:
                    print('svg...', end='', flush=True)
                    fig.write_image(base_path.with_name(f'{base_path.name}.PPM_log.svg'))
                print('done!')
                del fig

            if geo_plot:
                print(' - Geo-Scatter Plot...', end='', flush=True)

                # `factor` and `size_factor` try to scale the size of the bubbles
                # (which are sized according to pixels) to the width and height of the
                # image.

                factor = max(width/700, height/500)
                # This is trial and error. The further from 1, the smaller dots become even smaller.
                size_exp_base = 1.035
                size_factor = factor*3.14  # multiplying by pi because size is area by default.
                # https://plotly.com/python-api-reference/generated/plotly.express.scatter_geo.html
                fig = px.scatter_geo(
                    df,
                    lat=LABEL_LAT,
                    lon=LABEL_LON,
                    size=size_exp_base**df[LABEL_PPM]*size_factor,
                    size_max=15*factor,
                    fitbounds='locations',  # Thx SO! https://stackoverflow.com/a/62657545/2884107
                    color=LABEL_PPM,
                    color_continuous_scale=px.colors.sequential.Bluered,
                    #color_continuous_scale=px.colors.sequential.YlOrRd,
                    )

                if png:
                    print('png...', end='', flush=True)
                    fig.write_image(
                        base_path.with_name(f'{base_path.name}.PPM_Geo_Scatter.png'),
                        width=width,
                        height=height,
                        )
                if svg:
                    print('svg...', end='', flush=True)
                    fig.write_image(
                        base_path.with_name(f'{base_path.name}.PPM_Geo_Scatter.svg'),
                        width=width,
                        height=height,
                        )
                print('done!')

            if heatmap_plot:
                for hist_func in hist_funcs:
                    print(
                        f' - Density Heatmap Plot'
                        f' ({hist_func.value}, {histbins=}, norm={histnorm.name})...',
                        end='', flush=True)

                    # https://plotly.com/python-api-reference/generated/plotly.express.density_heatmap.html
                    fig = px.density_heatmap(
                        df,
                        x=LABEL_LON,
                        y=LABEL_LAT,
                        z=LABEL_PPM,
                        nbinsx=histbins,
                        nbinsy=histbins,
                        histfunc=hist_func.value,
                        histnorm=histnorm.value,
                        #color_continuous_scale=px.colors.sequential.Bluered,
                        color_continuous_scale=px.colors.sequential.Viridis,
                        width=width,
                        height=height,
                        )

                    base_name = (
                        f'{base_path.name}.PPM_Density_Heatmap.{hist_func.value}'
                        f'{f".norm-{histnorm.value}" if histnorm.value else ""}'
                        f'{f".bins-{histbins}" if histbins else ""}'
                    )
                    if png:
                        print('png...', end='', flush=True)
                        fig.write_image(
                            base_path.with_name(base_name + '.png'),
                            )
                    if svg:
                        print('svg...', end='', flush=True)
                        fig.write_image(
                            base_path.with_name(base_name + '.svg'),
                            )
                    print('done!')

    if geo_plot:
        print('Geo Scatter Plot Notice:')
        print('- If the size_exp_base is too large for the dataset, it will appear')
        print('  as if _only_ the maximums are plotted.')


@app.command()
def mapbox(  # pylint: disable=dangerous-default-value
        csv: Path,
        width: Annotated[
            int,
            typer.Option(help='Image Width: Image should be a multiple of 700x500 pixels'),
            ] = 2100,
        height: Annotated[
            int,
            typer.Option(help='Image Height: Image should be a multiple of 700x500 pixels')
            ] = 1500,
        filter_: Filters = Filters.ONE_STD_DEV,
    ):
    """Generate a heatmap overlay on satellite imagery obtained from mapbox for
    a single CSV.
    
    Note that this requires placing a mapbox token inside .mapbox_token within
    the script directory.
    """
    # Mapbox allows something like 50_000 free grabs per month.
    SCRIPT_DIR = Path(__file__).parent  # pylint: disable=invalid-name
    try:
        with open(SCRIPT_DIR / '.mapbox_token', 'rt', encoding='utf-8') as token_file:
            TOKEN = token_file.read()  # pylint: disable=invalid-name
    except FileNotFoundError as exception:
        raise RuntimeError(
            'Mapbox Token not found. Please add it to file ".mapbox_token" in the script dir.'
            ) from exception

    print(f'Processing {str(csv)} ...')
    try:
        df = get_dataframe(csv)
    except ValueError as error:
        print(f'Bad CSV: {str(csv)}')
        raise ValueError(f'Bad CSV: {str(csv)}') from error

    filter_callable = FILTER_CONVERSION[filter_]
    filter_callable(df)

    # pylint:disable=pointless-string-statement
    """Helper function to save different sizes of images of mapbox
    plots.
    
    `factor` and `size_factor` try to scale the size of the bubbles
    (which are sized according to pixels) to the width and height of the
    image. Unfortunately, these values aren't going to be the same
    as above because of the use of log2().

    `width` and `height` should be multiples of 700 and 500,
    respectively, for best results. This is because the zoom level has
    to be specified manually and each zoom level is a factor of two from
    the previous (hence the log2).

    Speaking of `zoom`... if the base number is not correct (right now
    it's 10) to correctly fit the data, then manually adjust it. I did a
    search for how to automatically adjust for this, but hopefully this
    is just a one-off. This
    [question](https://stackoverflow.com/q/63787612/2884107) directly
    relates though.
    """
    # pylint:enable=pointless-string-statement
    print(f'Generating {width}x{height} Mapbox scatter plot.')
    factor = max(log2(width/700), log2(height/500)) + 1

    # This is trial and error. The further from 1, the smaller dots become even smaller.
    size_exp_base = 1.035
    size_factor = factor*3.14  # multiplying by pi because size is area by default.

    # https://plotly.com/python-api-reference/generated/plotly.express.scatter_mapbox.html
    fig = px.scatter_mapbox(
        df,
        lat=LABEL_LAT,
        lon=LABEL_LON,
        size=size_exp_base**df[LABEL_PPM]*size_factor,
        size_max=15*factor,
        color=LABEL_PPM,
        color_continuous_scale=px.colors.sequential.Bluered,
        mapbox_style='satellite',
        zoom=10+ceil(factor)-1,  # TODO: This should be based on the data
    )
    fig.update_layout(mapbox_accesstoken=TOKEN)
    fig.write_image(
        csv.with_suffix(f'.PPM_sat_scatter_{width}x{height}.jpg'),
        width=width,
        height=height,
        )


def get_dataframe(csv_path:Path) -> pd.DataFrame:
    """Parse the data into a df."""
    if not (csv_path.exists() and csv_path.is_file()):
        raise ValueError('csv argument not a valid file!')
    return pd.read_csv(csv_path)


if __name__ == '__main__':
    app()
