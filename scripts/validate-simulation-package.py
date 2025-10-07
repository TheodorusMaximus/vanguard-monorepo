#!/usr/bin/env python3
"""
Validation script for Vanguard simulation packages.

This script validates simulation package JSON files against the schema
and performs additional checks for data integrity.

Usage:
    python validate-simulation-package.py <path-to-json-file>
"""

import json
import sys
from pathlib import Path
from datetime import datetime

try:
    import jsonschema
    from jsonschema import validate, ValidationError
except ImportError:
    print("ERROR: jsonschema library not installed")
    print("Install with: pip install jsonschema")
    sys.exit(1)


def load_schema():
    """Load the simulation package JSON schema."""
    schema_path = Path(__file__).parent.parent / "schemas" / "simulation-package.schema.json"

    if not schema_path.exists():
        print(f"ERROR: Schema file not found: {schema_path}")
        sys.exit(1)

    with open(schema_path, 'r') as f:
        return json.load(f)


def load_package(package_path):
    """Load a simulation package JSON file."""
    package_file = Path(package_path)

    if not package_file.exists():
        print(f"ERROR: Package file not found: {package_path}")
        sys.exit(1)

    with open(package_file, 'r') as f:
        return json.load(f)


def validate_schema(package, schema):
    """Validate package against JSON schema."""
    try:
        validate(instance=package, schema=schema)
        return True, None
    except ValidationError as e:
        return False, str(e)


def check_required_fields(package):
    """Check for critical required fields in RMLD data."""
    issues = []

    rmld_data = package.get('sensors', {}).get('rmld', [])

    for i, reading in enumerate(rmld_data):
        if 'avg' not in reading:
            issues.append(f"RMLD reading {i}: Missing 'avg' field (REQUIRED for alarm logic)")
        if 'f1' not in reading:
            issues.append(f"RMLD reading {i}: Missing 'f1' field (REQUIRED for detection)")

    return issues


def check_data_consistency(package):
    """Check for data consistency issues."""
    issues = []

    # Check that sensor arrays have reasonable lengths
    gps_count = len(package.get('sensors', {}).get('gps', []))
    rmld_count = len(package.get('sensors', {}).get('rmld', []))
    rf_count = len(package.get('sensors', {}).get('rangefinder', []))

    if gps_count == 0:
        issues.append("No GPS data points found")

    if rmld_count == 0:
        issues.append("No RMLD data points found")

    # Check metadata consistency
    metadata = package.get('metadata', {})

    if 'start_time' in metadata and 'end_time' in metadata:
        start = metadata['start_time']
        end = metadata['end_time']

        if end <= start:
            issues.append(f"end_time ({end}) must be greater than start_time ({start})")

    if 'flight_duration_sec' in metadata:
        duration = metadata['flight_duration_sec']
        if duration < 0:
            issues.append(f"flight_duration_sec cannot be negative: {duration}")

    # Check timestamp ordering in GPS data
    gps_data = package.get('sensors', {}).get('gps', [])
    prev_ts = None
    for i, reading in enumerate(gps_data):
        ts = reading.get('ts')
        if ts is not None:
            if prev_ts is not None and ts < prev_ts:
                issues.append(f"GPS timestamps not monotonically increasing at index {i}")
                break
            prev_ts = ts

    return issues


def check_status_codes(package):
    """Check that status codes are valid."""
    issues = []

    # GPS status codes: 0=OK, 1=NoFix, 2=Error, 3=Disconnected
    for i, reading in enumerate(package.get('sensors', {}).get('gps', [])):
        status = reading.get('status')
        if status is not None and status not in [0, 1, 2, 3]:
            issues.append(f"GPS reading {i}: Invalid status code {status} (must be 0-3)")

    # RMLD status codes: 0=OK, 1=Error, 2=SelfTest, 4=SelfTestError, 8=NotConnected, 16=Stopped
    valid_rmld_status = [0, 1, 2, 4, 8, 16]
    for i, reading in enumerate(package.get('sensors', {}).get('rmld', [])):
        status = reading.get('status')
        if status is not None and status not in valid_rmld_status:
            issues.append(f"RMLD reading {i}: Invalid status code {status}")

    return issues


def check_coordinate_ranges(package):
    """Check that coordinates are in valid ranges."""
    issues = []

    gps_data = package.get('sensors', {}).get('gps', [])

    for i, reading in enumerate(gps_data):
        lat = reading.get('lat')
        lon = reading.get('lon')
        alt = reading.get('alt')

        if lat is not None and (lat < -90 or lat > 90):
            issues.append(f"GPS reading {i}: Latitude {lat} out of range [-90, 90]")

        if lon is not None and (lon < -180 or lon > 180):
            issues.append(f"GPS reading {i}: Longitude {lon} out of range [-180, 180]")

        if alt is not None and (alt < -1000 or alt > 50000):
            issues.append(f"GPS reading {i}: Altitude {alt} suspicious (< -1000 or > 50000 meters)")

    return issues


def print_summary(package):
    """Print summary statistics about the package."""
    metadata = package.get('metadata', {})
    sensors = package.get('sensors', {})
    events = package.get('events', {})

    print("\n" + "="*60)
    print("SIMULATION PACKAGE SUMMARY")
    print("="*60)

    print(f"\nMetadata:")
    print(f"  Version: {metadata.get('version', 'N/A')}")
    print(f"  Created: {metadata.get('created_at', 'N/A')}")
    print(f"  Pod: {metadata.get('pod_designation', 'N/A')} (v{metadata.get('pod_version', 'N/A')})")
    print(f"  Camera: v{metadata.get('camera_version', 'N/A')}")
    print(f"  Flight Duration: {metadata.get('flight_duration_sec', 0):.1f} seconds")

    if 'ppm_alarm_threshold' in metadata:
        print(f"\nThresholds:")
        print(f"  PPM Alarm: {metadata.get('ppm_alarm_threshold')}")
        print(f"  PPM Noise: {metadata.get('ppm_noise_threshold')}")
        print(f"  Auto Threshold: {metadata.get('auto_threshold_enabled')}")
        if metadata.get('auto_threshold_enabled'):
            print(f"  Std Deviations: {metadata.get('num_standard_deviations')}")

    print(f"\nSensor Data Points:")
    print(f"  GPS: {len(sensors.get('gps', []))}")
    print(f"  RMLD: {len(sensors.get('rmld', []))}")
    print(f"  Rangefinder: {len(sensors.get('rangefinder', []))}")
    print(f"  Gimbal: {len(sensors.get('gimbal', []))} (expected empty)")

    print(f"\nEvents:")
    print(f"  POI: {len(events.get('poi', []))}")
    print(f"  AOC: {len(events.get('aoc', []))}")
    print(f"  Segments: {len(events.get('segments', []))}")

    print(f"\nImages: {len(package.get('images', {}))}")

    # Calculate file size estimate
    json_str = json.dumps(package)
    size_bytes = len(json_str.encode('utf-8'))
    size_mb = size_bytes / (1024 * 1024)
    print(f"\nEstimated Size: {size_mb:.2f} MB uncompressed")

    print("="*60 + "\n")


def main():
    if len(sys.argv) < 2:
        print("Usage: python validate-simulation-package.py <path-to-json-file>")
        sys.exit(1)

    package_path = sys.argv[1]

    print(f"Loading simulation package: {package_path}")
    package = load_package(package_path)

    print("Loading schema...")
    schema = load_schema()

    print("\n" + "="*60)
    print("VALIDATION RESULTS")
    print("="*60 + "\n")

    # Schema validation
    print("1. JSON Schema Validation...")
    valid, error = validate_schema(package, schema)
    if valid:
        print("   ✅ PASS: Package conforms to schema")
    else:
        print("   ❌ FAIL: Schema validation failed")
        print(f"   Error: {error}")
        sys.exit(1)

    # Required fields check
    print("\n2. Required Fields Check...")
    issues = check_required_fields(package)
    if not issues:
        print("   ✅ PASS: All required fields present")
    else:
        print("   ⚠️  WARNINGS:")
        for issue in issues:
            print(f"      - {issue}")

    # Data consistency check
    print("\n3. Data Consistency Check...")
    issues = check_data_consistency(package)
    if not issues:
        print("   ✅ PASS: Data is consistent")
    else:
        print("   ⚠️  ISSUES FOUND:")
        for issue in issues:
            print(f"      - {issue}")

    # Status codes check
    print("\n4. Status Codes Validation...")
    issues = check_status_codes(package)
    if not issues:
        print("   ✅ PASS: All status codes valid")
    else:
        print("   ⚠️  ISSUES FOUND:")
        for issue in issues:
            print(f"      - {issue}")

    # Coordinate ranges check
    print("\n5. Coordinate Ranges Check...")
    issues = check_coordinate_ranges(package)
    if not issues:
        print("   ✅ PASS: All coordinates within valid ranges")
    else:
        print("   ⚠️  ISSUES FOUND:")
        for issue in issues:
            print(f"      - {issue}")

    # Print summary
    print_summary(package)

    print("✅ Validation complete!\n")


if __name__ == '__main__':
    main()
