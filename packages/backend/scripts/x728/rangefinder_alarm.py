"""Alarm when rangefinder path is crossed."""

# pylint: disable=global-statement,invalid-name
import logging
from pathlib import Path
import time

# See this page for a handy reference on RPi.GPIO input functions (8 Jan '25).
# https://sourceforge.net/p/raspberry-gpio-python/wiki/Inputs/
from RPi import GPIO
from RPi.GPIO import BCM, OUT, IN, HIGH, LOW

from nah.common import init_global_config
from nah.devices import DeviceThread
from nah.echo_server import MockEchoServer
from nah.rangefinder import Rangefinder, Responses
from nah import reporting


logger = logging.getLogger(__name__)

BLOCKED_TIMEOUT_S = 0.5

# Outputs
BUZZER_PIN = 20
ARMED_LED = 23  # A 120 Ohm resistor should be used in series to ground for 15mA current.

# Inputs
ARM_PIN = 22
TOGGLE_AIMING_LASER_PIN = 27

# Globals
aiming_laser_commanded_on = False
system_ready = False
system_armed = False


def main() -> None:
    """Blocked Line-Of-Sight Alarm."""
    init_global_config()
    LOG_FORMAT = '%(asctime)s,%(levelname)s,%(message)s'
    log_path = Path('rangefinder_alarm.txt')
    logging.basicConfig(filename=log_path, format=LOG_FORMAT, level=logging.DEBUG)
    print(f'Logging to: {log_path.absolute()}')

    log_manager = reporting.LogManager()
    log_manager.start(log_path)

    report = reporting.Report(log_manager)

    try:
        device_thread, rangefinder = setup_rangefinder(report)
        gpio_setup()
        run(rangefinder)
    except KeyboardInterrupt:
        print('Exiting...')
    except Exception:  # pylint: disable=broad-exception-caught
        logger.exception('Uncaught Exception')
    finally:
        GPIO.cleanup()
        try:
            device_thread.stop()
        except NameError:
            pass


def setup_rangefinder(report) -> tuple[DeviceThread, Rangefinder]:
    """Set up and start the rangefinder thread."""
    rangefinder = Rangefinder(report, MockEchoServer())
    device_thread = DeviceThread(rangefinder, 0.1, name='Rangefinder')
    device_thread.start()
    return (device_thread, rangefinder)


def gpio_setup() -> None:
    """Set up the GPIO and its callbacks."""
    GPIO.setmode(BCM)

    GPIO.setup(BUZZER_PIN, OUT, initial=LOW)
    GPIO.setup(ARMED_LED, OUT, initial=LOW)
    GPIO.setup(ARM_PIN, IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(TOGGLE_AIMING_LASER_PIN, IN, pull_up_down=GPIO.PUD_UP)

    GPIO.add_event_detect(ARM_PIN, GPIO.FALLING, callback=on_arm, bouncetime=200)
    GPIO.add_event_detect(
        TOGGLE_AIMING_LASER_PIN, GPIO.FALLING, callback=on_aiming_laser, bouncetime=200
    )


def run(rangefinder: Rangefinder) -> None:
    """The program execution stays in this function while it is running."""
    global system_ready

    print('Connecting to Rangefinder...')
    rangefinder.wait_until_ready(30)
    print('Connected!')

    rangefinder.start_periodic_messages()
    aiming_laser_on = False
    buzzer_on = False
    target_distance = 0
    last_timestamp = float('infinity')

    while True:
        messages = rangefinder.get_general_messages()
        distances = rangefinder.get_periodic_messages()
        distance = None
        # CONTINUOUS_MEAS_FAILURE takes precedence over a periodic measurement.
        for _timestamp, message in messages:
            if message.command == Responses.CONTINUOUS_MEAS_FAILURE:
                distance = 0
        if distance is None and distances:
            last_timestamp, message = distances[-1]
            distance = message.distance_m
        if distance is None and time.time() > last_timestamp + BLOCKED_TIMEOUT_S:
            # If there hasn't been a message in BLOCKED_TIMEOUT_S seconds,
            # consider the sensor path blocked.
            distance = 0
        if distance is not None:
            if system_armed:
                if abs(target_distance - distance) > 1.5:
                    if not buzzer_on:
                        GPIO.output(BUZZER_PIN, HIGH)
                        buzzer_on = True
                else:
                    if buzzer_on:
                        GPIO.output(BUZZER_PIN, LOW)
                        buzzer_on = False
            elif distance:
                target_distance = distance
                system_ready = True
            else:
                system_ready = False
        if aiming_laser_commanded_on and not aiming_laser_on:
            rangefinder.aiming_laser_on(True)
            aiming_laser_on = True
        elif not aiming_laser_commanded_on and aiming_laser_on:
            rangefinder.aiming_laser_on(False)
            aiming_laser_on = False
        time.sleep(0.05)


def on_arm(_channel) -> None:
    """Arm button pressed."""
    if not system_ready:
        return
    global system_armed
    system_armed = not system_armed
    GPIO.output(ARMED_LED, HIGH if system_armed else LOW)


def on_aiming_laser(_channel) -> None:
    """Aiming Laser Toggle button pressed."""
    global aiming_laser_commanded_on
    aiming_laser_commanded_on = not aiming_laser_commanded_on


if __name__ == '__main__':
    main()
