"""Calculate the total distance of LineStrings in KML/KMZ files."""

import csv
import logging
import os
from pathlib import Path
import sys
import tkinter
from tkinter import messagebox
from tkinter import ttk
import tkinter.filedialog
from typing import List, NamedTuple, Optional, Union
import zipfile

from fastkml import kml, geometry
import haversine
from more_itertools import pairwise
import typer
from typing_extensions import Annotated


logger = logging.getLogger(__name__)


class Coordinate3D(NamedTuple):
    """Simple Container for 3D coordinate"""

    lon: float = 0.0
    lat: float = 0.0
    alt: float = 0.0

    @property
    def lat_lon(self):
        """Convenience method to get lat,lon tuple."""
        return (self.lat, self.lon)


Coordinates = list[Coordinate3D]


class NamedCoordinates(NamedTuple):
    """Coordinate set named from its KML Feature."""

    name: str
    coords: Optional[Coordinates] = None
    error: Optional[Exception] = None
    distance_mi: Optional[float] = None


class FileResults(NamedTuple):
    """Results for each file."""

    path: Path
    named_coords: Optional[NamedCoordinates] = None
    error: Optional[Exception] = None


TITLE = "KML/KMZ Distancer"

INSTRUCTIONS = """\
Select the KML / KMZ file(s) for which to measure distances.
Total distance will be displayed in a pop-up and individual
distances written to CSV file.

(Note: you can also drag the file(s) over this program's EXE.)
"""

LOG_FILENAME = "k_distancer_logs.txt"


def main(
    files: Annotated[Optional[List[Path]], typer.Argument()] = None,
    show_result: Annotated[
        bool, typer.Option(help="Show results for files passed in through the CLI")
    ] = True,
    save_csv: Annotated[
        bool, typer.Option(help="Save results for files passed in through the CLI")
    ] = True,
) -> None:
    """Put the Latitude column before Longitude in the app deliverable."""
    setup_logging()
    if not files:
        root = tkinter.Tk()
        root.title(TITLE)
        frame = ttk.Frame(root, padding=10)
        frame.grid()

        def select_files() -> None:
            """Select Files"""
            files = tkinter.filedialog.Open(
                parent=frame,
                title="Select KML/KMZ file(s)...",
                filetypes=[("KML;KMZ", "*.kml;*.kmz"), ("KML", "*.kml"), ("KMZ", "*.kmz")],
                multiple=True,
            ).show()
            if not files:
                return
            files = [Path(file) for file in files]
            handle_files(files, show_result=True, parent=frame)

        ttk.Label(frame, text=INSTRUCTIONS).grid(column=0, row=0)
        ttk.Button(frame, text="Select KML/KMZ file(s)...", command=select_files).grid(
            column=0, row=1
        )
        root.mainloop()
    else:
        handle_files(files, show_result, save_csv)


def handle_files(
    files: list[Path],
    show_result: bool,
    save_csv: Optional[bool] = None,
    parent: tkinter.Frame = None,
) -> None:
    """Swap columns in provided files and show results in message box if show_result."""
    results: list[FileResults] = []
    for file in files:
        if not file.exists():
            results.append(FileResults(file, error=FileNotFoundError("File does not exist!")))
            continue
        try:
            named_coords = parse_geometries(file)
            results.append(FileResults(file, named_coords=named_coords))
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.exception('%s: %r', file, e)
            results.append(FileResults(file, error=e))
    if show_result:
        total_distance = 0.0
        distance_messages = []
        error_messages = []

        for result in results:
            if result.error is not None:
                error_messages.append(f"- {result.path}: {result.error}")
                continue
            distance = sum(nc.distance_mi for nc in result.named_coords)
            total_distance += distance
            distance_messages.append(f"- {result.path}: {distance:0.2f} mile(s)")

        message_lines = []

        if distance_messages:
            message_lines.append("Distances:")
            message_lines.extend(distance_messages)
            message_lines.append("")
            message_lines.append(f"Total Distance: {total_distance:0.2f} mile(s)")

        if error_messages:
            if distance_messages:
                message_lines.append("")
            message_lines.append("The following files failed:")
            message_lines.extend(error_messages)

        if save_csv:
            message_lines.append("")
            message_lines.append("CSV files will be created alongside each successful file.")

        if save_csv is None and distance_messages:
            message_lines.append("")
            message_lines.append("Would you like a verbose CSV saved for each file?")
            save_csv = messagebox.askyesno("Completed!", "\n".join(message_lines), parent=parent)
        elif not distance_messages and error_messages:
            messagebox.showerror("Failed with error(s)", "\n".join(message_lines), parent=parent)
        else:
            messagebox.showinfo("Completed!", "\n".join(message_lines), parent=parent)
    if save_csv:
        for result in results:
            if result.error is not None:
                continue
            write_csv(result)


def parse_geometries(path: Path) -> list[NamedCoordinates]:
    """Parse a KML/KMZ file for the pipeline information.

    Raises a ValueError if there are no datasets in the KML file.
    """
    if path.suffix.lower() == '.kml':
        with open(path, "rb") as file:
            doc_bytes = file.read()
    elif path.suffix.lower() == '.kmz':
        with zipfile.ZipFile(path, 'r') as kmz:
            kmz_path = zipfile.Path(kmz)
            for file_info in kmz_path.iterdir():
                if file_info.suffix.lower() == '.kml':
                    break
            else:
                raise ValueError('KMZ file is invalid (KML file not found in the archive)')
            doc_bytes = file_info.read_bytes()
    else:
        raise ValueError('Only KML and KMZ files are supported.')
    k = kml.KML()
    k.from_string(doc_bytes)
    named_coords = _find_coords(k)
    if not named_coords:
        raise ValueError("No coordinate sets found.")
    return named_coords


def _find_coords(
    parent: Union[kml.KML, kml.Document, kml.Folder],
) -> list[NamedCoordinates]:
    """Search KML, Document, and Folder types for Geometry Placemarks."""
    named_coords: list[NamedCoordinates] = []
    for child in parent.features():
        if isinstance(child, (kml.Document, kml.Folder)):
            named_coords.extend(_find_coords(child))
        elif isinstance(child, kml.Placemark) and hasattr(child, "geometry"):
            named_coords.extend(_find_coords_geometry(child.name, child.geometry))
        else:
            print(f'Unhandled child: {type(child)}')
    return named_coords


def _find_coords_geometry(name: str, geo: kml.Geometry) -> list[NamedCoordinates]:
    """Parse the Geometry for coordinates."""
    named_coords: list[NamedCoordinates] = []
    if isinstance(geo, (geometry.MultiLineString,)):
        for index, child_geo in enumerate(geo.geoms):
            named_coords.extend(_find_coords_geometry(f'{name}_{index}', child_geo))
    elif isinstance(geo, (geometry.LineString,)):
        coords: Coordinate3D = []
        for coord in geo.coords:
            coords.append(Coordinate3D(lon=coord[0], lat=coord[1], alt=coord[2]))
        distance = 0.0
        for c1, c2 in pairwise(coords):
            distance += haversine.haversine(c1.lat_lon, c2.lat_lon, unit=haversine.Unit.MILES)
        named_coords.append(NamedCoordinates(name=name, coords=coords, distance_mi=distance))
    return named_coords


def write_csv(file_results: FileResults) -> None:
    """Create a CSV file and write the file results to it."""
    total_distance = sum(nc.distance_mi for nc in file_results.named_coords if nc is not None)
    columns = ("name", "distance_mi", "total_distance")

    csv_path = file_results.path.with_name(file_results.path.stem + " distances.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(columns)

        for nc in file_results.named_coords:
            if nc is None:
                continue
            nc: NamedCoordinates
            writer.writerow((nc.name, nc.distance_mi, total_distance))


def setup_logging() -> None:
    """Setup Logging."""
    runtime_path = get_runtime_path()
    log_path = runtime_path / LOG_FILENAME
    logging.basicConfig(
        filename=log_path, encoding='utf-8', level=logging.INFO, format='%(asctime)s %(message)s'
    )


def get_runtime_path() -> Path:
    """Get the Path of the Frozen EXE (Pyinstaller) or the script.

    Note: a different function needs to be used to find data that is *packaged*
    using pyinstaller.
    """
    # https://stackoverflow.com/a/48817163/2884107

    if getattr(sys, 'frozen', False):
        # running_mode = 'Frozen/executable'
        application_path = os.path.dirname(sys.executable)
    else:
        try:
            app_full_path = os.path.realpath(__file__)
        except NameError:
            # running_mode = 'Interactive'
            application_path = os.getcwd()
        else:
            # running_mode = "Non-interactive (e.g. 'python myapp.py')"
            application_path = os.path.dirname(app_full_path)
    return Path(application_path)


if __name__ == "__main__":
    typer.run(main)
