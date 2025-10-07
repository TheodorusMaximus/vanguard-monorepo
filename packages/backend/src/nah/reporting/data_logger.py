"""Create a class that handles data logged in a report."""
import abc
import bz2
from io import IOBase
import logging
from pathlib import Path
from threading import RLock
from typing import Optional, TypeVar


logger = logging.getLogger(__name__)


T = TypeVar('T')


class DataLogger(abc.ABC):
    """Log data to a file that will be included in the report.
    
    Args:
        filename (str): should end in '.bz2'.
        save_len (int): Number of items to buffer before flushing it.
        initial_data (Optional[bytes]): Initial data to buffer when creating the file.
    """
    def __init__(self, filename: str, save_len: int, initial_data: Optional[bytes] = None) -> None:
        if save_len <= 0:
            raise ValueError(f'save_len must be a positive integer (not {save_len!r})')

        self.folder_path: Optional[Path] = None
        self.path: Optional[Path] = None

        if not filename.endswith('.bz2'):
            logger.warning("Data logger doesn't end in '.bz2': %s", filename)
        self.filename = filename

        self.data: list[T] = []
        self.save_len: int = save_len

        if not isinstance(initial_data, (bytes, type(None))):
            raise ValueError(
                f'initial_data must be an instance of `bytes` (not {type(initial_data)!r})')
        self.initial_data = initial_data
        self._initialized = False

        self.rlock: RLock = RLock()

    def set_folder(self, folder_path: Path) -> None:
        """Set the folder path that the log will reside in.
        
        Flush existing buffer if folder has previously been set and then
        set flag to initialize the file.
        """
        with self.rlock:
            if self.path is not None:
                self.flush_data()
            self.folder_path = folder_path
            self.path = folder_path / self.filename
            self._initialized = False

    def buffer_data(self, data: T):
        """Add a single set of data to the buffer.

        Also initialize the file if needed and flush the data if it exceeds a
        specified amount.
        """
        with self.rlock:
            if not self._initialized:
                self._initialized = True
                self._initialize_file()

            self.data.append(data)

            if len(self.data) > self.save_len:
                self.flush_data()

    def flush_data(self) -> None:
        """Flush buffered data to file."""
        with self.rlock:
            if not self.data:
                return
            if self.path is None:
                raise RuntimeError('Unable to flush data, set_folder has not been called!')
            with bz2.BZ2File(self.path, 'a', compresslevel=5) as file:
                self._write_data(file)
            self.data.clear()

    def _write_data(self, file: IOBase) -> None:
        """Write buffered data in self.data to file.

        Buffer will be cleared after returning from this method.
        """
        for data in self.data:
            file.write(data)

    def _initialize_file(self) -> None:
        """Perform any additional steps when the file is created."""
        if self.initial_data is not None:
            self.buffer_data(self.initial_data)
