"""Message structure and available Command and Response codes."""
# Notes from the Datasheet pertain to version 1.2.
from dataclasses import dataclass
from enum import IntEnum, unique


@dataclass(frozen=True)
class Message:
    """Parsed message. Further processing is needed for individual commands."""
    data_len: int
    address: int
    command: int
    data: bytes
    checksum: int


@dataclass(frozen=True)
class PeriodicMessage:
    """Parsed Periodic message. Same as Message, but includes the distance."""
    data_len: int
    address: int
    command: int
    data: bytes
    checksum: int
    distance_m: float


@unique
class Commands(IntEnum):
    """Master Command Codes"""
    READ_VERSION = 0x01
    SET_BAUD_RATE = 0x0A
    SET_ADDRESS = 0x0B
    SINGLE_MEASUREMENT = 0x05
    CONTINUOUS_MEASUREMENT = 0x0E
    STOP_MEASUREMENT = 0x0F
    AIMING_LASER = 0x40


@unique
class Responses(IntEnum):
    """Slave Response Codes"""
    SINGLE_MEAS_FAILURE = 0x05  # This is only listed under section 5.2.6
    CONTINUOUS_MEAS_FAILURE = 0x0E  # This is only listed under section 5.2.6
    DEVICE_VERSION = 0x81
    MEASUREMENT_RESULT = 0x85
    SET_BAUD_RATE_RESULT = 0x8A
    SET_ADDRESS_RESULT = 0x8B
    CONTINUOUS_MEAS_CONF = 0x8E  # This is only listed under section 5.2.5
    STOP_MEAS_CONF = 0x8F  # This is only listed under section 5.2.7
    AIMING_LASER_RESULT = 0xC0
