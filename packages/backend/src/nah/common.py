""" "A set of common types and functions to be used across the various modules."""

from collections import UserDict
import json
import math
from pathlib import Path
from threading import RLock
from typing import Any, NamedTuple, NewType, Optional


# common global constants begin

CONFIG_FILE_NAME = 'config.json'

# common global constants end

# typing aliases begin

Degrees = NewType('Degrees', float)
Radians = NewType('Radians', float)
Seconds = NewType('Seconds', float)
Meters = NewType('Meters', float)


class EulerAngles(NamedTuple):
    """Container to hold Euler angles in the form of Roll - Pitch - Yaw."""

    roll: Degrees
    pitch: Degrees
    yaw: Degrees


# TODO: Remove Coordinate2D and set the default alt component of Coordinate3D to 0.0.
class Coordinate2D(NamedTuple):
    """A 2D Coordinate"""

    lon: float
    lat: float


class Coordinate3D(NamedTuple):
    """a 3D Coordinate composed of longitude, latitude, altitude."""

    lon: float
    lat: float
    alt: float = 0.0

    @staticmethod
    def bearing(start_coord: 'Coordinate3D', final_coord: 'Coordinate3D') -> Radians:
        """Calculate the bearing from start_coord to final_coord in Radians.

        Output Range: (-pi, Pi]
        """
        # Formulas obtained from:
        # https://www.igismap.com/formula-to-find-bearing-or-heading-angle-between-two-points-latitude-longitude/
        # Refer to zip2csv.py for a function that uses pandas DataFrames.
        delta_lon = math.radians(final_coord.lon - start_coord.lon)
        start_lat = math.radians(start_coord.lat)
        final_lat = math.radians(final_coord.lat)
        x = math.cos(final_lat) * math.sin(delta_lon)
        y = math.cos(start_lat) * math.sin(final_lat) - math.sin(start_lat) * math.cos(
            final_lat
        ) * math.cos(delta_lon)
        bearing = math.atan2(x, y)
        return Radians(bearing)

    def bearing_from(self, start_coord: 'Coordinate3D') -> Radians:
        """Calculate the bearing from start_coord to this coord."""
        return self.bearing(start_coord=start_coord, final_coord=self)

    def bearing_to(self, final_coord: 'Coordinate3D') -> Radians:
        """Calculate the bearing from this coord to final_coord."""
        return self.bearing(start_coord=self, final_coord=final_coord)

    def to_mercator_point(self) -> 'MercatorPoint':
        """Convert lat/long coordinate to a mercator projection point.

        Altitude is preserved.
        """
        # Conversions done according to:
        # https://en.wikipedia.org/wiki/Mercator_projection#Mercator_projection_transformations
        return MercatorPoint(
            x=math.radians(self.lon),
            y=math.log(math.tan(math.pi * (1 / 4 + self.lat / 360))),
            alt=self.alt,
        )

    @property
    def lat_lon(self) -> tuple[float, float]:
        """Convenience method to give a tuple of (lat, lon) for use with other libraries."""
        return (self.lat, self.lon)

    @classmethod
    def from_lat_lon(cls, lat: float, lon: float, alt: float = 0.0) -> 'Coordinate3D':
        """Create a Coordinate3D using lat long order in constructor, especially
        for lat_lon tuples.
        """
        return cls(lon=lon, lat=lat, alt=alt)


Coordinates = list[Coordinate3D]


class MercatorPoint(NamedTuple):
    """Mercator Projection Point"""

    x: float = 0.0
    y: float = 0.0
    alt: float = 0.0

    def to_coordinate(self) -> Coordinate3D:
        """Convert mercator projection representation to a lat/long coordinate.

        Altitude is preserved.
        """
        # Conversions done according to:
        # https://en.wikipedia.org/wiki/Mercator_projection#Inverse_transformations
        return Coordinate3D(
            lon=math.degrees(self.x),
            lat=math.degrees(2 * math.atan(math.exp(self.y)) - math.pi / 2),
            alt=self.alt,
        )

    @staticmethod
    def bearing(start_point: 'MercatorPoint', final_point: 'MercatorPoint') -> Radians:
        """Calculate the approximate bearing angle between two Mercator Points.

        Note: this is fairly accurate (+/- 0.1 deg) for short distances.
              For greater accuracy, use Coordinate3D instead.
        """
        dx = final_point.x - start_point.x
        dy = final_point.y - start_point.y
        # Flipping y and x arguments and adding the negatives converts math
        # notation to the aviation representation automatically.
        return Radians(-math.atan2(-dx, dy))

    def bearing_from(self, start_point: 'MercatorPoint') -> Radians:
        """Calculate the bearing from start_point to this point."""
        return self.bearing(start_point=start_point, final_point=self)

    def bearing_to(self, final_point: 'MercatorPoint') -> Radians:
        """Calculate the bearing from this point to final_point."""
        return self.bearing(start_point=self, final_point=final_point)

    @property
    def xy(self) -> tuple[float, float]:
        """Shortcut to get x and y attributes as a tuple."""
        return (self.x, self.y)


GasMeas = float

# typing aliases end

# helper functions begin


def c3d_to_c2d(coord: Coordinate3D) -> Coordinate2D:
    """Strip off the altitude from a 3D coordinate."""
    return Coordinate2D(lon=coord.lon, lat=coord.lat)


def normalize_radians(radians: Radians) -> Radians:
    """Normalize the angle to [-pi, pi)."""
    return Radians((radians + math.pi) % (2 * math.pi) - math.pi)


def normalize_degrees(degrees: Degrees) -> Degrees:
    """Normalize the angle to [-180, 180)."""
    return Degrees((degrees + 180) % 360 - 180)


def degrees_to_aviation(degrees: Degrees) -> Degrees:
    """Convert from the regular math notation to aviation representation."""
    return Degrees((90 - degrees) % 360)


def degrees_to_math(degrees: Degrees) -> Degrees:
    """Convert from aviation representation to regular math notation."""
    return normalize_degrees(degrees_to_aviation(degrees))


class Config(UserDict):
    """Manage access to the global config object."""

    def __init__(self, dict_: Optional[dict] = None, /, file_path: Optional[Path] = None, **kwargs):
        self._lock = RLock()
        self._write_immediately = True
        self._save_required = False

        if file_path is None:
            self._file_path = Path(CONFIG_FILE_NAME)
        else:
            self._file_path = file_path

        if dict_ is None:
            dict_ = self._load()

        super().__init__(dict_, **kwargs)

    def get_and_ensure(self, key: Any, default: Any) -> Any:
        """Convenience method that behaves similarly to to dict.get(), but
        writes the default value back to the configuration if it is not already
        present.
        """
        try:
            return self[key]
        except KeyError:
            self[key] = default
            return default

    def _load(self) -> dict:
        """Load config from the global config file."""
        with self._lock:
            try:
                with open(self._file_path, 'r', encoding='utf-8') as file:
                    config_ = json.load(file)
            except FileNotFoundError:
                print('config file missing; starting fresh.')
                config_ = {}
            except json.decoder.JSONDecodeError:
                with open(self._file_path, 'r', encoding='utf-8') as file:
                    print(f'config file corrupted; contents repr: {file.read()!r}')
                config_ = {}
            return config_

    def _save(self) -> None:
        with open(self._file_path, 'w', encoding='utf-8') as file:
            json.dump(self.data, file, indent=4)
        self._save_required = False

    def __setitem__(self, key: Any, item: Any) -> None:
        with self._lock:
            try:
                old_item = self[key]
            except KeyError:
                pass
            else:
                if old_item == item:
                    return
            super().__setitem__(key, item)
            if self._write_immediately:
                self._save()
            else:
                self._save_required = True

    def __enter__(self) -> None:
        self._lock.acquire()
        self._write_immediately = False

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self._write_immediately = True
        try:
            if self._save_required:
                self._save()
        finally:
            self._lock.release()


# This config object is a placeholder and must be instantiated prior to use.
config: Config


def init_global_config(file_path: Optional[Path] = None) -> Config:
    """Initialize global configuration to file_path, or nah.common.CONFIG_FILE_NAME."""
    global config  # pylint: disable=global-statement
    config = Config(file_path=file_path)
    return config


# helper functions end
