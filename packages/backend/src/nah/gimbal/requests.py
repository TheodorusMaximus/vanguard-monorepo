"""Build payloads for request messages.

Defines build_* functions, each corresponding to a Command.
"""
import struct

from .commands import AllCommands
from . import constants
from .constants import SPEED_LSB, ANGLE_14B_LSB


def build_cmd_control(
        control_modes: list[int],
        speeds: list[float],
        angles: list[float],
        ) -> tuple[int, bytes]:
    payload = []
    payload.append(bytes(control_modes))
    for speed, angle in zip(speeds, angles):
        payload.append(
            struct.pack('<hh', int(speed / SPEED_LSB), int(angle / ANGLE_14B_LSB)))
    return AllCommands.CMD_CONTROL.value, b''.join(payload)


def build_cmd_control_config(
        timeout_ms: int =0,
        #ch1_priority: int =0,
        #ch2_priority: int =0,
        #ch3_priority: int =0,
        #ch4_priority: int =0,
        #this_channel_priority: int =0,
        flags: int =0,
        ) -> tuple[int, bytes]:
    payload = []
    payload.append(struct.pack('<H', timeout_ms))
    payload.append(b'\x00' * 5)  # Channel Priorities
    payload.append(b'\x00' * 7)  # Roll Axis Config
    payload.append(b'\x00' * 7)  # Pitch Axis Config
    payload.append(b'\x00' * 7)  # Yaw Axis Config
    payload.append(b'\x00')  # RC_EXPO_RATE
    payload.append(struct.pack('<H', flags))
    payload.append(b'\x00')  # EULER_ORDER
    payload.append(b'\x00' * 9)  # Reserved
    return AllCommands.CMD_CONTROL_CONFIG.value, b''.join(payload)


def build_cmd_realtime_data_custom(flags: constants.CmdRealtimeDataCustomFlags) -> tuple[int, bytes]:
    payload = struct.pack('<H6s', flags, b'\x00'*6)
    return AllCommands.CMD_REALTIME_DATA_CUSTOM.value, payload


def build_cmd_data_stream_interval(cmd_id: int, interval_ms: int, config: bytes, sync_to_data: int) -> tuple[int, bytes]:
    payload = struct.pack('<BH8sB9s', cmd_id, interval_ms, config, sync_to_data, b'\x00' * 9)
    return AllCommands.CMD_DATA_STREAM_INTERVAL.value, payload


def build_cmd_data_stream_interval_realtime_custom(
        interval_ms: int,
        flags: constants.CmdRealtimeDataCustomFlags,
        sync_to_data: int,
        ) -> tuple[int, bytes]:
    return build_cmd_data_stream_interval(
        AllCommands.CMD_REALTIME_DATA_CUSTOM.value,
        interval_ms,
        struct.pack('<I4s', flags, b'\x00' * 4),
        sync_to_data,
    )
