"""Process payload data from responses.

Defines parse_* functions, each corresponding to a Command. These will return a
dictionary with the parsed parameters according to the Serial API specification.

The parse_* function should be called with the command code and the payload data
(this is obscurred behind the basic_checks decorator).
"""
import functools
import struct
from typing import Any, Callable, Optional

from .commands import AllCommands, ResponseCommands
from . import constants
from .constants import SPEED_LSB, ANGLE_14B_LSB


# TODO: Figure out how to make pylint E1121 happy. These apparently don't do it.
ParserWrapper = Callable[[int, bytes], dict]
ParserFunction = Callable[[bytes], dict]
ParserDecorator = Callable[[ParserFunction], ParserWrapper]


def basic_checks(minimum_payload_length: int) -> ParserDecorator:
    """Decorator to perform basic checks for each parse_* function."""
    def decorator(f: ParserFunction) -> ParserWrapper:
        cmd_name:str = f.__name__.removeprefix('parse_').upper()
        cmd_value = AllCommands[cmd_name].value
        @functools.wraps(f)
        def wrapper(command: Optional[int] =None, payload: bytes =b'') -> dict:
            if command is not None and command != cmd_value:
                raise ValueError(f'{f.__name__} called with {command=}, not {cmd_value}')
            if len(payload) < minimum_payload_length:
                raise ValueError(f'Payload length ({len(payload)}) less than '
                                 f'{minimum_payload_length}.')
            return f(payload)
        return wrapper
        # TODO: Update f's docstring.
    return decorator


def basic_args_checks(f):
    """Like `basic_checks`, without a size check but passes args."""
    cmd_name:str = f.__name__.removeprefix('parse_').upper()
    cmd_value = AllCommands[cmd_name].value
    @functools.wraps(f)
    def wrapper(command: Optional[int] =None, payload: bytes =b'', *args) -> dict:
        if command is not None and command != cmd_value:
            raise ValueError(f'{f.__name__} called with {command=}, not {cmd_value}')
        return f(payload, *args)
    return wrapper


def parse_received_message(command: int, payload: bytes, *args: list) -> dict[str, Any]:
    """Match the arguments with parsed functions if available."""
    response_command = ResponseCommands(command)
    d = {'command': response_command, 'payload': payload}
    parser = PARSE_FUNCTION_MAPPER.get(response_command, None)
    if parser is not None:
        d.update(parser(command, payload, *args))
    return d


# Disable the docstring checks for all the parse_* functions.
# pylint: disable=missing-function-docstring

@basic_checks(1)
def parse_cmd_confirm(payload: bytes) -> dict:
    d = {}
    d['CMD_ID'] = payload[0]
    d['DATA'] = payload[1:]
    return d


@basic_checks(18)
def parse_cmd_board_info(payload: bytes) -> dict:
    d = {}
    d['BOARD_VER'] = payload[0] / 10.0
    fw_ver = str(struct.unpack_from('<H', payload, 1)[0])
    d['FIRMWARE_VER'] = f'{fw_ver[0]}.{fw_ver[1:3]}b{fw_ver[3]}'
    d['STATE_FLAGS1'] = payload[3]
    d['BOARD_FEATURES'] = struct.unpack_from('<H', payload, 4)[0]
    d['CONNECTION_FLAG'] = payload[6]
    d['FRW_EXTRA_ID'] = struct.unpack_from('<I', payload, 7)[0]
    d['BOARD_FEATURES_EXT'] = struct.unpack_from('<H', payload, 11)[0]
    d['RESERVED'] = struct.unpack_from('<3s', payload, 13)[0]
    d['BASE_FRW_VER'] = struct.unpack_from('<H', payload, 16)[0]
    return d


@basic_checks(69)
def parse_cmd_board_info_3(payload: bytes) -> dict:
    d = {}
    d['DEVICE_ID'] = struct.unpack_from('<9s', payload, 0)[0]
    d['MCU_ID'] = struct.unpack_from('<12s', payload, 9)[0]
    d['EEPROM_SIZE'] = struct.unpack_from('<I', payload, 21)[0]
    for i in range(5):
        d[f'SCRIPT_SLOT{i+1}_SIZE'] = struct.unpack_from('<H', payload, 25+2*i)[0]
    d['PROFILE_SET_SLOTS'] = payload[35]
    d['PROFILE_SET_CUR'] = payload[36]
    d['FLASH_SIZE'] = payload[37] * 32 * 1024
    d['IMU_CALIB_INFO'] = struct.unpack_from('<2s', payload, 38)[0]
    for i in range(5):
        d[f'SCRIPT_SLOT{i+6}_SIZE'] = struct.unpack_from('<H', payload, 40+2*i)[0]
    d['HW_FLAGS'] = struct.unpack_from('<H', payload, 50)[0]
    d['RESERVED'] = struct.unpack_from('<17s', payload, 52)[0]
    return d


@basic_checks(18)
def parse_cmd_get_angles(payload: bytes) -> dict:
    d = {}
    d['axis'] = []
    for axis in range(3):
        items = struct.unpack_from('<hhh', payload, 6*axis)
        d['axis'].append(
            {
                'IMU_ANGLE': items[0] * ANGLE_14B_LSB,
                'TARGET_ANGLE': items[1] * ANGLE_14B_LSB,
                'TARGET_SPEED': items[2] * SPEED_LSB,
            }
        )
    return d


@basic_checks(54)
def parse_cmd_get_angles_ext(payload: bytes) -> dict:
    d = {}
    d['axis'] = []
    for axis in range(3):
        items = struct.unpack_from('<hhi10s', payload, 18*axis)
        d['axis'].append(
            {
                'IMU_ANGLE': items[0] * ANGLE_14B_LSB,
                'TARGET_ANGLE': items[1] * ANGLE_14B_LSB,
                'FRAME_CAM_ANGLE': items[2] * ANGLE_14B_LSB,
                'RESERVED': items[3],
            }
        )
    return d


@basic_args_checks
def parse_cmd_realtime_data_custom(
        payload: bytes, flags: constants.CmdRealtimeDataCustomFlags) -> dict:
    d = {}
    position = 0
    d['TIMESTAMP_MS'] = struct.unpack_from('<H', payload, position)[0]
    position += 2
    if flags & constants.CmdRealtimeDataCustomFlags.IMU_ANGLES:
        d['IMU_ANGLES'] = list(
            map(lambda x: x*ANGLE_14B_LSB, struct.unpack_from('<hhh', payload, position)))
        position += 6
    if flags & constants.CmdRealtimeDataCustomFlags.TARGET_ANGLES:
        d['TARGET_ANGLES'] = list(
            map(lambda x: x*ANGLE_14B_LSB, struct.unpack_from('<hhh', payload, position)))
        position += 6
    if flags & constants.CmdRealtimeDataCustomFlags.TARGET_SPEED:
        d['TARGET_SPEED'] = list(
            map(lambda x: x*SPEED_LSB, struct.unpack_from('<hhh', payload, position)))
        position += 6
    if flags & constants.CmdRealtimeDataCustomFlags.FRAME_CAM_ANGLE:
        d['FRAME_CAM_ANGLE'] = list(
            map(lambda x: x*ANGLE_14B_LSB, struct.unpack_from('<hhh', payload, position)))
        position += 6
    if flags & constants.CmdRealtimeDataCustomFlags.GYRO_DATA:
        d['GYRO_DATA'] = list(
            map(lambda x: x*SPEED_LSB, struct.unpack_from('<hhh', payload, position)))
        position += 6
    if flags & constants.CmdRealtimeDataCustomFlags.RC_DATA:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.Z_H_VECTOR:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.RC_CHANNELS:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.ACC_DATA:
        d['ACC_DATA'] = list(
            map(lambda x: x*(1/512), struct.unpack_from('<hhh', payload, position)))
        position += 6
    if flags & constants.CmdRealtimeDataCustomFlags.MOTOR4_CONTROL:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.AHRS_DEBUG_INFO:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.ENCODER_RAW24:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.IMU_ANGLES_RAD:
        d['IMU_ANGLES_RAD'] = list(struct.unpack_from('<fff', payload, position))
        position += 12
    if flags & constants.CmdRealtimeDataCustomFlags.SCRIPT_VARS_FLOAT:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.SCRIPT_VARS_INT16:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.SYSTEM_POWER_STATE:
        sys_power, bytes_consumed = extract_system_power_state(payload, position)
        position += bytes_consumed
        d['SYSTEM_POWER_STATE'] = sys_power
    if flags & constants.CmdRealtimeDataCustomFlags.FRAME_CAM_RATE:
        d['FRAME_CAM_RATE'] = list(
            map(lambda x: x*SPEED_LSB, struct.unpack_from('<hhh', payload, position)))
        position += 6
    if flags & constants.CmdRealtimeDataCustomFlags.IMU_ANGLES_20:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.TARGET_ANGLES_20:
        raise NotImplementedError
    if flags & constants.CmdRealtimeDataCustomFlags.COMM_ERRORS:
        raise NotImplementedError
    return d


def extract_system_power_state(payload: bytes, position: int) -> tuple[dict[str, Any], int]:
    """Extract the SYSTEM_POWER_STATE from payload for CmdRealtimeDataCustom data."""
    # NOTE: The specification says this is not final and may change (as of 241021).
    sys_power = {}
    bytes_consumed = 0
    motors = []
    for _motor_index in range(3):
        items = struct.unpack_from('<hHBH6s', payload, position + bytes_consumed)
        bytes_consumed += 13
        motor_info = {}
        motor_info['MOT_POWER'] = items[0] / 100.0
        motor_info['MOT_CURRENT'] = items[1]  # mA
        motor_info['MOT_TEMP'] = items[2]
        motor_info['MOT_FLAGS'] = items[3]
        motor_info['MOT_RESERVED'] = items[4]
        motors.append(motor_info)
    sys_power['motor'] = motors
    items = struct.unpack_from('<bHHH', payload, position + bytes_consumed)
    bytes_consumed += 7
    sys_power['SYSTEM_POWER_STATE'] = items[0]
    sys_power['BATTERY_VOLTAGE'] = items[1] * 0.01
    sys_power['TOTAL_CURRENT'] = items[2]  # mA
    sys_power['SYSTEM_FLAGS'] = items[3]
    return sys_power, bytes_consumed


# Populate the PARSE_FUNCTION_MAPPER dictionary.
# TODO: Where should this be done?
def populate_parse_function_mapper() -> dict[ResponseCommands, Callable]:
    d: dict[ResponseCommands, Callable] = {}
    g = globals()
    for name, function_ in g.items():
        if name.startswith('parse_'):
            command_name = name[len('parse_'):].upper()
            try:
                command = ResponseCommands[command_name]
            except KeyError:
                continue
            d[command] = function_
    return d


PARSE_FUNCTION_MAPPER: dict[ResponseCommands, Callable] = populate_parse_function_mapper()
