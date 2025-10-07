"""Wait for the shutdown signal"""
import subprocess
import time

import RPi.GPIO as GPIO

SHUTDOWN_PIN = 18


def main() -> None:
    """Wait for shutdown signal and shut system down."""
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(SHUTDOWN_PIN, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)
    try:
        print('Monitoring for shutdown signal.')
        wait_for_shutdown_signal()
    except Exception as exc:
        print(f'Shutdown Monitor Error: {exc!r}')
    else:
        print('Shutting down!')
        try:
            subprocess.run(['sudo', 'poweroff'], check=True)
        except subprocess.CalledProcessError:
            print('Shutdown command attempted and failed.')
    finally:
        GPIO.cleanup()


def wait_for_shutdown_signal() -> None:
    """Monitor the UPS's STA pin for a 20ms pulse."""
    while True:
        GPIO.wait_for_edge(SHUTDOWN_PIN, GPIO.RISING)
        start = time.time()
        time.sleep(0.001)
        while GPIO.input(SHUTDOWN_PIN) == GPIO.HIGH:
            time.sleep(0.001)

        end = time.time()
        pulse_duration_ms = 1000 * (end - start)
        print(f'{pulse_duration_ms = }')

        if 15 < pulse_duration_ms < 25:
            break


if __name__ == "__main__":
    main()
