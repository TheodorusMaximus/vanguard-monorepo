"""X728 go beep-beep!"""
import time

from RPi import GPIO
from RPi.GPIO import BCM, OUT, HIGH, LOW


BUZZER_PIN = 20


def main() -> None:
    """Do a quick beep-beep on the X728 buzzer, then exit."""
    GPIO.setmode(BCM)
    GPIO.setup(BUZZER_PIN, OUT, initial=0)

    GPIO.output(BUZZER_PIN, HIGH)
    time.sleep(0.05)
    GPIO.output(BUZZER_PIN, LOW)

    time.sleep(0.05)

    GPIO.output(BUZZER_PIN, HIGH)
    time.sleep(0.05)
    GPIO.output(BUZZER_PIN, LOW)

    GPIO.cleanup()


if __name__ == '__main__':
    main()
