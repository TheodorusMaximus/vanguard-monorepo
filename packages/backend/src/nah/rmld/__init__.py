"""
The contents of this module focus on reading the gas measurements from the
Remote Methane Leak Detector (RMLD) serial port device. It also includes
construct functions and objects to read/write binary files of the RMLD data.

Implementation Details:

RMLD uses a virtual COM Port under the name STMicroelectronics.
(115200 baud, 8 data bits, 1 stop bit, no flow control.)

Commands become available after the "Startup Complete!" message.

"d 1\\r\\n" enables telemetry stream. "d 0\\r\\n" disables it.

Here is an example line of data received and below it is the key/index:
```
!DAT   12.11 15564.18  69.51 -11.59 68.54 0x00000000 0x00000000   0x00000002
  ID GasConc   f1_mag f2_mag   f2_i  f2_q  sysFaults sysRegFlgs instrStFlags
   0       1        2      3      4     5          6          7            8

   0x00000000   119.75     15.01    24.25       10.3       000  0.000  0.000
selftestFlags lsr_dc_I lsr_mod_I lsr_temp preampDC_V batt_chrg batt_V batt_I
            9       10        11       12         13        14     15     16

     0.00 0x00000000 0.000000 0.000000     0.0   2926101 700
batt_temp     gps_st  gps_lat  gps_lon gps_alt unix_time  ms
       17         18       19       20      21        22  23
```
"""


from .common import AVERAGE_PERIOD_S, ERROR_GAS_MEASUREMENT, RMLDMeasurements, PeriodicMessage
from .common import translate_status
from .mock_rmld import MockRMLD, MOCK_SAMPLES_PER_S
from .rmld import RMLD, SAMPLES_PER_S
