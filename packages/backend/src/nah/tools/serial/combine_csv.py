r"""Combine rows of the CSVs generated from recorder.py.

When using split_lines == True, split lines according to Universal Newlines (any
combination of '\n', '\r', '\r\n'). There are two things to be aware of:

- Timestamps will be assigned based on the _latest_ data received.
- If the data uses '\r\n' newlines, the '\r' and '\n' may appear on two separate
  lines if they were received across two messages.
"""

# NOTE: Timestamps assignment when split_lines==True was chosen arbitrarily,
# based on how the code ran. I originally intended it to work the other way
# around.

# NOTE: I am aware of how horrific this code is! It just probably isn't worth my
# time to rewrite it. However, if I did, I would probably remove the split_lines
# option (as I never use it, and its output is kind of hideous anyways!), and
# change how timestamped data is buffered (which makes the main loop really
# confusing).

from ast import literal_eval
from dataclasses import dataclass
import csv
import heapq
from pathlib import Path
from typing import Optional

import typer
from typing_extensions import Annotated


@dataclass
class RemainingData:
    """Remaining data that could be combined with new data if within the split_interval."""

    timestamp: float = 0.0
    data: bytes = b''


# This global is incremented everytime a value is pushed to a heapq priority
# queue. It serves as a tie-breaker for items that have the same timestamp to
# maintain order.
PUSH_COUNTER = 0


def main(
    csv_file: Path,
    output_path: Annotated[
        Optional[Path],
        typer.Argument(
            help=(
                'Specify file to write output to.'
                ' Defaults to appending "_edited" to the filename stem.'
            )
        ),
    ] = None,
    split_interval: Annotated[
        float,
        typer.Argument(help='Combine data that occurs within <split_interval> seconds'),
    ] = 0.07,  # 80 characters at 9600 baud takes approx. 0.067 seconds.
    split_lines: bool = True,
) -> None:
    """Combine rows of a CSV generated from recorder.py."""
    if output_path is None:
        output_path = csv_file.with_name(f'{csv_file.stem}_edited{"".join(csv_file.suffixes)}')
    if not csv_file.exists():
        raise ValueError(f'Input CSV file "{csv_file}" does not exist!')

    with (
        open(csv_file, 'r', encoding='utf-8', newline='') as input_file,
        open(output_path, 'w', encoding='utf-8', newline='') as output_file,
    ):
        reader = csv.reader(input_file)
        writer = csv.writer(output_file)
        writer.writerow(next(reader))

        pending_items = []
        remaining_data = {
            'Received': RemainingData(),
            'Sent': RemainingData(),
        }

        for direction, timestamp, data in reader:
            timestamp = float(timestamp)
            data: bytes = literal_eval(data)

            # do a quick check on remaining data in the other direction to see
            # if it's stale.
            other_direction = 'Sent' if direction == 'Received' else 'Received'
            if (
                remaining_data[other_direction].data
                and remaining_data[other_direction].timestamp + split_interval < timestamp
            ):
                push(
                    pending_items,
                    other_direction,
                    remaining_data[other_direction].timestamp,
                    repr(remaining_data[other_direction].data),
                )
                remaining_data[other_direction].data = b''
                remaining_data[other_direction].timestamp = 0.0

            if split_lines:
                lines = data.splitlines(keepends=True)
                # Preserve the Universal Newlines Check by calculating it this way.
                end_with_newline = lines[-1] != data.splitlines()[-1]

            # Prioritize handling remaining data
            if remaining_data[direction].data:
                if timestamp < remaining_data[direction].timestamp + split_interval:
                    if split_lines:
                        if len(lines) > 1:
                            push(
                                pending_items,
                                direction,
                                remaining_data[direction].timestamp,
                                repr(remaining_data[direction].data + lines.pop(0)),
                            )
                        else:
                            lines = [remaining_data[direction].data + lines.pop(0)]
                    else:
                        data = remaining_data[direction].data + data
                        timestamp = remaining_data[direction].timestamp
                else:
                    push(
                        pending_items,
                        direction,
                        remaining_data[direction].timestamp,
                        repr(remaining_data[direction].data),
                    )
                remaining_data[direction].data = b''
                remaining_data[direction].timestamp = 0.0

            if split_lines:
                if lines:
                    for line in lines[:-1]:
                        push(pending_items, direction, timestamp, repr(line))
                    if end_with_newline:
                        push(pending_items, direction, timestamp, repr(lines[-1]))
                        data = b''
                    else:
                        data = lines[-1]
                else:
                    data = b''

            remaining_data[direction].timestamp = timestamp
            remaining_data[direction].data = data
            dump(writer, pending_items, timestamp, split_interval)

        for direction, data_object in remaining_data.items():
            if data_object.data:
                push(pending_items, direction, data_object.timestamp, repr(data_object.data))

        dump(writer, pending_items, float('inf'), split_interval)


def push(priority_queue: list, direction: str, timestamp: float, data: str) -> None:
    """Add entry to the priority queue."""
    global PUSH_COUNTER  # pylint: disable=global-statement
    PUSH_COUNTER += 1
    heapq.heappush(priority_queue, (timestamp, PUSH_COUNTER, (direction, timestamp, data)))


def dump(writer: csv.writer, priority_queue: list, timestamp: float, split_interval: float) -> None:
    """Write old entries to the CSV file."""
    while priority_queue and priority_queue[0][0] < timestamp - split_interval:
        (_timestamp, _push_count, entry) = heapq.heappop(priority_queue)
        writer.writerow(entry)


if __name__ == '__main__':
    typer.run(main)
