import time
from typing import Optional

import serial
import typer

from .message import Commands
from .rf_struct import build_message


def print_morse_code(serial_port:serial.Serial, morse_code:str) -> None:
    """Print morse_code as laser flashes repeatedly.

    morse_code should only consist of characters in ".-/ ", otherwise the timing
    will be affected.

    Use the translator at: https://morsecode.world/international/translator.html
    """
    aiming_laser_on = build_message(Commands.AIMING_LASER, [1], 0x00)
    aiming_laser_off = build_message(Commands.AIMING_LASER, [0], 0x00)
    time_unit = 0.1
    try:
        while True:
            for word_idx, word in enumerate(morse_code.split('/')):
                if word_idx != 0:
                    time.sleep(7*time_unit)
                for letter_idx, letter in enumerate(word.split()):
                    if letter_idx != 0:
                        time.sleep(3*time_unit)
                    for tick_idx, tick in enumerate(letter):
                        if tick_idx != 0:
                            time.sleep(time_unit)
                        if tick == '.':
                            serial_port.write(aiming_laser_on)
                            serial_port.flush()
                            time.sleep(time_unit)
                            serial_port.write(aiming_laser_off)
                        if tick == '-':
                            serial_port.write(aiming_laser_on)
                            serial_port.flush()
                            time.sleep(3*time_unit)
                            serial_port.write(aiming_laser_off)
                        serial_port.flush()
            print('restarting in 4...')
            time.sleep(4)
    except KeyboardInterrupt:
        pass
    finally:
        serial_port.write(aiming_laser_off)


def main(port: str, baud: int = 9600, morse_code: Optional[str] = None) -> None:
    if morse_code is None:
        morse_code = '.... . -.-- / .--- .- -- . ...'  # Hey James
    serial_port = serial.Serial(port, baud)
    print_morse_code(serial_port, morse_code)


if __name__ == '__main__':
    typer.run(main)
