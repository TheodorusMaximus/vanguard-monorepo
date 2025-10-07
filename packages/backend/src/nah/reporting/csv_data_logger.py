"""CSV Data Logger"""
import csv
import io
from typing import Optional

from .data_logger import DataLogger, T


class CSVDataLogger(DataLogger):
    """Log data to a CSV file that will be included in the report.
    
    Each data buffered represents a row in the CSV file.

    filename should end in '.csv.bz2'.
    """
    def __init__(self, filename: str, save_len: int, headers: Optional[T] = None) -> None:
        # Even though the DataLogger has an initial_data field, it is easier to
        # store the data and use this class' buffer_data method than it is to
        # convert the headers to a bytes type in this init dunder.
        super().__init__(filename, save_len)
        self.headers = headers

    def _write_data(self, file: io.IOBase) -> None:
        with io.StringIO() as csv_string_io:
            writer = csv.writer(csv_string_io)
            for data in self.data:
                writer.writerow(data)
            file.write(csv_string_io.getvalue().encode('utf-8'))

    def _initialize_file(self) -> None:
        if self.headers is not None:
            self.buffer_data(self.headers)
