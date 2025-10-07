"""Log the periodic data to the NAH Reporting Module and the Echo Server."""
from typing import Any
from nah.gimbal.constants import CmdRealtimeDataCustomFlags
from .basecam import Gimbal

from ..echo_server import EchoServer
from .. import reporting


MS_PER_MINUTE = 60_000


class LoggingGimbal(Gimbal):
    """ Log the periodic data directly to the NAH Reporting Module and to the
    echo server.
    """
    def __init__(
            self,
            report: reporting.Report,
            interval_ms: int,
            echo_server: EchoServer,
            flags: CmdRealtimeDataCustomFlags = CmdRealtimeDataCustomFlags(0),
            ) -> None:
        """
        Args:
            flags (CmdRealtimeDataCustomFlags): realtime data flags in addition to
                SYSTEM_POWER_STATE and those added by Gimbal.
        """
        self.data_logger = reporting.CSVDataLogger(
            'gimbal_data.csv.bz2',
            int(MS_PER_MINUTE / interval_ms),
            'time,imu_deg,imu_pitch_deg,imu_yaw_deg,frame_deg,roll_pwr_pct'
                ',roll_flags,batt_v,curr_mA,sys_flags'.split(',')
        )
        report.register_data_logger(self.data_logger, 'Gimbal')
        self.echo_server = echo_server
        flags |= CmdRealtimeDataCustomFlags.SYSTEM_POWER_STATE
        super().__init__(interval_ms, flags)

    def _additional_realtime_data_processing(self, message_: dict[str, Any]) -> None:
        super()._additional_realtime_data_processing(message_)
        data = (message_['timestamp'], *message_['IMU_ANGLES'], message_['FRAME_CAM_ANGLE'][0])
        logger_data = (
            *data,
            message_['SYSTEM_POWER_STATE']['motor'][0]['MOT_POWER'],
            message_['SYSTEM_POWER_STATE']['motor'][0]['MOT_FLAGS'],
            message_['SYSTEM_POWER_STATE']['BATTERY_VOLTAGE'],
            message_['SYSTEM_POWER_STATE']['TOTAL_CURRENT'],
            message_['SYSTEM_POWER_STATE']['SYSTEM_FLAGS'],
            )
        self.data_logger.buffer_data(logger_data)
        self.echo_server.send_gimbal_data(*data)
