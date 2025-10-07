"""Functions to consistenty and accurately calibrate the RMLD."""

import contextlib
import logging
import math
from pathlib import Path
import re
import sys
import time
from typing import Any, Generator, Optional

from maverage import Simple as SimpleMovingAverage
from tqdm import tqdm
import typer
from typing_extensions import Annotated

from ..common import init_global_config
from ..devices import DeviceThread

from .device import RMLDDevice
from .device import SELF_TEST_PASSED, SELF_TEST_FAILED
from .common import PeriodicMessage

logger = logging.getLogger(__name__)
app = typer.Typer()


LOG_STREAM_FORMAT = '%(levelname)s: %(message)s'
LOG_FILE_FORMAT = '%(asctime)s,%(levelname)s,%(lineno)d,%(message)s'
LOG_PATH = None

MIN_OP_TEMP = 20.0
MAX_OP_TEMP = 40.0

MIN_DC_CURR = 110.0
MAX_DC_CURR = 130.0

MIN_MOD_DEPTH = 10.0
MAX_MOD_DEPTH = 30.0

DISTANCE_FROM_CENTER = 1.5
SAMPLES_PER_AVERAGE = 15

TOLERANCE = 0.3  # How close the parameter needs to be to start collecting data.
TOLERANCE_TIMEOUT = 3.0  # Maximum time to wait for signal to be within TOLERANCE.

GRAPH_CHAR_WIDTH = 50

BACKUP_PARAMS = [
    (4, 'PARAM_SCALE'),
    (10, 'PARAM_F2_I_CORR'),
    (11, 'PARAM_F2_Q_CORR'),
    (68, 'PARAM_REG_F1_MIN'),
    (69, 'PARAM_REG_F2_MIN'),
    (71, 'PARAM_TEC_DEF'),
    (75, 'PARAM_LASER_DEF'),
    (79, 'PARAM_MOD_DEF'),
]


@contextlib.contextmanager
def get_rmld_device(ensure_params: bool = True, **kwargs) -> Generator[RMLDDevice, None, None]:
    """Provide an easy way to get the RMLD Device and notify users of status for
    all commands via logging.

    If no device is returned, the program will quit (sys.exit called).

    Args:
        ensure_params (bool): Sets RMLD temperature, current, modulation
            according to params.
    """
    timeout = 10
    rmld_device = RMLDDevice(**kwargs)
    thread = DeviceThread(rmld_device, period=0.2, name='RMLD')
    thread.start()
    try:
        tqdm.write('Connecting to RMLD...')
        rmld_device.wait_until_ready(timeout=timeout)
    except TimeoutError:
        logger.error('RMLD failed to connect within %ds.', timeout)
        sys.exit(1)
    else:
        tqdm.write('Connected!')
        try:
            if ensure_params:
                ensure_temp_current_mod_params(rmld_device)
            yield rmld_device
        except KeyboardInterrupt:
            logger.error('User terminated sequence. Restoring temp/curr/mod.')
            if ensure_params:
                ensure_temp_current_mod_params(rmld_device)
        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.exception('Uncaught exception: %s', e)
            logger.error('Failed with error: %r', e)
    finally:
        thread.stop()
        tqdm.write('')
        tqdm.write(f'Log saved to: {LOG_PATH.absolute()}')


def ensure_temp_current_mod_params(rmld_device: RMLDDevice) -> None:
    """Ensure that the Temp, Current, and Mod params match what's in NVRAM."""
    # TODO: use the following context manager when the RuntimeError is removed.
    # with rmld_device.periodic_messages_disabled():
    rmld_device.stop_periodic_messages()
    temp_ = rmld_device.get_parameter(71, 'PARAM_TEC_DEF')
    rmld_device.laser_op_temp = temp_
    current_ = rmld_device.get_parameter(75, 'PARAM_LASER_DEF')
    rmld_device.laser_op_current = current_
    mod_ = rmld_device.get_parameter(79, 'PARAM_MOD_DEF')
    rmld_device.laser_mod_depth = mod_


@app.command()
def test() -> None:
    """Test the connection to the RMLD. Get Various Details about it."""
    logger.info('RMLD Connection Test.')
    with get_rmld_device(ensure_params=False) as rmld_device:
        print_and_log_info(f'Serial Device: {rmld_device.serial_device_info.device}')
        print_and_log_info(f'Current Op Temp: {rmld_device.laser_op_temp:0.02f}')
        print_and_log_info(f'Current Op Current: {rmld_device.laser_op_current:0.02f}')
        print_and_log_info(f'Current Mod Depth: {rmld_device.laser_mod_depth:0.02f}')

        print_and_log_info(f'RMLD Time: {rmld_device.time}')

        print_and_log_info('Getting 1 second of periodic messages...')
        with rmld_device.periodic_messages_enabled():
            rmld_device.periodic_messages_ready.wait(2)
            rmld_device.clear_periodic_messages()
            end_time = time.time() + 1
            while time.time() < end_time:
                for _timestamp, message in rmld_device.get_periodic_messages():
                    print_and_log_info(
                        f'TS:{message.time:0.2f}'
                        f'  PPM-M:{message.ppmm:0.1f}  F1:{message.f1_mag:0.2f}'
                        f'  Faults:{message.sys_faults:0X}'
                    )
                rmld_device.periodic_messages_ready.wait(2)

        print_and_log_info(f'Periodic Message time offset: {rmld_device.timestamp_offset}')
        for _ in range(2):
            time_command_offset = rmld_device.find_offset_with_time_command()
            print_and_log_info(f'Time command offset: {time_command_offset:0.3f}')
            print_and_log_info(
                f'Offset difference: {rmld_device.timestamp_offset - time_command_offset}'
            )

        print_and_log_info('Version Info:')
        versions = rmld_device.version_info()
        for version in versions:
            print_and_log_info(f'  - {version}')

        print_and_log_info('Help Menu:')
        help_items = rmld_device.get_command_output('h')
        for item in help_items:
            print_and_log_info(f'  - {item}')

        print_and_log_info('Restarting...')
        restart_output = rmld_device.restart()
        for line in restart_output:
            print_and_log_info(f' | {repr(line)}')

        print_and_log_info(f'Serial Device: {rmld_device.serial_device_info.device}')


@app.command()
def params_dat() -> None:
    """Generate params.dat to be used with the PSI tool."""
    logger.info('Generating params.dat')
    lines = []
    with get_rmld_device(ensure_params=False) as rmld_device:
        com_port = rmld_device.serial_device_info.device
        print_and_log_info(f'Serial Device: {com_port}')
        print_and_log_info(f'Current Op Temp: {rmld_device.laser_op_temp:0.02f}')
        print_and_log_info(f'Current Op Current: {rmld_device.laser_op_current:0.02f}')
        print_and_log_info(f'Current Mod Depth: {rmld_device.laser_mod_depth:0.02f}')

        lines.append(com_port[3:])  # Add only the number part.
        # Minimums: f1, f2, gas_conc, total_light_received, laser_temp, laser_dc_current
        lines.append('0.000000 0.000000 0.000000 0.000000 20.000000 110.000000')
        # Maximums: f1, f2, gas_conc, total_light_received, laser_temp, laser_dc_current
        lines.append('4000.000000 400.000000 1200.000000 15.000000 40.000000 130.000000')
        lines.append(
            f'{rmld_device.laser_op_temp:0.06f}'
            f' {rmld_device.laser_op_current:0.06f}'
            f' {rmld_device.laser_mod_depth:0.06f}'
        )
        lines.append('')
    with open('params.dat', 'w', encoding='utf-8') as param_file:
        param_file.write('\n'.join(lines))


@app.command()
def backup() -> None:
    """Backup the parameters obtained in calibration to the log file."""
    logger.info('Backing up calibration params.')
    with get_rmld_device(ensure_params=False) as rmld_device:
        for id_, name in BACKUP_PARAMS:
            value = rmld_device.get_parameter(id_, name)
            print_and_log_info(f'Param Backup: {id_:3d} {name:20s} {value}')


@app.command()
def restore(backup_log: Path, restart: bool = True) -> None:
    """Restore the parameters found in backup log file."""
    logger.info('Restoring up calibration params from log file "%s".', backup_log.name)
    if not backup_log.is_file():
        raise ValueError(f'Log file {backup_log!r} does not exist!')
    params = []
    with open(backup_log, 'r', encoding='utf-8') as file:
        for line in file:
            match_ = re.search(r'Param (?:Backup|Written):\s+(\d+)\s+(\w+)\s+(.*)\s*$', line)
            if match_:
                id_ = int(match_.group(1))
                name = match_.group(2)
                value = match_.group(3)
                params.append((id_, name, value))
        if not params:
            raise ValueError(f'Log file {backup_log!r} does not contain any backups!')
    with get_rmld_device(ensure_params=False) as rmld_device:
        write_required = False
        for id_, name, value in params:
            print_and_log_info(f'Restoring param: {id_:3d} {name:20s} {value}')
            value = float(value)
            if ensure_parameter(rmld_device, id_, name, value):
                write_required = True
        if write_required:
            print_and_log_info('Writing updated parameters.')
            rmld_device.write_flash()
        if restart:
            print_and_log_info('Restarting RMLD...')
            rmld_device.stop_periodic_messages()
            rmld_device.restart(log_parameters=True)


@app.command()
def set_param(param: int, value: float, restart: bool = False) -> None:
    """Set internal parameter PARAM to provided VALUE (float).

    \b
    PARAM must be one of the following:
    -  4  PARAM_SCALE       (calibration constant)
    - 10  PARAM_F2_I_CORR   (offsets)
    - 11  PARAM_F2_Q_CORR   (offsets)
    - 68  PARAM_REG_F1_MIN  (should be 0)
    - 69  PARAM_REG_F2_MIN  (should be 0)
    - 71  PARAM_TEC_DEF     (temperature)
    - 75  PARAM_LASER_DEF   (current)
    - 79  PARAM_MOD_DEF     (modulation)

    VALUE is not checked for correctness.
    """
    for param_id, name in BACKUP_PARAMS:
        if param == param_id:
            break
    else:
        del param_id, name
        raise ValueError(f'PARAM ID {param} not write-able with this command! (See help text.)')

    with get_rmld_device(ensure_params=False) as rmld_device:
        print_and_log_info(f'Updating param {param}-{name} to {value}.')
        ensure_parameter(rmld_device, param_id, name, value, write_flash=True)
        if restart:
            print_and_log_info('Restarting RMLD...')
            rmld_device.restart(log_parameters=True)


@app.command()
def temp(
    fine: bool = True,
    keep: Annotated[bool, typer.Option(help="Keep the Current and Mod Values.")] = False,
    restart: bool = False,
) -> None:
    """1. Perform laser operating temperature calibration."""
    individual_laser_calibration(
        temperature_calibration, 'Operating Temperature', 'Temperature', fine, keep, restart
    )


@app.command()
def current(
    fine: bool = False,
    keep: Annotated[bool, typer.Option(help="Keep the Mod Values.")] = False,
    restart: bool = False,
) -> None:
    """2. Perform laser operating current calibration."""
    individual_laser_calibration(
        current_calibration, 'Operating Current', 'Current', fine, keep, restart
    )


@app.command()
def mod(fine: bool = False, restart: bool = False) -> None:
    """3. Perform laser modulation calibration."""
    individual_laser_calibration(
        modulation_calibration, 'Modulation', 'Mod Depth', fine=fine, keep=False, restart=restart
    )


def individual_laser_calibration(
    cal_function, cal_name: str, result_name: str, fine: bool, keep: bool, restart: bool
):
    """Perform an individual laser calibration."""
    print_and_log_info(f'RMLD {"Fine-Grained" if fine else "Quick"} Laser {cal_name} Calibration.')
    with get_rmld_device() as rmld_device:
        stages = sum([1 if fine else 2, 1 if restart else 0])
        overall_pb = tqdm(total=stages, desc='overall')

        best_value = cal_function(rmld_device, overall_pb, fine=fine, keep=keep)

        if restart:
            print_and_log_info('Restarting RMLD...')
            rmld_device.stop_periodic_messages()
            rmld_device.restart(log_parameters=True)
            overall_pb.update(1)

        overall_pb.close()

        print_and_log_info('Final Values:')
        print_and_log_info(f'  - {result_name}: {best_value:5.1f}')


@app.command()
def laser(
    fine_temp: bool = True,
    fine_current: bool = False,
    fine_mod: bool = False,
    restart: bool = True,
    reset_params: Annotated[
        bool, typer.Option(help='Reset cal const, offsets, and f1/f2 minimums.')
    ] = True,
) -> None:
    """1-3. Perform laser operating Temperature, Current, and Modulation calibration."""
    logger.info('RMLD Laser Operating Temperature, Current, and Modulation Calibration.')
    with get_rmld_device() as rmld_device:
        overall_pb = tqdm(
            total=sum(
                [
                    1 if fine_temp else 2,
                    1 if fine_current else 2,
                    1 if fine_mod else 2,
                    1 if restart else 0,
                    1 if reset_params else 0,
                ]
            ),
            desc='overall',
        )

        if reset_params:
            print_and_log_info('Resetting calibration params.')
            if (
                ensure_parameter(rmld_device, 4, 'PARAM_SCALE', 1.0)
                or ensure_parameter(rmld_device, 10, 'PARAM_F2_I_CORR', 0.0)
                or ensure_parameter(rmld_device, 11, 'PARAM_F2_Q_CORR', 0.0)
                or ensure_parameter(rmld_device, 68, 'PARAM_REG_F1_MIN', 0.0)
                or ensure_parameter(rmld_device, 69, 'PARAM_REG_F2_MIN', 0.0)
            ):
                rmld_device.write_flash()
            rmld_device.restart(log_parameters=True)
            overall_pb.update(1)

        best_op_temp_0p1_value = temperature_calibration(
            rmld_device, overall_pb, fine=fine_temp, keep=False
        )
        best_op_current_0p1_value = current_calibration(
            rmld_device, overall_pb, fine=fine_current, keep=False
        )
        best_mod_depth_0p1_value = modulation_calibration(
            rmld_device, overall_pb, fine=fine_mod, keep=False
        )

        if restart:
            print_and_log_info('Restarting RMLD...')
            rmld_device.stop_periodic_messages()
            rmld_device.restart(log_parameters=True)
            overall_pb.update(1)

        overall_pb.close()

        print_and_log_info('Final Values:')
        print_and_log_info(f'  - Temperature: {best_op_temp_0p1_value:5.1f}')
        print_and_log_info(f'  - DC Current:  {best_op_current_0p1_value:5.1f}')
        print_and_log_info(f'  - Mod Depth:   {best_mod_depth_0p1_value:5.1f}')


def temperature_calibration(
    rmld_device: RMLDDevice, overall_pb: tqdm, fine: bool, keep: bool
) -> float:
    """Perform temperature calibration."""
    rmld_device.laser_op_temp = 25
    if keep:
        print_and_log_info('Keeping Op Current and Mod Depth values as-is.')
    else:
        rmld_device.laser_op_current = 120
        rmld_device.laser_mod_depth = 15

    rmld_device.start_periodic_messages()
    tqdm.write('Waiting for periodic messages to start..')
    while not rmld_device.periodic_messages_ready.wait(timeout=0.5):
        pass

    if fine:
        tqdm.write(f'Step Op Temp from {MIN_OP_TEMP} to {MAX_OP_TEMP} at 0.1C increments.')
        op_temp_0p1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_op_temp',
            meas_attr='laser_temperature',
            min_=MIN_OP_TEMP,
            max_=MAX_OP_TEMP,
            step_size=0.1,
            desc='Temp@0.1C',
        )
        best_op_temp_0p1_value = get_key_with_max_value(op_temp_0p1_averages)
    else:
        tqdm.write(f'Step Op Temp from {MIN_OP_TEMP} to {MAX_OP_TEMP} at 1C increments.')
        op_temp_1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_op_temp',
            meas_attr='laser_temperature',
            min_=MIN_OP_TEMP,
            max_=MAX_OP_TEMP,
            step_size=1.0,
            desc='Temp@1.0C',
        )
        best_op_temp_1_value = get_key_with_max_value(op_temp_1_averages)
        draw_graph_and_log_results(op_temp_1_averages, 'Temperature', best_op_temp_1_value)
        overall_pb.update(1)

        op_temp_min = max(MIN_OP_TEMP, best_op_temp_1_value - DISTANCE_FROM_CENTER)
        op_temp_max = min(MAX_OP_TEMP, best_op_temp_1_value + DISTANCE_FROM_CENTER)
        tqdm.write(f'Step Op Temp from {op_temp_min} to {op_temp_max} at 0.1C increments.')
        op_temp_0p1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_op_temp',
            meas_attr='laser_temperature',
            min_=op_temp_min,
            max_=op_temp_max,
            step_size=0.1,
            desc='Temp@0.1C',
        )
        best_op_temp_0p1_value = get_key_with_max_value(op_temp_0p1_averages)
        del op_temp_min, op_temp_max

    draw_graph_and_log_results(op_temp_0p1_averages, 'Temperature', best_op_temp_0p1_value)

    print_and_log_info('Writing new value to RMLD param 71 PARAM_TEC_DEF')
    with rmld_device.periodic_messages_disabled():
        rmld_device.laser_op_temp = best_op_temp_0p1_value
        ensure_parameter(rmld_device, 71, 'PARAM_TEC_DEF', best_op_temp_0p1_value, write_flash=True)
    overall_pb.update(1)

    return best_op_temp_0p1_value


def current_calibration(rmld_device: RMLDDevice, overall_pb: tqdm, fine: bool, keep: bool) -> float:
    """Perform current calibration."""
    rmld_device.laser_op_current = 120
    if keep:
        print_and_log_info('Keeping Mod Depth value as-is.')
    else:
        rmld_device.laser_mod_depth = 15

    rmld_device.start_periodic_messages()
    tqdm.write('Waiting for periodic messages to start..')
    while not rmld_device.periodic_messages_ready.wait(timeout=0.5):
        pass

    if fine:
        tqdm.write(f'Step Op Current from {MIN_DC_CURR} to {MAX_DC_CURR} at 0.1mA increments.')
        op_current_0p1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_op_current',
            meas_attr='laser_dc_current',
            min_=MIN_DC_CURR,
            max_=MAX_DC_CURR,
            step_size=0.1,
            desc='Current@0.1mA',
        )
        best_op_current_0p1_value = get_key_with_max_value(op_current_0p1_averages)
    else:
        tqdm.write(f'Step Op Current from {MIN_DC_CURR} to {MAX_DC_CURR} at 1mA increments.')
        op_current_1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_op_current',
            meas_attr='laser_dc_current',
            min_=MIN_DC_CURR,
            max_=MAX_DC_CURR,
            step_size=1.0,
            desc='Current@1.0mA',
        )
        best_op_current_1_value = get_key_with_max_value(op_current_1_averages)
        draw_graph_and_log_results(op_current_1_averages, 'DC Current', best_op_current_1_value)
        overall_pb.update(1)

        op_current_min = max(MIN_DC_CURR, best_op_current_1_value - DISTANCE_FROM_CENTER)
        op_current_max = min(MAX_DC_CURR, best_op_current_1_value + DISTANCE_FROM_CENTER)
        tqdm.write(
            f'Step Op Current from {op_current_min} to {op_current_max} at 0.1mA increments.'
        )
        op_current_0p1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_op_current',
            meas_attr='laser_dc_current',
            min_=op_current_min,
            max_=op_current_max,
            step_size=0.1,
            desc='Current@0.1mA',
        )
        best_op_current_0p1_value = get_key_with_max_value(op_current_0p1_averages)
        del op_current_min, op_current_max

    draw_graph_and_log_results(op_current_0p1_averages, 'DC Current', best_op_current_0p1_value)

    print_and_log_info('Writing new value to RMLD param 75 PARAM_LASER_DEF')
    with rmld_device.periodic_messages_disabled():
        rmld_device.laser_op_current = best_op_current_0p1_value
        ensure_parameter(
            rmld_device, 75, 'PARAM_LASER_DEF', best_op_current_0p1_value, write_flash=True
        )
    overall_pb.update(1)

    return best_op_current_0p1_value


def modulation_calibration(
    rmld_device: RMLDDevice, overall_pb: tqdm, fine: bool, keep: bool
) -> float:
    """Perform modulation calibration."""
    # prevent pylint from complaining about including a parameter that's not used.
    keep  # pylint: disable=pointless-statement
    rmld_device.laser_mod_depth = 15

    rmld_device.start_periodic_messages()
    tqdm.write('Waiting for periodic messages to start..')
    while not rmld_device.periodic_messages_ready.wait(timeout=0.5):
        pass

    if fine:
        tqdm.write(f'Step Mod Depth from {MIN_MOD_DEPTH} to {MAX_MOD_DEPTH} at 1mA increments.')
        mod_depth_0p1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_mod_depth',
            meas_attr='laser_mod_current',
            min_=MIN_MOD_DEPTH,
            max_=MAX_MOD_DEPTH,
            step_size=0.1,
            desc='Mod@0.1mA',
        )
        best_mod_depth_0p1_value = get_key_with_max_value(mod_depth_0p1_averages)
    else:
        tqdm.write(f'Step Mod Depth from {MIN_MOD_DEPTH} to {MAX_MOD_DEPTH} at 1mA increments.')
        mod_depth_1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_mod_depth',
            meas_attr='laser_mod_current',
            min_=MIN_MOD_DEPTH,
            max_=MAX_MOD_DEPTH,
            step_size=1.0,
            desc='Mod@1.0mA',
        )
        best_mod_depth_1_value = get_key_with_max_value(mod_depth_1_averages)
        draw_graph_and_log_results(mod_depth_1_averages, 'Mod Depth', best_mod_depth_1_value)
        overall_pb.update(1)

        mod_depth_min = max(MIN_MOD_DEPTH, best_mod_depth_1_value - DISTANCE_FROM_CENTER)
        mod_depth_max = min(MAX_MOD_DEPTH, best_mod_depth_1_value + DISTANCE_FROM_CENTER)
        tqdm.write(f'Step Mod Depth from {mod_depth_min} to {mod_depth_max} at 0.1mA increments.')
        mod_depth_0p1_averages = step_property(
            rmld_device=rmld_device,
            property_name='laser_mod_depth',
            meas_attr='laser_mod_current',
            min_=mod_depth_min,
            max_=mod_depth_max,
            step_size=0.1,
            desc='Mod@0.1mA',
        )
        best_mod_depth_0p1_value = get_key_with_max_value(mod_depth_0p1_averages)
        del mod_depth_min, mod_depth_max

    draw_graph_and_log_results(mod_depth_0p1_averages, 'Mod Depth', best_mod_depth_0p1_value)

    best_mod_depth_0p1_value += 0.5
    print_and_log_info(f'Adding 0.5 to the best value: {best_mod_depth_0p1_value:0.1f}')

    print_and_log_info('Writing new value to RMLD param 79 PARAM_MOD_DEF')
    with rmld_device.periodic_messages_disabled():
        rmld_device.laser_mod_depth = best_mod_depth_0p1_value
        ensure_parameter(
            rmld_device, 79, 'PARAM_MOD_DEF', best_mod_depth_0p1_value, write_flash=True
        )
    overall_pb.update(1)

    return best_mod_depth_0p1_value


def step_property(
    rmld_device: RMLDDevice,
    property_name: str,
    meas_attr: str,
    min_: float,
    max_: float,
    step_size: float,
    desc: str,
) -> dict[float, float]:
    """Step through the given range and collect F2 samples."""
    steps = int(math.ceil((max_ - min_) / step_size)) + 1
    if steps <= 0:
        raise ValueError(f'{desc}: Calculated number of steps <= 0.')
    with rmld_device.periodic_messages_disabled():
        setattr(rmld_device, property_name, min_)
    time.sleep(5)  # Give it time to get to the first reading.
    progress_bar = tqdm(total=steps, desc=desc)
    averages = {}
    value = min_
    for _iteration in range(steps):
        try:
            with rmld_device.periodic_messages_disabled():
                setattr(rmld_device, property_name, value)
        except ValueError:
            logger.warning('%s: Unable to set property to %f', desc, value)
        else:
            wait_until_property_active(rmld_device, value, meas_attr)
            data = get_periodic_data(rmld_device, SAMPLES_PER_AVERAGE)
            average = sum(getattr(meas, 'f2_mag') for meas in data) / len(data)
            averages[value] = average
            print_and_log_info(f'{desc} F2 --> {value:5.1f}: {average:7.2f}')
        value += step_size
        progress_bar.update(1)
    progress_bar.close()
    if not averages:
        raise RuntimeError(f'{desc}: no averages collected!')
    return averages


def wait_until_property_active(rmld_device: RMLDDevice, target: float, meas_attr: str) -> None:
    """Monitor the periodic measurements until meas_attr is within TOLERANCE of target."""
    rmld_device.clear_periodic_messages()
    timeout = time.time() + TOLERANCE_TIMEOUT
    active = False
    while not active and time.time() < timeout:
        while not rmld_device.periodic_messages_ready.wait(timeout=0.5):
            pass
        timestamped_messages = rmld_device.get_periodic_messages()
        for _timestamp, message in timestamped_messages:
            value = getattr(message, meas_attr)
            if abs(target - value) <= TOLERANCE:
                active = True
                break
    if not active:
        try:
            logger.warning(
                'Failed to get %r within %0.1f of target %0.1f! Last reading: %0.1f',
                meas_attr,
                TOLERANCE,
                target,
                value,
            )
        except NameError as e:
            raise RuntimeError('Failed to get measurements during accuracy check!') from e


def draw_graph_and_log_results(averages: dict[float, float], desc: str, largest_key: float) -> None:
    """'Draw' a graph using the averages."""
    print_and_log_info(f'Complete {desc} table:')
    logger.info('Complete %s table:', desc)
    lowest = min(value for value in averages.values())
    highest = max(value for value in averages.values())
    range_ = highest - lowest
    for value, average in averages.items():
        width = math.ceil(((average - lowest) / range_) * GRAPH_CHAR_WIDTH)
        print_and_log_info(f'  {value:5.1f}: {"-" * width} {average:7.2f}')
    print_and_log_info(f'{desc} with the highest F2 --> {largest_key:5.1f}: {highest:7.2f}')


def get_key_with_max_value(dict_: dict[Any, float]) -> Any:
    """Find the key in a dictionary that has the largest value."""
    key_with_max_value = None
    max_average = float('-inf')
    for value, average in dict_.items():
        if average > max_average:
            key_with_max_value, max_average = value, average
    return key_with_max_value


@app.command()
def offsets() -> None:
    """4. Perform the F2_i / F1 and F2_q / F1 Offsets."""
    logger.info('RMLD Offsets Calibration')
    with get_rmld_device() as rmld_device:
        if (
            ensure_parameter(rmld_device, 10, 'PARAM_F2_I_CORR', 0.0)
            or ensure_parameter(rmld_device, 11, 'PARAM_F2_Q_CORR', 0.0)
            or ensure_parameter(rmld_device, 68, 'PARAM_REG_F1_MIN', 0.0)
            or ensure_parameter(rmld_device, 69, 'PARAM_REG_F2_MIN', 0.0)
        ):
            tqdm.write('Cleared parameters 10, 11, 68, and 69.')
            rmld_device.write_flash()
            print_and_log_info('Restarting...')
            rmld_device.restart(log_parameters=True)
            tqdm.write('Restart complete.')

        rmld_device.start_periodic_messages()
        tqdm.write('Waiting for periodic messages to start..')
        while not rmld_device.periodic_messages_ready.wait(timeout=0.5):
            pass
        # The first two measurements have been inaccurate. This should be enough to bypass them.
        time.sleep(0.5)
        rmld_device.clear_periodic_messages()

        tqdm.write('Collecting 30 seconds worth of data...')
        samples = 300

        def text_callback(meas: PeriodicMessage) -> str:
            return (
                f'TS: {meas.time:0.03f}'
                f'  F1: {meas.f1_mag:06.02f}'
                f'  F2_i: {meas.f2_i:05.02f}'
                f'  F2_q: {meas.f2_q:05.02f}'
            )

        data = get_periodic_data_with_progress_bar(rmld_device, samples, text_callback)

        rmld_device.stop_periodic_messages()

        f2i_to_f1_ratio = sum(meas.f2_i / meas.f1_mag for meas in data) / len(data)
        print_and_log_info(f'f2_i to f1 ratio: {f2i_to_f1_ratio}')

        f2q_to_f1_ratio = sum(meas.f2_q / meas.f1_mag for meas in data) / len(data)
        print_and_log_info(f'f2_q to f1 ratio: {f2q_to_f1_ratio}')

        print_and_log_info('Writing new offsets to RMLD Params 10 (F2_I) and 11 (F2_q).')
        ensure_parameter(rmld_device, 10, 'PARAM_F2_I_CORR', f2i_to_f1_ratio)
        ensure_parameter(rmld_device, 11, 'PARAM_F2_Q_CORR', f2q_to_f1_ratio)
        rmld_device.write_flash()


@app.command()
def cal_const(distance: float, cell: float = 450.0) -> None:
    """5. Calibrate the Calibration Constant (p4)"""
    print_and_log_info(
        f'RMLD Calibration Constant at {distance:0.2f}m with {cell:0.1f} PPM-M cell.'
    )
    with get_rmld_device() as rmld_device:
        if ensure_parameter(rmld_device, 4, 'PARAM_SCALE', 1.0, write_flash=True):
            tqdm.write('Reset parameter 4.')

        rmld_device.start_periodic_messages()
        tqdm.write('Waiting for periodic messages to start..')
        while not rmld_device.periodic_messages_ready.wait(timeout=0.5):
            pass
        # The first two measurements have been inaccurate. This should be enough to bypass them.
        time.sleep(0.5)
        rmld_device.clear_periodic_messages()

        tqdm.write('Collecting 30 seconds worth of data...')
        samples = 300
        sma = SimpleMovingAverage(2 * samples)

        def text_callback(meas: PeriodicMessage) -> str:
            sma.input(meas.ppmm)
            return (
                f'TS: {meas.time:0.03f}'
                f'     PPM-M: {meas.ppmm:6.01f}'
                f'     Avg: {sma.average:6.01f}'
            )

        data = get_periodic_data_with_progress_bar(rmld_device, samples, text_callback)

        rmld_device.stop_periodic_messages()

        avg_conc = sum(meas.ppmm for meas in data) / len(data)
        print_and_log_info(f'Avg Concentration: {avg_conc}')

        logger.info('Wall Distance (m): %d', distance)
        logger.info('Calibration Cell Concentration: %d PPM', cell)

        new_const = (2 * distance + cell) / avg_conc
        print_and_log_info(f'New calibration const: {new_const}')

        ensure_parameter(rmld_device, 4, 'PARAM_SCALE', new_const, write_flash=True)


def get_periodic_data(
    rmld_device: RMLDDevice, samples: int, callback=None
) -> list[PeriodicMessage]:
    """Get and log at least the specified number of Periodic Messages.

    `callback`, if provided, should be a callable that takes in a
    PeriodicMessage and returns a formatted string to be printed on the
    screen.
    """
    data = []
    log_measurement(PeriodicMessage.__annotations__.keys())
    while len(data) < samples:
        while not rmld_device.periodic_messages_ready.wait(timeout=0.5):
            pass
        timestamped_messages = rmld_device.get_periodic_messages()
        for _timestamp, message in timestamped_messages:
            data.append(message)
            if callback is not None:
                tqdm.write(callback())
            log_measurement(message)
    return data


def get_periodic_data_with_progress_bar(
    rmld_device: RMLDDevice, samples: int, callback=None
) -> list[PeriodicMessage]:
    """Get and log at least the specified number of Periodic Messages and show a progress bar.

    `callback`, if provided, should be a callable that takes in a
    PeriodicMessage and returns a formatted string to be printed on the
    screen.
    """
    data = []
    progress_bar = tqdm(total=samples)
    log_measurement(PeriodicMessage.__annotations__.keys())
    remaining = samples
    while remaining > 0:
        while not rmld_device.periodic_messages_ready.wait(timeout=0.5):
            pass
        timestamped_messages = rmld_device.get_periodic_messages()
        for _timestamp, message in timestamped_messages:
            data.append(message)
            if callback is not None:
                tqdm.write(callback(message))
            log_measurement(message)
        progress_bar.update(min(len(timestamped_messages), remaining))
        remaining = samples - len(data)
    progress_bar.close()
    return data


def log_measurement(measurement: PeriodicMessage) -> None:
    """Log a single measurement."""
    logger.info(','.join(map(str, measurement)))


def print_and_log_info(s: str) -> None:
    """Convenience function to write s to the output stream and the log file."""
    logger.info(s)
    tqdm.write(s)


def ensure_parameter(
    rmld_device: RMLDDevice, id_: int, name: str, value: float, write_flash: bool = False
) -> bool:
    """Ensure that parameter id_:name is set to value. Returns True if param changed."""
    current_value = rmld_device.get_parameter(id_, name)
    if current_value == value:
        return False
    rmld_device.update_parameter(id_, name, value)
    if write_flash:
        rmld_device.write_flash()
    logger.info('Param Written: %3d %20s %0.6f', id_, name, value)
    return True


@app.command()
def self_test() -> None:
    """Start a self-test. Cell should be in the path of the laser.

    Note: The self-test is not fully integrated into the RMLDDevice yet.
    """
    with get_rmld_device() as rmld_device:
        print_and_log_info('Initializing self-test...')
        rmld_device.start_self_test()
        with rmld_device.periodic_messages_enabled():
            self_test_done = False
            while not self_test_done:
                while not rmld_device.periodic_messages_ready.wait(0.5):
                    pass
                timestamped_messages = rmld_device.get_periodic_messages()
                for _timestamp, message in timestamped_messages:
                    self_test_done = bool(
                        message.self_test_flags & (SELF_TEST_PASSED | SELF_TEST_FAILED)
                    )
                    self_test_failed = bool(message.self_test_flags & SELF_TEST_FAILED)
                    print_and_log_info(
                        f'TS: {message.time:0.03f}'
                        f'   PPM-M: {message.ppmm:6.01f}'
                        f'   ST: 0x{message.self_test_flags:08X}'
                        f'   Finished: {self_test_done}'
                        f'   Failed: {self_test_failed}'
                    )
        ensure_temp_current_mod_params(rmld_device)


@app.callback()
def setup(
    context: typer.Context,
    log_path: Optional[Path] = None,
    debug_logs: bool = False,
    pod: Annotated[
        Optional[str],
        typer.Option(
            help='If --log-path not specified, place log in a date-stamped folder with pod name.'
        ),
    ] = None,
    memo: Annotated[
        Optional[str],
        typer.Option(
            help='In conjunction with --pod, append an indexed memo to the end of the folder.'
        ),
    ] = None,
) -> None:
    # TODO: typer is not preserving the larger space between lines in the help text!
    """Commands for calibrating and culminating the RMLD.

    The pod should be pointed at a far wall (~80ft) where it is easy to set up a
    retro-reflective material for the offsets calibration. A tripod with laser
    target and methane test cell holder should be positioned approximately 10
    feet in front of the pod to be used for every step except offsets.

    \b
    Calibrating the laser is done in 5 parts:
    - temperature
    - current
    - modulation
    - offsets
    - calibration constant

    With the test cell positioned 10 feet in front of the pod, the calibration
    constant step uses a cell value of 450 PPM. If the test cell is placed next
    to the wall, pass in a value of 900 PPM instead (because the laser passes
    through it a second time after being reflected off the wall).
    """
    # NOTE: This function actually only does the setup for the other commands.
    init_global_config()

    command = context.invoked_subcommand
    if log_path is None:
        log_name = time.strftime(f'rmld_cal_%y%m%d_%H%M%S_{command}.txt')
        if pod is None:
            log_path = Path(log_name)
        else:
            sub_folder_path = get_subfolder_path(pod, memo)
            log_path = sub_folder_path / log_name

    global LOG_PATH  # pylint: disable=global-statement
    LOG_PATH = log_path

    def flush() -> None:
        """A do-nothing flush function for making StreamHandler compatible with tqdm."""

    tqdm.flush = flush

    stream_handler = logging.StreamHandler(stream=tqdm)
    stream_handler.setLevel(logging.WARNING)
    sh_formatter = logging.Formatter(LOG_STREAM_FORMAT)
    stream_handler.setFormatter(sh_formatter)
    stream_handler.terminator = ''  # tqdm.write already adds a newline.

    file_handler = logging.FileHandler(log_path, 'w', encoding='utf-8')
    file_handler.setLevel(logging.DEBUG if debug_logs else logging.INFO)
    fh_formatter = logging.Formatter(LOG_FILE_FORMAT)
    file_handler.setFormatter(fh_formatter)

    logging.basicConfig(
        format=LOG_STREAM_FORMAT,
        level=logging.DEBUG,
        handlers=[stream_handler, file_handler],
    )
    tqdm.write(f'Logging to: {LOG_PATH.absolute()}')


def get_subfolder_path(pod: str, memo: Optional[str] = None) -> Path:
    """Get path for logging subfolder."""
    base_name = time.strftime(f'{pod}-%y%m%d')
    if memo is not None:
        # Memos append an index number to base_name: {base_name}-{index}-{memo}
        highest_number = 0
        highest_path = None
        for path in Path.cwd().glob(f'{base_name}-*'):
            if not path.is_dir():
                # print(f'1. Not a dir: {path}')
                continue
            post_name = path.name[len(base_name) + 1 :]
            if not post_name:
                # print(f'2. No index or memo (ends in a dash): {path}')
                continue
            post_split = post_name.split('-')
            try:
                number = int(post_split[0])
            except ValueError:
                # print(f'3. Error parsing int: {path}')
                continue
            if number > highest_number:
                highest_number = number
                highest_path = path
        if highest_path is not None and highest_path.name.endswith(memo):
            name = highest_path.name
        else:
            name = f'{base_name}-{highest_number+1}-{memo}'
    else:
        name = base_name
    path = Path(name)
    path.mkdir(exist_ok=True)
    return path


if __name__ == '__main__':
    app()
