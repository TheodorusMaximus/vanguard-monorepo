"""Tests for the nah.airplane file."""
# pylint: disable=redefined-outer-name
import math

import pytest

import nah.airplane
from nah.common import Coordinate3D, Degrees, EulerAngles, normalize_radians


# Locations obtained from https://ctrlcalculator.com/misc/azimuth-calculator/
BUENOS_AIRES = Coordinate3D(lon=-58.3816, lat=-34.6037, alt=25)
LIMA = Coordinate3D(lon=-77.0428, lat=-12.0464, alt=154)
LONDON = Coordinate3D(lon=-0.1278, lat=51.5074, alt=42)
NEW_YORK_CITY = Coordinate3D(lon=-74.0060, lat=40.7128, alt=25)

# Azimuths originally obtained from Google Earth.
AZIMUTH_BUENOS_AIRES_TO_LIMA = Degrees(318.5571)
AZIMUTH_LIMA_TO_BUENOS_AIRES = Degrees(146.1476)
AZIMUTH_NEW_YORK_TO_LONDON = Degrees(51.2126)
AZIMUTH_LONDON_TO_NEW_YORK = Degrees(288.3297)


@pytest.fixture
def airplane() -> nah.airplane.Airplane:
    """Create an Airplane object to be used in tests."""
    return nah.airplane.Airplane()


def test_defaults(airplane: nah.airplane.Airplane) -> None:
    """Test the default values of an Airplane object."""
    assert airplane.coord == Coordinate3D(0, 0, 0)
    assert airplane.prev_coord == Coordinate3D(0, 0, 0)

    assert airplane.update_time == float('-inf')
    assert airplane.prev_time == float('-inf')

    assert airplane.velocity == Coordinate3D(0, 0, 0)

    assert airplane.angles == (0.0, 0.0, 0.0)
    assert airplane.laser_angles == (0.0, 0.0, 0.0)

    assert airplane.rangefinder_timestamp == 0
    assert airplane.rangefinder_distance_m == 0
    assert airplane.rangefinder_roll == 0

    assert airplane.tracking == 0

    assert airplane.speed_mph == 0
    assert airplane.height_above_land == 0


def test_set_coords(airplane: nah.airplane.Airplane) -> None:
    """Test that set_coords coorectly changes the coords and update_time."""
    airplane.set_coords(Coordinate3D(1, 0, 0), 3)
    assert airplane.coord == Coordinate3D(1, 0, 0)
    assert airplane.prev_coord == Coordinate3D(0, 0, 0)
    assert airplane.velocity == Coordinate3D(0, 0, 0)
    assert airplane.update_time == 3
    assert airplane.prev_time == float('-inf')
    assert airplane.tracking == math.pi / 2

    airplane.set_coords(Coordinate3D(3, 2, 0), 5)
    assert airplane.coord == Coordinate3D(3, 2, 0)
    assert airplane.prev_coord == Coordinate3D(1, 0, 0)
    assert airplane.velocity == Coordinate3D(1, 1, 0)
    assert airplane.update_time == 5
    assert airplane.prev_time == 3
    assert airplane.tracking == Coordinate3D.bearing(Coordinate3D(1, 0, 0), Coordinate3D(3, 2, 0))


def test_extrapolate(airplane: nah.airplane.Airplane) -> None:
    """Test that coordinates are correctly extrapolated based on position and time."""
    assert airplane.extrapolate(3) == Coordinate3D(0, 0, 0)

    airplane.set_coords(Coordinate3D(1, 2, 3), 4)
    assert airplane.extrapolate(5) == Coordinate3D(1, 2, 3)

    airplane.set_coords(Coordinate3D(2, 4, 6), 8)
    assert airplane.extrapolate(8) == Coordinate3D(2, 4, 6)
    assert airplane.extrapolate(12) == Coordinate3D(3, 6, 9)
    assert airplane.extrapolate(13) == Coordinate3D(3.25, 6.5, 9.75)


def test_height_above_land_zero_roll(airplane: nah.airplane.Airplane) -> None:
    """Test AGL with 0 roll and 0 pitch"""
    airplane.angles = EulerAngles(0.0, 0.0, 0.0)
    airplane.set_rangefinder(100, 15)
    assert airplane.rangefinder_distance_m == 100
    assert airplane.rangefinder_timestamp == 15
    assert airplane.rangefinder_roll == 0
    assert airplane.rangefinder_pitch == 0
    assert airplane.height_above_land == 100


def test_height_above_land_nonzero_roll(airplane: nah.airplane.Airplane) -> None:
    """Test AGL with nonzero roll and 0 pitch"""
    airplane.angles = EulerAngles(60.0, 0.0, 0.0)
    airplane.set_rangefinder(100, 15)
    assert airplane.rangefinder_distance_m == 100
    assert airplane.rangefinder_timestamp == 15
    assert airplane.rangefinder_roll == 60
    assert airplane.rangefinder_pitch == 0
    assert pytest.approx(airplane.height_above_land) == 50.0

def test_height_above_land_nonzero_roll_and_pitch(airplane: nah.airplane.Airplane) -> None:
    """Test AGL with nonzero roll and nonzero pitch"""
    airplane.angles = EulerAngles(60.0, 45.0, 0.0)
    airplane.set_rangefinder(100, 15)
    assert airplane.rangefinder_distance_m == 100
    assert airplane.rangefinder_timestamp == 15
    assert airplane.rangefinder_roll == 60
    assert airplane.rangefinder_pitch == 45
    assert pytest.approx(airplane.rf_dist_m_at_0_roll) == 50
    assert pytest.approx(airplane.height_above_land) == 50 * math.sqrt(2) / 2  # approx 35.355


@pytest.mark.parametrize('start,end,expected_tracking', [
    (NEW_YORK_CITY, LONDON, AZIMUTH_NEW_YORK_TO_LONDON),
    (LONDON, NEW_YORK_CITY, AZIMUTH_LONDON_TO_NEW_YORK),
    (BUENOS_AIRES, LIMA, AZIMUTH_BUENOS_AIRES_TO_LIMA),
    (LIMA, BUENOS_AIRES, AZIMUTH_LIMA_TO_BUENOS_AIRES),
]
)
def test_tracking(
        airplane: nah.airplane.Airplane,
        start: Coordinate3D,
        end: Coordinate3D,
        expected_tracking: Degrees) -> None:
    """Test the tracking against the results listed in website above."""
    airplane.set_coords(start, 1)
    airplane.set_coords(end, 3)
    assert pytest.approx(airplane.tracking) == normalize_radians(math.radians(expected_tracking))
