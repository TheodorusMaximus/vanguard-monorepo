"""Constants and types used in rmld module."""
from typing import NamedTuple


AVERAGE_PERIOD_S = 300
ERROR_GAS_MEASUREMENT = -100

STATUS_OKAY = 'Okay'
STATUS_NOT_CONNECTED = 'Not Connected'
STATUS_UNKNOWN_ERROR = 'Unknown Error'
STATUS_STOPPED = 'Stopped'
STATUS_SELF_TEST = 'Self-Test'
STATUS_SELF_TEST_ERROR = 'Self-Test Failed'


class Hex(int):
    """Same as int except that the constructor defaults to base 16."""
    def __new__(cls, value, base=16) -> 'Hex':
        return super().__new__(cls, value, base)


class RMLDMeasurements(NamedTuple):
    """RMLD measurements that are passed on to the next device"""
    max: float
    time: float
    status: int
    average: float
    f1: float


class PeriodicMessage(NamedTuple):
    """RMLD Periodic Message
    
    The battery_* and gps_* fields are present but inactive.
    
    The time field is the raspberry pi time plus the offset calculated when the
    RMLD is initialized.
    """
    type_: str
    ppmm: float
    f1_mag: float
    f2_mag: float
    f2_i: float
    f2_q: float
    sys_faults: Hex
    sys_reg_faults: Hex
    instrument_state_flags: Hex
    self_test_flags: Hex
    laser_dc_current: float
    laser_mod_current: float
    laser_temperature: float
    preamp_dc_voltage: float
    battery_charge_pct: int
    battery_voltage: float
    battery_current: float
    battery_temperature: float
    gps_state: Hex
    gps_latitude: float
    gps_longitude: float
    gps_altitude: float
    unix_time: int
    ms: int
    time: float

    @classmethod
    def from_bytes(cls, data: bytes, offset: float = 0.0) -> 'PeriodicMessage':
        """Build a PeriodicMessage directly from a line in the RMLD."""
        return cls.from_str(data.decode(encoding='utf-8'), offset)

    @classmethod
    def from_str(cls, data: str, offset: float = 0.0) -> 'PeriodicMessage':
        """Build a PeriodicMessage directly from a line in the RMLD that has
        already been decoded.
        """
        fields = data.split()
        values = []
        for (field, (name, type_)) in zip(fields, cls.__annotations__.items()):
            try:
                values.append(type_(field))
            except Exception as e:
                raise ValueError(f'Unable to coerce field {name!r} into {type_}: {e!r}') from e
        unix_time, ms = (values[-2], values[-1])
        values.append(float(unix_time + ms / 1000 + offset))
        return cls(*values)


def translate_status(status: str) -> int:
    """Translate the status into a number for the API."""
    translator = {
        STATUS_OKAY:            0,
        STATUS_UNKNOWN_ERROR:   1,
        STATUS_SELF_TEST:       2,
        STATUS_SELF_TEST_ERROR: 4,
        STATUS_NOT_CONNECTED:   8,
        STATUS_STOPPED:         16,
    }
    return translator.get(status, 1)
