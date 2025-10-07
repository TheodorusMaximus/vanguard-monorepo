"""Tests for the nah.read_gps file."""
import pytest

from nah import read_gps


def test_parse_timestamp_000_ms():
    """Test the most common case with 000 ms"""
    result = read_gps.GPSThread.parse_timestring('1970-01-01T00:00:24.000Z')
    assert result == 24.0
    assert isinstance(result, float)

def test_parse_timestamp_nonzero_ms():
    """Test the ms portion of the parser."""
    result = read_gps.GPSThread.parse_timestring('1970-01-01T00:00:24.079Z')
    assert result == 24.079
    assert isinstance(result, float)

def test_parse_timestamp_invalid_input():
    """Provide a corrupted string to the parser."""
    with pytest.raises(ValueError):
        read_gps.GPSThread.parse_timestring('1970-01-01T00:00:24')
    with pytest.raises(ValueError):
        read_gps.GPSThread.parse_timestring('1970-01-01.00:00:24')
    with pytest.raises(ValueError):
        read_gps.GPSThread.parse_timestring('1970-01-01T00:00:24.079')
    with pytest.raises(ValueError):
        read_gps.GPSThread.parse_timestring('1970-01-01T00:00:24.07Z')
