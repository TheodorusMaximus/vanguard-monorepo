"""Tests for the nah.common file."""

from math import pi, radians

import pytest
from pytest import approx

from nah import common


def test_coord_to_mercator():
    """Test converting coords to mercator projection."""
    start_coord = common.Coordinate3D(lon=-90, lat=50, alt=97)
    merc_coord = start_coord.to_mercator_point()
    assert isinstance(merc_coord, common.MercatorPoint)
    assert merc_coord.x == approx(-pi / 2)
    assert merc_coord.y == approx(1.0106832)
    assert merc_coord.alt == 97


def test_mercator_to_coord():
    """Test converting mercator projections back to coords."""
    start_coord = common.Coordinate3D(lon=-90, lat=50, alt=97)
    merc_coord = start_coord.to_mercator_point()
    resulting_coord = merc_coord.to_coordinate()
    assert isinstance(resulting_coord, common.Coordinate3D)
    assert resulting_coord.lon == approx(start_coord.lon)
    assert resulting_coord.lat == approx(start_coord.lat)
    assert resulting_coord.alt == start_coord.alt


def test_coord_bearing():
    """Test Coordinate3D.bearing, Coordinate3D.bearing_from, and Coordinate3D.bearing_to."""
    start_coord = common.Coordinate3D(lon=-90, lat=45, alt=0)
    # N
    assert common.Coordinate3D.bearing(start_coord, common.Coordinate3D(-90, 46, 0)) == approx(0)
    # ~NE
    assert common.Coordinate3D.bearing(start_coord, common.Coordinate3D(-89, 46, 0)) == approx(
        radians(34.67135186)
    )
    # E  -  I'm not sure why this isn't pi/2. But Google Earth also shows it is slightly less.
    assert common.Coordinate3D.bearing(start_coord, common.Coordinate3D(-89, 45, 0)) == approx(
        radians(89.64644168)
    )
    # ~NW
    assert common.Coordinate3D.bearing(start_coord, common.Coordinate3D(-91, 46, 0)) == approx(
        radians(-34.67135186)
    )
    # S
    assert common.Coordinate3D.bearing(start_coord, common.Coordinate3D(-90, 44, 0)) == approx(pi)

    final_coord = common.Coordinate3D(-89, 46, 0)
    # ~NE: bearing_to and bearing_from
    assert start_coord.bearing_to(final_coord) == approx(radians(34.67135186))
    assert final_coord.bearing_from(start_coord) == approx(radians(34.67135186))


def test_coord_lat_lon_property():
    """Test the Coordinate3D.lat_lon property."""
    start_coord = common.Coordinate3D(lon=-90, lat=45, alt=0)
    assert start_coord.lat_lon == (45, -90)

    final_coord = common.Coordinate3D(-89, 46, 0)
    assert final_coord.lat_lon == (46, -89)


@pytest.mark.xfail(reason="Mercator doesn't preserve bearing (great circle), but only plumb lines")
def test_merc_bearing():
    """Test MercatorPoint.bearing, MercatorPoint.bearing_from, and MercatorPoint.bearing_to."""
    start_coord = common.Coordinate3D(lon=-90, lat=45, alt=0)
    start_point = start_coord.to_mercator_point()

    final_coord = common.Coordinate3D(-89, 46, 0)
    final_point = final_coord.to_mercator_point()

    assert common.MercatorPoint.bearing(start_point, final_point) == approx(radians(34.67135186))
    assert start_point.bearing_to(final_point) == approx(radians(34.67135186))
    assert final_point.bearing_from(start_point) == approx(radians(34.67135186))


def test_merc_point_xy_property():
    """Make sure the property changes when x and y points are different."""
    point = common.MercatorPoint(x=12, y=34, alt=0.0)
    assert point.x == 12
    assert point.y == 34
    assert point.xy == (12, 34)

    point = common.MercatorPoint(x=56, y=34, alt=0.0)
    assert point.x == 56
    assert point.y == 34
    assert point.xy == (56, 34)


def test_normalize_radians():
    tests = [
        ([0, 2 * pi, -2 * pi], 0),
        ([pi / 2, -3 / 2 * pi], pi / 2),
        ([pi, -pi], -pi),
        ([-pi / 2, 3 / 2 * pi], -pi / 2),
    ]
    for values, expected in tests:
        for value in values:
            radians_ = common.normalize_radians(value)
            assert radians_ == approx(expected)


def test_normalize_degrees():
    tests = [
        (0, 0),
        (90, 90),
        (180, -180),
        (270, -90),
        (900, -180),
        (-90, -90),
        (-180, -180),
        (-270, 90),
        (-900, -180),
    ]
    for value, expected in tests:
        degree = common.normalize_degrees(value)
        assert degree == approx(expected)


def test_to_aviation_rep():
    tests = [
        (0, 90),
        (360, 90),
        (-360, 90),
        (30, 60),
        (-330, 60),
        (90, 0),
        (-270, 0),
        (120, 330),
        (-240, 330),
        (180, 270),
        (-180, 270),
        (210, 240),
        (-150, 240),
        (270, 180),
        (-90, 180),
        (330, 120),
        (-30, 120),
    ]
    for value, expected in tests:
        degree_aviation = common.degrees_to_aviation(value)
        assert degree_aviation == approx(expected)


def test_to_math_notation():
    tests = [
        ([0, 360, -360], 90),
        ([30, -330], 60),
        ([90, -270], 0),
        ([120, -240], -30),
        ([180, -180], -90),
        ([210, -150], -120),
        ([270, -90], -180),
        ([330, -30], 120),
    ]
    for values, expected in tests:
        for value in values:
            assert common.degrees_to_math(value) == approx(expected)
