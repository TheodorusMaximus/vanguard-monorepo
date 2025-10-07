"""Profile nah using YAPPI"""

from pathlib import Path
import pstats
from pstats import SortKey
import sys
from typing import Optional

import nah.main
import typer
import yappi


def profile_nah(
    mock_gps: Optional[Path] = None, mock_rf: bool = False, mock_rmld: bool = False
) -> None:
    """Profile nah using YAPPI."""
    if mock_gps is not None:
        sys.argv.extend(('--mock-gps', str(mock_gps)))
    if mock_rf:
        sys.argv.append('--mock-rf')
    if mock_rmld:
        sys.argv.append('--mock-rmld')

    yappi.start()
    nah.main.main('yappi_nah_profile')
    yappi.stop()

    with open(Path('logs/yappi_func_stats.txt'), 'w', newline='') as func_file:
        yappi.get_func_stats().print_all(out=func_file)
    yappi.get_thread_stats().print_all()
    with open(Path('logs/yappi_thread_stats.txt'), 'w', newline='') as thread_file:
        yappi.get_thread_stats().print_all(out=thread_file)

    pstats_bin_path = Path('logs/yappi_func_pstats.bin')
    yappi.get_func_stats().save(pstats_bin_path, 'pstat')

    p = pstats.Stats(str(pstats_bin_path))
    p.sort_stats(SortKey.CUMULATIVE)
    with open(pstats_bin_path.with_suffix('.txt'), 'w', encoding='utf-8') as file:
        p = pstats.Stats(str(pstats_bin_path), stream=file)
        p.strip_dirs().sort_stats(SortKey.CUMULATIVE)
        p.print_stats()


if __name__ == '__main__':
    typer.run(profile_nah)
