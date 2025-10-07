import argparse
from pathlib import Path
import pstats
from pstats import SortKey


parser = argparse.ArgumentParser(description='Sort stats file Cumulatively and output results. Obtain stats file with "python -m cProfile -o stats script.py"')
parser.add_argument('stats_file', type=Path, help='Output file from cProfile')
parser.add_argument('dump_file', default=None, nargs='?', type=Path, help='Dump the stats to given file.')
args = parser.parse_args()

p = pstats.Stats(str(args.stats_file))
p.strip_dirs().sort_stats(SortKey.CUMULATIVE)

p.print_stats()

if args.dump_file is not None:
    with open(args.dump_file, 'w', encoding='utf-8') as file:
        p = pstats.Stats(str(args.stats_file), stream=file)
        p.strip_dirs().sort_stats(SortKey.CUMULATIVE)
        p.print_stats()
