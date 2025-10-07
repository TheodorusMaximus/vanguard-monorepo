from pathlib import Path
import time
from typing import Optional

from .. import common as nah_common

# Note: this class is set up and used before logging is set up.


class LogManager:
    """Keep track of the last n logs in the config and which one is currently used.

    Even though this class doesn't prevent it, there should only be one instance.
    """
    def __init__(self) -> None:
        with nah_common.config:
            self.history = nah_common.config.get_and_ensure('log_history', [])
            self.max_history = nah_common.config.get_and_ensure('max_log_history', 100)
            self.next_log_id = nah_common.config.get_and_ensure('next_log_id', 0)

        if not isinstance(self.history, list):
            raise ValueError('log_history config must be a list of strings')
        if not isinstance(self.max_history, int) or self.max_history <= 1:
            raise ValueError('max_log_history must be an int larger than 1.')
        if not isinstance(self.next_log_id, int):
            raise ValueError('next_log_id must be an int.')

        logs_folder = Path('logs')
        logs_folder.mkdir(exist_ok=True)
        self.logs_folder = logs_folder

        # Clean up folders that aren't supposed to be here.
        for file in logs_folder.iterdir():
            if str(file) not in self.history:
                file.unlink()
        # Ensure that self.max_history count is kept. Remove oldest paths if necessary.
        for file in self.history[:-self.max_history]:
            Path(file).unlink(missing_ok=True)
        del self.history[:-self.max_history]

        nah_common.config['log_history'] = self.history

        self.user_location = False
        self.session_log = None

    def start(self, log_path:Optional[Path]=None) -> Path:
        """Start a new log file where specified (in log_path) or automatically."""
        # logger should not be used here because it is initialized before
        # logging has been set up.
        if log_path is None:
            self.session_log = self.logs_folder / time.strftime(
                f'log_{self.next_log_id}_%Y%m%d_%H%M%S.txt')
            self.next_log_id += 1

            self.history.append(str(self.session_log))
            for file_path in self.history[:-self.max_history]:
                Path(file_path).unlink(missing_ok=True)
            del self.history[:-self.max_history]

            with nah_common.config:
                nah_common.config['log_history'] = self.history
                nah_common.config['next_log_id'] = self.next_log_id
        else:
            self.user_location = True
            self.session_log = Path(log_path)

        return self.session_log

    def iter_log_paths(self):
        """Iterate through the valid log paths in the config file."""
        for log_path in self.history:
            log = Path(log_path)
            if log.exists():
                yield log
