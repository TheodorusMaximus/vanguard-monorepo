"""Swap the Lat/Long columns in the iPad App Deliverable."""

import csv
from pathlib import Path
import shutil
import tkinter
from tkinter import messagebox
from tkinter import ttk
import tkinter.filedialog
from typing import List, Optional

import typer
from typing_extensions import Annotated


INSTRUCTIONS = """\
Select the CSV Deliverable(s) to ensure Latitude
appears before the Longitude column.

(Note: you can also drag the CSV Deliverable(s)
over this program's EXE file.)
"""


def main(
    csv_files: Annotated[Optional[List[Path]], typer.Argument()] = None,
    show_result: Annotated[
        bool, typer.Option(help='Show results for files passed in through the CLI')
    ] = True,
) -> None:
    """Put the Latitude column before Longitude in the app deliverable."""
    if not csv_files:
        root = tkinter.Tk()
        root.title('Lat/Lon Swap')
        frame = ttk.Frame(root, padding=10)
        frame.grid()

        def select_files() -> None:
            """Select CSV Files"""
            files = tkinter.filedialog.Open(
                parent=frame, title='Select CSV(s)...', filetypes=[('CSV', '.csv')], multiple=True
            ).show()
            if not files:
                return
            csv_files = [Path(file) for file in files]
            handle_files(csv_files, show_result=True, parent=frame)

        ttk.Label(frame, text=INSTRUCTIONS).grid(column=0, row=0)
        ttk.Button(frame, text="Select CSV file(s)...", command=select_files).grid(column=0, row=1)
        root.mainloop()
    else:
        handle_files(csv_files, show_result)


def handle_files(csv_files: list[Path], show_result: bool, parent: tkinter.Frame = None) -> None:
    """Swap columns in provided files and show results in message box if show_result."""
    not_swapped: list[Path] = []
    for csv_file in csv_files:
        if not csv_file.exists():
            not_swapped.append((csv_file, FileNotFoundError('File does not exist!')))
            continue
        try:
            handle_file(csv_file)
        except Exception as e:  # pylint: disable=broad-exception-caught
            not_swapped.append((csv_file, e))
    if show_result:
        if not not_swapped:
            messagebox.showinfo(
                'Completed!', 'Columns arranged as Latitude/Longitude.', parent=parent
            )
        else:
            messagebox.showerror(
                f'{len(not_swapped)}/{len(csv_files)} Not Processed',
                '\n *  '.join(
                    [
                        'The following files failed to process:\n',
                        *[f'{path.absolute()}: {error}' for (path, error) in not_swapped],
                    ]
                ),
                parent=parent,
            )


def handle_file(csv_file: Path) -> Optional[str]:
    """Swap columns in provided file. Raises exception on error."""
    output_path = csv_file.with_stem(f'{csv_file.stem} latlon')
    with open(csv_file, 'rt', encoding='utf-8') as input_file:
        reader = csv.DictReader(input_file)
        fields = reader.fieldnames
        if 'Latitude' not in fields:
            raise ValueError('Missing Latitude column')
        if 'Longitude' not in fields:
            raise ValueError('Missing Latitude column')
        lat_index = fields.index('Latitude')
        lon_index = fields.index('Longitude')
        if lat_index < lon_index:
            # Already in order, just copy it over.
            shutil.copyfile(csv_file, output_path)
            return
        if lat_index - lon_index != 1:
            raise ValueError('Longitude and Latidude must be adjacent columns.')
        new_fields = (*fields[:lon_index], 'Latitude', 'Longitude', *fields[lat_index+1:])
        with open(output_path, 'wt', encoding='utf-8', newline='') as output_file:
            writer = csv.DictWriter(output_file, new_fields)
            writer.writeheader()
            for row in reader:
                writer.writerow(row)


if __name__ == '__main__':
    typer.run(main)
