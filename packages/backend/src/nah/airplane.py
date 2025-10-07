"""Stuff to work with Airplanes.

Notes:

- The Python Docs suggest that time.time's resolution is 1 second on some
  systems. It's not the case with the Pi.
"""

import math
import time
from typing import Optional

from haversine import haversine, inverse_haversine, Unit

from . import common
from .common import Coordinate3D
from .common import Degrees, Radians, EulerAngles
from .common import Seconds


class Airplane:
    """
    Holds information about the airplane's stats.

    Includes methods to extrapolate position when necessary.
    """

    def __init__(self) -> None:
        self.coord = Coordinate3D(0, 0, 0)
        self.prev_coord = Coordinate3D(0, 0, 0)

        self.update_time: Seconds = float('-inf')
        self.prev_time = self.update_time

        self.velocity = Coordinate3D(0.0, 0.0, 0.0)
        self.tracking: Radians = Radians(0.0)

        self.angles: EulerAngles = EulerAngles(0.0, 0.0, 0.0)
        self.laser_angles: EulerAngles = EulerAngles(0.0, 0.0, 0.0)
        self.laser_coord_0_roll: Coordinate3D = Coordinate3D(0.0, 0.0, 0.0)
        self.laser_half_swath: Degrees = Degrees(
            common.config.get_and_ensure('laser_full_swath', 40.0) / 2
        )

        # The current rangefinder gives a minimum distance of 10m. Initializing
        # to 5m so the coordinates returned by possible_laser_line aren't on top
        # of each other.
        self.rangefinder_timestamp = 0.0
        self.rangefinder_distance_m = 5.0
        self.rf_dist_m_at_0_roll = 5.0
        self.rangefinder_roll: Degrees = Degrees(0.0)
        self.rangefinder_pitch: Degrees = Degrees(0.0)

    def set_coords(self, coordinate: Coordinate3D, time_: Seconds) -> None:
        """Set new coordinates and update velocity."""
        elapsed_time = time_ - self.update_time

        if elapsed_time:
            self.velocity = Coordinate3D(
                (coordinate.lon - self.coord.lon) / elapsed_time,
                (coordinate.lat - self.coord.lat) / elapsed_time,
                (coordinate.alt - self.coord.alt) / elapsed_time,
            )
        else:
            self.velocity = Coordinate3D(0.0, 0.0, 0.0)

        self.prev_coord = self.coord
        self.prev_time = self.update_time

        self.coord = coordinate
        self.update_time = time_

        if coordinate != self.prev_coord:
            self.tracking = coordinate.bearing_from(self.prev_coord)

    def set_rangefinder(self, distance_m: float, timestamp: float) -> None:
        """Set the most recent rangefinder reading."""
        self.rangefinder_timestamp = timestamp
        self.rangefinder_distance_m = distance_m
        self.rangefinder_roll = self.angles.roll
        self.rangefinder_pitch = self.angles.pitch
        self.rf_dist_m_at_0_roll = distance_m * math.cos(math.radians(self.angles.roll))

    def extrapolate(self, time_: Optional[Seconds] = None) -> Coordinate3D:
        """Extrapolate the position of the plane based on previous GPS readings."""
        if time_ is None:
            time_ = time.time()

        if self.update_time == float('-inf'):
            return Coordinate3D(0, 0, 0)

        elapsed_time = time_ - self.update_time

        return Coordinate3D(
            self.coord.lon + self.velocity.lon * elapsed_time,
            self.coord.lat + self.velocity.lat * elapsed_time,
            self.coord.alt + self.velocity.alt * elapsed_time,
        )

    @property
    def speed_mph(self) -> float:
        """Returns speed in miles/hour (ignoring change in altitude)."""
        # NOTE: The only thing that uses this at the moment is the sensors
        # endpoint. Thus, it makes sense to leave it as a property that is
        # calculated on-the-fly.
        seconds = self.update_time - self.prev_time
        if seconds and not math.isnan(seconds):
            miles = haversine(
                (self.prev_coord.lat, self.prev_coord.lon),
                (self.coord.lat, self.coord.lon),
                unit=Unit.MILES,
                check=False,
            )
            return miles / (seconds / 3600)  # 3600 seconds per hour
        return 0.0

    @property
    def height_above_land(self) -> float:
        """Returns the altitude based on the most-recent rangefinder distance."""
        return self.rf_dist_m_at_0_roll * math.cos(math.radians(self.rangefinder_pitch))

    def laser_coord(
        self, roll: Optional[Degrees] = None, extrapolate: bool = True
    ) -> tuple[Coordinate3D, Coordinate3D]:
        """Get the laser coordinate at 0 roll and at the current or given roll angle.

        kwargs:
            roll (Optional[Degrees]): Roll angle to calculate coordinate at.
            extrapolate (bool): Extrapolate coordinates."""
        if extrapolate:
            airplane_coord = self.extrapolate()
        else:
            airplane_coord = self.coord
        if roll is None:
            roll = self.laser_angles.roll
        elif not abs(roll) <= self.laser_half_swath:
            raise ValueError(
                f'Given roll angle ({roll:0.1f}) is outside the limits'
                f' [{-1 * self.laser_half_swath}, {self.laser_half_swath}]'
            )
        direction_forward = self.tracking
        direction_left = direction_forward - math.pi / 2
        dist_forward_m = self.rf_dist_m_at_0_roll * math.sin(math.radians(-self.laser_angles.pitch))
        dist_left_m = self.rf_dist_m_at_0_roll * math.tan(math.radians(roll))
        forward_latlon = inverse_haversine(
            airplane_coord.lat_lon, dist_forward_m, direction_forward, Unit.METERS
        )
        self.laser_coord_0_roll = Coordinate3D.from_lat_lon(*forward_latlon)
        if roll:
            laser_latlon = inverse_haversine(
                forward_latlon, dist_left_m, direction_left, Unit.METERS
            )
            laser_coord = Coordinate3D.from_lat_lon(*laser_latlon)
        else:
            laser_coord = self.laser_coord_0_roll
        return (laser_coord, self.laser_coord_0_roll)

    def possible_laser_line(self) -> tuple[Coordinate3D, Coordinate3D]:
        """Get the endpoints of a line representing the possible travel of the laser."""
        left_endpoint = self.laser_coord(self.laser_half_swath)
        right_endpoint = self.laser_coord(-1 * self.laser_half_swath)
        return (left_endpoint, right_endpoint)

    def find_laser_angle(self, coordinate: Coordinate3D) -> Optional[Degrees]:
        """Given a coordinate on the possible laser line, return the required
        IMU Roll degrees.

        This function works by computing the tangent angle using the distance
        from the coordinate at 0 deg roll to the provided coordinate and the
        rangefinder distance at 0 deg roll.

        The sign of the angle is then determined by the current airplane
        tracking.

        Note: Airplane internal parameters should not be updated in between
        calls to laser_coord and find_laser_angle. Doing so will give an
        erroneous roll angle.
        """
        dist_from_center = haversine(
            self.laser_coord_0_roll.lat_lon, coordinate.lat_lon, Unit.METERS
        )
        laser_angle = math.degrees(math.atan(dist_from_center / self.rf_dist_m_at_0_roll))
        if laser_angle > self.laser_half_swath:
            return None

        tracking = common.normalize_radians(self.tracking)
        if tracking < (-3 / 4 * math.pi) or tracking > (3 / 4 * math.pi):
            # Roughly South
            if self.laser_coord_0_roll.lon > coordinate.lon:
                laser_angle = -laser_angle
        elif tracking < (-1 / 4 * math.pi):
            # Roughly West
            if self.laser_coord_0_roll.lat < coordinate.lat:
                laser_angle = -laser_angle
        elif tracking < (1 / 4 * math.pi):
            # Roughly North
            if self.laser_coord_0_roll.lon < coordinate.lon:
                laser_angle = -laser_angle
        else:
            # Roughly East
            if self.laser_coord_0_roll.lat > coordinate.lat:
                laser_angle = -laser_angle
        return Degrees(laser_angle)
