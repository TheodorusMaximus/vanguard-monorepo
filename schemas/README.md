# Vanguard Simulation Package Schema

This directory contains the JSON schema definition and examples for the Vanguard simulation package format.

## Files

- **simulation-package.schema.json** - JSON Schema (Draft 7) definition
- **simulation-package.example.json** - Example simulation package with sample data
- **validation-test.json** - Minimal valid package for testing

## Schema Version: 1.0

### Package Structure

```json
{
  "metadata": { ... },    // Flight and pod information
  "sensors": { ... },     // Time-series sensor data
  "events": { ... },      // POI, AOC, and segment markers
  "images": { ... }       // Base64-encoded camera images
}
```

### Sensor Data Rates

- **GPS**: ~1Hz (1 sample per second)
- **RMLD**: ~10Hz (10 samples per second)
- **Rangefinder**: ~1Hz
- **Gimbal**: ~1Hz

### Timestamp Format

All timestamps are Unix timestamps in **seconds** (not milliseconds) as floating-point numbers for sub-second precision.

Example: `1728234567.123` = October 6, 2025 14:32:47.123 UTC

### Coordinate System

- **Latitude**: -90 to 90 degrees (WGS84)
- **Longitude**: -180 to 180 degrees (WGS84)
- **Altitude**: Meters above mean sea level (MSL)

### Image Format

Images are stored as base64-encoded JPEG data. The key is the filename (referenced from POI/AOC events).

### Status Codes

#### GPS Status
- `0` - OK
- `1` - No Fix
- `2` - Error
- `3` - Disconnected

#### RMLD Status
- `0` - OK
- `1` - Unknown Error
- `2` - Self Test Running
- `4` - Self Test Error
- `8` - Not Connected
- `16` - Stopped

### Critical Required Fields

**RMLD Data** (gas_avg and gas_f1 are REQUIRED):
- `avg` - Moving average PPM-M (critical for alarm logic)
- `f1` - RMLD F1 sensor value (critical for methane detection algorithms)

These fields are provided by the backend and must be exported for accurate simulation replay.

**Metadata Thresholds** (optional but recommended):
- `ppm_alarm_threshold` - Threshold that triggers alarms
- `ppm_noise_threshold` - Noise filtering threshold
- `auto_threshold_enabled` - Whether auto-threshold was active
- `num_standard_deviations` - Std devs for auto-threshold calculation

**Rangefinder Notes:**
- `dist_m` - Prefer raw rangefinder distance when available
- `calculated` - Boolean flag indicating if dist_m is calculated height (not raw rangefinder)

**Gimbal Data:**
- May be empty array if Flutter app doesn't receive gimbal data
- Schema allows optional gimbal for backward compatibility

### File Size Estimates

For a typical 30-minute flight:
- **Uncompressed**: 15-20 MB
- **Compressed (gzip)**: 5-8 MB

## Validation

To validate a simulation package against the schema, use a JSON Schema validator:

```bash
# Using ajv-cli
npm install -g ajv-cli
ajv validate -s simulation-package.schema.json -d your-simulation-package.json
```

```python
# Using Python jsonschema
import json
import jsonschema

with open('simulation-package.schema.json') as f:
    schema = json.load(f)

with open('your-simulation-package.json') as f:
    data = json.load(f)

jsonschema.validate(data, schema)
```

## Usage in Flutter

The Flutter app's `KML.exportSimulationPackage()` method generates packages conforming to this schema:

```dart
// Export current recording as simulation package
String? simPath = await KML.instance.exportSimulationPackage();
```

## Usage in Python Backend

The Python backend loads simulation packages in simulation mode:

```bash
# Start backend in simulation mode
python -m nah --simulate path/to/simulation-package.json
```

## Schema Changes

When updating the schema:

1. Increment the version number in `metadata.version`
2. Maintain backward compatibility when possible
3. Document breaking changes in [CHANGELOG.md](../CHANGELOG.md)
4. Update example files
5. Update this README

## Related Documentation

- [SIMULATION_MODE_ANALYSIS.md](../SIMULATION_MODE_ANALYSIS.md) - Complete technical specification
- [PHASE_1_DETAILED_PLAN.md](../PHASE_1_DETAILED_PLAN.md) - Implementation plan
- [PROJECT_PLAN.md](../PROJECT_PLAN.md) - Overall project roadmap
