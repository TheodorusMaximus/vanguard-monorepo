"""A small utility to list the PySerial ListPortInfo attributes of each serial port.

(Note: the command-line utility `pyserial-ports --verbose` may give you all the
info that you would like.)

-- Author: Nick Gunderson
-- Year: 2022-2024
"""
import argparse
from serial.tools import list_ports


def print_port_info() -> None:
    '''Print Serial (COM) Ports'''
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--include-dunders',
        '-d',
        action='store_true',
        help='Show the output of the dunder methods.',
        )
    args = parser.parse_args()

    for port in list_ports.comports():
        print(port)
        for name in dir(port):
            if not args.include_dunders and name.startswith('__') and name.endswith('__'):
                continue
            value = getattr(port, name)
            try:
                print(f'    {name}(): {value()}')
            except TypeError:
                print(f'    {name}: {value}')


if __name__ == '__main__':
    print_port_info()
