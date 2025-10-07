"""Constants used throughout module."""
import enum


ROLL_AXIS = 0
PITCH_AXIS = 1
YAW_AXIS = 2

SPEED_LSB = 0.1220740379  # deg/s
SPEED_HIGH_RES_LSB = 0.1220740379  # deg/s
ANGLE_14B_LSB = 0.02197265625  # deg


class CmdRealtimeDataCustomFlags(enum.IntFlag):
    """Flags for the CMD_REALTIME_DATA_CUSTOM message."""

    IMU_ANGLES = 1<<0
    TARGET_ANGLES = 1<<1
    TARGET_SPEED = 1<<2
    FRAME_CAM_ANGLE = 1<<3
    GYRO_DATA = 1<<4
    RC_DATA = 1<<5
    Z_H_VECTOR = 1<<6
    RC_CHANNELS = 1<<7
    ACC_DATA = 1<<8
    MOTOR4_CONTROL = 1<<9
    AHRS_DEBUG_INFO = 1<<10
    ENCODER_RAW24 = 1<<11
    IMU_ANGLES_RAD = 1<<12
    SCRIPT_VARS_FLOAT = 1<<13
    SCRIPT_VARS_INT16 = 1<<14
    SYSTEM_POWER_STATE = 1<<15
    FRAME_CAM_RATE = 1<<16
    IMU_ANGLES_20 = 1<<17
    TARGET_ANGLES_20 = 1<<18
    COMM_ERRORS = 1<<19


class CmdControlModes(enum.IntEnum):
    """Speed and Angle Control Modes (Bits 0-3) of the CONTROL_MODE field of
    the CMD_CONTROL (#67) command.
    """

    NO_CONTROL = 0
    IGNORE = 7
    SPEED = 1
    ANGLE = 2
    ANGLE_SHORTEST = 8
    SPEED_ANGLE = 3
    RC = 4
    RC_HIGH_RES = 6
    ANGLE_REL_FRAME = 5


class CmdControlFlags(enum.IntFlag):
    """Bits 4-7 of the CONTROL_MODE field of the CMD_CONTROL (#67) command."""

    AUTO_TASK = 1 << 6
    FORCE_RC_SPEED = 1 << 6
    HIGH_RES_SPEED = 1 << 7
    TARGET_PRECISE = 1 << 5
    MIX_FOLLOW = 1 << 4
