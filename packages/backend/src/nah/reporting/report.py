"""Classes and methods relating to outputting logs and report files."""
import logging
from pathlib import Path
from threading import RLock
import time
from typing import Optional
from zipfile import ZipFile, ZIP_DEFLATED

from .. import common as nah_common

from .data_logger import DataLogger
from .log_manager import LogManager


logger = logging.getLogger(__name__)


class Report:
    """
    Keep track of data and files for reporting.

    Even though this class doesn't prevent it, there should only be one instance.
    """
    def __init__(self, log_manager: LogManager) -> None:
        self.rlock = RLock()

        self.log_manager = log_manager

        self.folder_path: Path = None

        self.data_loggers: list[DataLogger] = []

        with nah_common.config:
            history = nah_common.config.get_and_ensure('report_history', [])
            max_history = nah_common.config.get_and_ensure('max_report_history', 100)
            self.next_report_id = nah_common.config.get_and_ensure('next_report_id', 0)

        if not isinstance(history, list):
            raise ValueError('report_history config must be a list of strings')
        if not isinstance(max_history, int) or max_history <= 1:
            raise ValueError('max_report_history must be an int larger than 1.')
        if not isinstance(self.next_report_id, int):
            raise ValueError('next_report_id must be an int.')

        reports_folder = Path('reports')
        reports_folder.mkdir(exist_ok=True)
        self.reports_folder = reports_folder

        # FUTURE: We could remove items from the history that are empty.
        # FUTURE: We could get much more involved here regarding space in MB allowed at start-up.

        # Clean up folders that aren't supposed to be here.
        for file in reports_folder.iterdir():
            if str(file) not in history and file.is_dir():
                self.remove_tree(file)
        # Ensure that max_history count is kept. Remove oldest paths if necessary.
        for tree in history[:-max_history]:
            try:
                self.remove_tree(Path(tree))
            except FileNotFoundError:
                logger.warning('Trying to remove non-existent history path: %s', tree)
        del history[:-max_history]

        nah_common.config['report_history'] = history

        self.start()

    def start(self) -> None:
        """Start building a new report."""
        with self.rlock:
            history = nah_common.config['report_history']

            # Create new report directory
            self.folder_name = time.strftime(
                f'report {self.next_report_id} %Y-%m-%d %H-%M-%S')
            self.next_report_id += 1
            self.folder_path = self.reports_folder / self.folder_name

            self.folder_path.mkdir(parents=True, exist_ok=False)
            history.append(str(self.folder_path))

            for data_logger in self.data_loggers:
                # Setting the new folder also flushes the buffer.
                data_logger.set_folder(self.folder_path)

            # Clear out oldest directory if we've exceeded the max
            if len(history) > nah_common.config['max_report_history']:
                # Clear out the oldest (first) entry.
                path_to_clear = Path(history[0])
                try:
                    self.remove_tree(path_to_clear)
                except FileNotFoundError:
                    logger.warning('Trying to remove non-existent history path: %s', path_to_clear)
                del history[0]

            with nah_common.config:
                nah_common.config['report_history'] = history
                nah_common.config['next_report_id'] = self.next_report_id

            logger.info('Started new log set: %s', self.folder_name)

    def register_data_logger(self, data_logger: DataLogger, name: str) -> None:
        """Register the data logger to be managed by Report."""
        with self.rlock:
            if data_logger not in self.data_loggers:
                self.data_loggers.append(data_logger)
                if self.folder_path is not None:
                    data_logger.set_folder(self.folder_path)
                logger.info('Data logger %s registered.', name)
            else:
                logger.warning('Data logger %s already registered.', name)

    def generate(self, start_new_report=True, package_path:Optional[Path]=None) -> None:
        """
        Finalize session data, and optionally package it and/or start a new session.

        start_new_report True will start logging in the next kmz. Leaving it as
        False can be used for periodic back-ups of the data.

        package_path: If provided, it will create a zip file with kmz files
        (including previous files up to max_report_history) and store with the
        given name.
        """
        with self.rlock:
            for data_logger in self.data_loggers:
                data_logger.flush_data()

            if package_path is not None:
                with ZipFile(package_path, 'w', ZIP_DEFLATED, compresslevel=5) as report_zip:
                    for folder_str in nah_common.config['report_history']:
                        folder_path = Path(folder_str)
                        for kmz_file in folder_path.glob('*.kmz'):
                            report_zip.write(kmz_file, folder_path.name + '/' + kmz_file.name)
                        for bz2_file in folder_path.glob('*.bz2'):
                            report_zip.write(bz2_file, folder_path.name + '/' + bz2_file.name)
                    for log in self.log_manager.iter_log_paths():
                        report_zip.write(log, Path('logs') / log.name)
                    logger.info('Report package generated at: %s', package_path)

            if start_new_report:
                self.start()

    def delete_report_data(self) -> None:
        """Delete all reports from the pod. Automatically start a new report."""
        with self.rlock:
            logger.info('Deleting report data.')
            # TODO: The last folder in the history can't be deleted before
            #       self.start() or the loggers will error when they flush.
            #self.remove_dir_contents(self.reports_folder)
            history = nah_common.config['report_history']
            folder_to_keep = Path(history[-1])
            for file in self.reports_folder.iterdir():
                if file.absolute() == folder_to_keep.absolute():
                    continue
                if file.is_dir():
                    Report.remove_tree(file)
                else:
                    file.unlink()
            self.next_report_id = 0
            with nah_common.config:
                nah_common.config['report_history'] = []
                nah_common.config['next_report_id'] = self.next_report_id
            self.start()
            Report.remove_tree(folder_to_keep)

    @staticmethod
    def remove_dir_contents(dir_: Path) -> None:
        """Remove all sub-files and -directories from given dir_."""
        for file in dir_.iterdir():
            if file.is_dir():
                Report.remove_tree(file)
            else:
                file.unlink()

    @staticmethod
    def remove_tree(tree: Path) -> None:
        """Remove a directory tree and all sub-files and -directories."""
        Report.remove_dir_contents(tree)
        tree.rmdir()
