""" Extend the Python Standard Library RotatingFileHandler to stop logging when
maxBytes has been reached. (Future: Maybe it can just remove itself instead.)
"""
import logging
from logging.handlers import RotatingFileHandler
from os import PathLike
from typing import Union


class MaxFilesizeHandler(RotatingFileHandler):
    """Stop logging when maxBytes has been reached."""
    def __init__(  # pylint: disable=too-many-arguments
            self,
            filename: Union[str, PathLike[str]],
            mode: str = "a",
            maxBytes: int = 0,
            backupCount: int = 0,
            encoding: Union[str, None] = None,
            delay: bool = False,
            errors: Union[str, None] = None) -> None:
        super().__init__(filename, mode, maxBytes, backupCount, encoding, delay, errors)
        self._max_size_error_logged = False

    def emit(self, record):
        """
        Emit a record until the limit has been exceeded.
        
        Essentially a copy-pasta of the BaseRotatingHandler.emit method without
        the doRollover method call.
        """
        if not self._max_size_error_logged:
            try:
                if self.shouldRollover(record):
                    self._max_size_error_logged = True
                    max_size_record = logging.LogRecord(
                        name='MASTER_LOGGER',
                        level=logging.WARNING,
                        pathname=__file__,
                        lineno=42,
                        msg='Maximum logging file size reached. Logging is being stopped.',
                        args=None,
                        exc_info=None)
                    logging.FileHandler.emit(self, max_size_record)
                else:
                    logging.FileHandler.emit(self, record)
            except Exception:  # pylint: disable=broad-exception-caught
                self.handleError(record)
