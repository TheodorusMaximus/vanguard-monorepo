"""Detect the X728 reboot/shutdown requests."""
import subprocess
import time

from RPi import GPIO
from RPi.GPIO import BCM, IN, OUT, HIGH


SHUTDOWN_BUTTON_PIN = 5
BOOT_PIN = 12

MIN_REBOOT_PULSE_S = 0.2
MAX_REBOOT_PULSE_S = 0.6

MAX_REBOOT_PULSE_MS = int(1000 * MAX_REBOOT_PULSE_S)


def main() -> None:
    """Signal successful boot and monitor for shutdown."""
    GPIO.setmode(BCM)
    GPIO.setwarnings(False)
    GPIO.setup(SHUTDOWN_BUTTON_PIN, IN)
    GPIO.setup(BOOT_PIN, OUT, initial=HIGH)

    try:
        while True:
            print(f'Monitoring for rising edge on pin {SHUTDOWN_BUTTON_PIN}.')
            GPIO.wait_for_edge(SHUTDOWN_BUTTON_PIN, GPIO.RISING)
            pulse_start = time.time()
            GPIO.wait_for_edge(SHUTDOWN_BUTTON_PIN, GPIO.FALLING, timeout=MAX_REBOOT_PULSE_MS)
            pulse_duration = time.time() - pulse_start
            print(f'Pulse duration: {pulse_duration}s')
            if pulse_duration >= MAX_REBOOT_PULSE_S:
                print('Shutdown signaled.')
                subprocess.run(['sudo', 'shutdown', 'now'])
                break
            elif pulse_duration >= MIN_REBOOT_PULSE_S:
                print('Reboot signaled.')
                subprocess.run(['sudo', 'reboot'])
                break
    finally:
        GPIO.cleanup()


if __name__ == '__main__':
    main()
