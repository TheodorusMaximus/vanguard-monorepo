"""Parse log file and output csv file with timestamps and endpoints.

Log file will have lines in the format:
    192.168.4.133 - - [17/Mar/2025 14:15:51] "GET /sensors HTTP/1.1" 200 473
    192.168.4.133 - - [17/Mar/2025 14:15:51] "GET /camera.jpg?ts=1234.0 HTTP/1.1" 200 473

Use the following command structure to redirect the necessary output to a log:
    python -u -m nah 2>&1 | tee -i output_nah.txt

The -u python option prevents output to tee from buffering. The messages we're
interested in are normally printed to stderr; `2>&1` redirects it to stdout. The
-i tee option passes the Ctrl-C (sigint) signal to the python program.

The same can be done with mjpeg_webserver.
"""
import csv
from datetime import datetime
from pathlib import Path
import re

import typer


def parse_datetime_and_endpoint(log_string):
    """Extract datetime and endpoint from webserver response:
    192.168.4.133 - - [17/Mar/2025 14:15:51] "GET /sensors HTTP/1.1" 200 473
    192.168.4.133 - - [17/Mar/2025 14:15:51] "GET /camera.jpg?ts=1234.0 HTTP/1.1" 200 473

    Raises ValueError if datetime and endpoint are not in the input string.
    """
    # Regular expression to extract the datetime and endpoint, ignoring any params
    pattern = r'\[([\w:/ \d]+)\]\s"GET\s(.*?)(\?.+)?\sHTTP'
    match = re.search(pattern, log_string)

    if not match:
        raise ValueError("Input string format does not match the expected pattern.")

    # Extract the datetime and endpoint
    datetime_str = match.group(1)
    endpoint = match.group(2)

    # Convert the datetime string to a datetime object
    parsed_datetime = datetime.strptime(datetime_str, '%d/%b/%Y %H:%M:%S')

    return parsed_datetime, endpoint


def main(file_path: Path):
    """Parse log file and output csv file with timestamps and endpoints."""
    try:
        # Ensure the file exists
        if not file_path.exists():
            raise FileNotFoundError(f"The file {file_path} does not exist.")

        # Open the input file and output CSV file
        with file_path.open('r') as infile:
            # Parse each line in the input file
            endpoint_datetimes: dict[str, list[datetime]] = {}
            for line in infile:
                try:
                    parsed_datetime, endpoint = parse_datetime_and_endpoint(line)
                except ValueError:
                    continue
                try:
                    endpoint_datetimes[endpoint].append(parsed_datetime)
                except KeyError:
                    print('New Endpoint found:', endpoint)
                    endpoint_datetimes[endpoint] = [parsed_datetime]

        for endpoint, parsed_datetimes in endpoint_datetimes.items():
            offsets: list[tuple[datetime, float]] = []
            prev: datetime = None
            for parsed_datetime in parsed_datetimes:
                try:
                    diff = (parsed_datetime - prev).total_seconds()
                except TypeError:
                    diff = 0.0
                prev = parsed_datetime
                offsets.append((parsed_datetime, diff))
            offsets.sort(key=lambda x: x[1], reverse=True)

            # Set the output CSV file path
            sanitized_endpoint = endpoint.replace('/', '_')
            output_csv_path = file_path.with_name(f'{file_path.stem}_{sanitized_endpoint}.csv')

            with output_csv_path.open('w', newline='') as outfile:
                csv_writer = csv.writer(outfile)

                # Write header row to the CSV file
                csv_writer.writerow(['Datetime', 'offset_from_prev'])

                for parsed_datetime, offset in offsets:
                    # Write the parsed data to the CSV file
                    csv_writer.writerow([parsed_datetime, offset])

            print(f"Output written to: {output_csv_path.absolute()}")

    except Exception as e:  # pylint: disable=broad-exception-caught
        print(f"Error: {e}")


if __name__ == "__main__":
    typer.run(main)
