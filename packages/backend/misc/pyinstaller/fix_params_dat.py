"""Adapter for building the RMLD Calibrate params_dat command with pyInstaller."""
from pathlib import Path

import typer

from nah.common import init_global_config
import nah.rmld.calibrate as rmld_cal

# Originally I was trying to get this to work with a callback, to keep it
# identical to the original program with the exception of not needing to call
# out the params_dat command on the command line. However, I cannot get this to
# work without jumping through some hoops first, such as creating a new callback
# with the same arguments as `setup` and have `invoke_without_command=True`. It
# then occurred to me that the setup function only sets up the logs and I don't
# need logging for this particular purpose. However, the params_dat() still
# tries to print out the log location, so a DummyPath object needed to be stored
# to `rmld_cal.LOG_PATH` instead.
#app = typer.Typer(callback=rmld_cal.setup, invoke_without_command=True)
app = typer.Typer()


class DummyPath:  # pylint: disable=too-few-public-methods
    """Adapter for Path with absolute method."""

    def absolute(self) -> None:
        """Adapter for Path."""


@app.command()
def main(keep_config: bool = False) -> None:
    """Generate a new params.dat file using the first RMLD device found."""
    init_global_config()
    rmld_cal.LOG_PATH = DummyPath()
    rmld_cal.params_dat()
    if not keep_config:
        Path('config.json').unlink()


if __name__ == '__main__':
    app()
