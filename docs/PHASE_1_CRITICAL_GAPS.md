# ⚠️ PHASE 1 CRITICAL GAPS - DO NOT PROCEED

**Date:** 2025-10-06
**Status:** 🔴 BLOCKED - Critical issues identified
**Risk Level:** HIGH

---

## Executive Summary

**YOU WERE RIGHT TO QUESTION THIS.** Phase 1 has **critical gaps** that must be addressed before moving forward. The schema does NOT match the actual backend data contracts, and key fields are missing.

---

## 🚨 Critical Issues Found

### Issue #1: Missing `gas_avg` and `gas_f1` from Schema

**Backend Provides:**
```python
# server.py lines 118-122
sensors['gas_ppm'] = round(gas_measurements.max, 2)
sensors['gas_ts'] = gas_measurements.time
sensors['gas_status'] = rmld.translate_status(gas_measurements.status)
sensors['gas_avg'] = gas_measurements.average  # ❌ NOT IN SCHEMA
sensors['gas_f1'] = round(gas_measurements.f1, 2)  # ❌ NOT IN SCHEMA
```

**Current Schema:**
```json
"rmld": [{
  "ts": 1728234000.123,
  "ppm": 1234.5,
  "avg": 1200.3,  // ✅ Field exists but different name
  "f1": 10.23,    // ✅ Field exists
  "status": 0
}]
```

**Problem:** Schema has `avg` and `f1` but they're OPTIONAL. For simulation replay, these are CRITICAL fields needed for accurate methane detection algorithm replay.

**Impact:** 🔴 **HIGH** - Without gas_avg, alarm thresholds won't work correctly in simulation

---

### Issue #2: Missing Gimbal Data Entirely

**Flutter App Does NOT Track Gimbal:**
```dart
// sensor-data.dart - NO gimbal fields
class SensorData {
  double local_ts = 0.0;
  late double? ts;
  late int gps_status;
  late double? gps_ts;
  late List<double>? gps_coord;
  late double? speed;
  late int? gas_status;
  late double? gas_ts;
  late double? gas_ppm;
  late double? height_m;
  late double? rf1_ts;
  // ❌ NO GIMBAL DATA
}
```

**Backend Provides via Echo Server:**
```python
# echo_server.py - Angle message type
{
  "type": "Angle",
  "imu_deg": 12.3456,
  "imu_pitch_deg": -2.1234,
  "imu_yaw_deg": 178.9012,
  "frame_deg": 12.0000,
  "time": 1728234567.123
}
```

**Schema Includes:**
```json
"gimbal": [{
  "ts": 1728234000.123,
  "imu_deg": 12.3456,
  "imu_pitch_deg": -2.1234,
  "imu_yaw_deg": 178.9012,
  "frame_deg": 12.0000
}]
```

**Problem:** Flutter app NEVER receives or stores gimbal data! The `/sensors` REST endpoint doesn't include it, and the app doesn't listen to the Echo Server.

**Impact:** 🔴 **CRITICAL** - Cannot export gimbal data because app doesn't have it. Simulation will have empty gimbal arrays.

---

### Issue #3: Rangefinder Data Source Mismatch

**Backend Provides:**
```python
# server.py lines 132-134
sensors['rf1_m'] = round(controller.airplane.rangefinder_distance_m, 2)
sensors['rf1_ts'] = controller.airplane.rangefinder_timestamp
sensors['height_m'] = round(controller.airplane.height_above_land, 2)
```

**Flutter Receives:**
```dart
// sensor-data.dart lines 40-46
try {
  result.height_m = json['height_m'].toDouble();
  result.rf1_ts = json['rf1_ts'].toDouble();
} catch (e) {
  //rangefinder data wasn't included in the message
  result.height_m = null;
  result.rf1_ts = null;
}
```

**Export Code:**
```dart
// From our Phase 1 implementation
if (point.height_m > 0) {
  (simPackage['sensors']!['rangefinder'] as List).add({
    'ts': point.timestampGps / 1000,
    'dist_m': point.height_m / 3.28084,  // ❌ WRONG!
  });
}
```

**Problem:**
1. `height_m` is CALCULATED (height above land), NOT raw rangefinder distance
2. Backend provides `rf1_m` (raw rangefinder), but Flutter stores `height_m` (calculated)
3. Export uses `height_m` but converts it as if it were `rf1_m`

**Impact:** 🟡 **MEDIUM** - Rangefinder data will be incorrect in simulation, affecting height calculations

---

### Issue #4: No Gimbal in REST API

**Backend `/sensors` Endpoint:**
```python
def send_sensor_data(request: Request) -> dict:
    sensors = {}
    # GPS data
    # RMLD data
    # Rangefinder data
    # ❌ NO GIMBAL DATA
    return sensors
```

**Echo Server HAS Gimbal:**
```python
# Echo server sends "Angle" messages with gimbal data
# But Flutter app doesn't subscribe to Echo Server
```

**Problem:** Gimbal data only available via Echo Server (port 8082), not REST API (port 8081). Flutter app only polls REST API.

**Impact:** 🔴 **CRITICAL** - Fundamental architecture mismatch. Can't get gimbal data without major app changes.

---

### Issue #5: Speed Calculation Error

**Our Export Code:**
```dart
double distance = _calculateDistance(
  prevGps['lat'], prevGps['lon'],
  point.lat, point.lon
);
double speedMs = distance / timeDelta; // m/s
double speedMph = speedMs * 2.23694; // Convert to mph
gpsData['speed_mph'] = speedMph;
```

**Backend Calculation:**
```python
# airplane.py - Uses Kalman filter and sophisticated extrapolation
def get_speed_mph(self):
    # Complex calculation with velocity vector
    return speed_mph
```

**Problem:** Our simple Haversine calculation doesn't match backend's sophisticated algorithm.

**Impact:** 🟡 **MEDIUM** - Speed values in simulation won't match original flight

---

### Issue #6: Missing POI Auto-Capture Threshold

**Flutter App Logic:**
```dart
// Chart component triggers POI capture when PPM exceeds threshold
// But threshold is NOT exported in simulation package
```

**Schema Has:**
```json
"metadata": {
  // ... other fields ...
  // ❌ NO ppm_threshold field
}
```

**Problem:** Simulation can't reproduce POI auto-capture behavior without knowing the threshold that was used.

**Impact:** 🟡 **MEDIUM** - POI events in simulation won't match original logic

---

### Issue #7: Timestamp Conversion Inconsistency

**Flutter Internal Format:**
```dart
// sensor-data.dart lines 50-58
// normalize to milliseconds, we only work with millisecond values internally
if (result.gps_ts != null && result.gps_ts! < 9999999999.0) {
  result.gps_ts = result.gps_ts! * 1000;  // Backend sends seconds
}
```

**KPoint Storage:**
```dart
// KPoint stores timestamps in milliseconds (timestampGps, timestampLocal)
```

**Our Export:**
```dart
double ts = point.timestampGps / 1000; // Convert ms to seconds
```

**Backend Expects:**
```python
# Backend works in seconds (Unix timestamps as floats)
```

**Problem:** While conversion is correct, we never verified that ALL timestamps are handled consistently, especially for rf1_ts.

**Impact:** 🟢 **LOW** - Likely okay but needs verification

---

## What's Actually Working vs Broken

### ✅ What Works
- JSON Schema structure is sound
- GPS data export is correct
- RMLD PPM export is correct
- AOC export is correct
- Image embedding works
- Timestamp format is correct

### ❌ What's Broken
- **Gimbal data**: Can't export (app doesn't have it)
- **gas_avg/gas_f1**: Not required in schema (should be)
- **Rangefinder**: Using wrong field (height_m vs rf1_m)
- **Speed**: Calculation doesn't match backend
- **Echo Server**: App doesn't listen to it

### ⚠️ What's Questionable
- POI threshold not exported
- Bore sight offsets may not be accessible
- Camera version info may not be available

---

## Root Cause Analysis

**Why did this happen?**

1. **Assumed REST API had everything** - Didn't verify that gimbal requires Echo Server
2. **Didn't cross-reference actual data flow** - Schema designed from spec, not from actual code
3. **Rushed to "completion"** - Focused on deliverables instead of validation
4. **No test data** - Can't validate schema without real export

---

## Required Fixes Before Phase 2

### Fix #1: Update Schema (REQUIRED)
```json
"rmld": [{
  "ts": number,
  "ppm": number,
  "avg": number,      // Make REQUIRED
  "f1": number,       // Make REQUIRED
  "status": number    // Make REQUIRED
}]

"metadata": {
  // Add:
  "ppm_threshold": number,  // POI auto-capture threshold
  "alarm_threshold": number // Alarm trigger threshold
}
```

### Fix #2: Fix Rangefinder Export (REQUIRED)
```dart
// Need to check if backend provides rf1_m in /sensors
// If not, we can't get raw rangefinder distance
// Current approach using height_m is WRONG
```

### Fix #3: Document Gimbal Limitation (REQUIRED)
**Options:**
1. **Accept limitation**: Export empty gimbal array, document why
2. **Add Echo Server**: Modify Flutter app to subscribe to Echo Server
3. **Add to REST API**: Modify backend to include gimbal in /sensors

**Recommendation:** Option 1 for Phase 1, Option 3 for Phase 2

### Fix #4: Speed Calculation (OPTIONAL)
**Options:**
1. Use backend's speed value (already in sensor data)
2. Keep simple calculation but document difference

**Recommendation:** Use backend's speed (it's already there!)

---

## Testing Protocol (MUST DO)

### Test #1: Create Real Export
1. Run Flutter app with real/mock backend
2. Create 1-minute recording
3. Export simulation package
4. Examine JSON output

### Test #2: Validate Against Schema
```bash
ajv validate -s schemas/simulation-package.schema.json -d test-export.json
```

### Test #3: Check Field Presence
```python
import json

with open('test-export.json') as f:
    data = json.load(f)

# Check critical fields
assert 'gas_avg' in data['sensors']['rmld'][0], "Missing gas_avg!"
assert 'gas_f1' in data['sensors']['rmld'][0], "Missing gas_f1!"
assert len(data['sensors']['gimbal']) >= 0, "Gimbal data check"
print(f"Gimbal points: {len(data['sensors']['gimbal'])}")  # Expect 0

# Check rangefinder
if data['sensors']['rangefinder']:
    print(f"Rangefinder: {data['sensors']['rangefinder'][0]}")
    # Verify dist_m looks reasonable
```

### Test #4: Size Verification
```bash
ls -lh test-export.json
# Should be 2-5 MB for 1-minute recording
```

---

## Revised Status

| Component | Original Status | Actual Status | Blocker? |
|-----------|----------------|---------------|----------|
| JSON Schema | ✅ Complete | 🟡 Needs fixes | No |
| Flutter Export | ✅ Complete | 🔴 Has bugs | **YES** |
| Gimbal Data | ✅ In schema | 🔴 Impossible | **YES** |
| Documentation | ✅ Complete | 🟡 Incomplete | No |

---

## Recommendation

### DO NOT PROCEED TO PHASE 2

**Required Actions:**

1. **Fix rangefinder export** (2 hours)
2. **Update schema** to require gas_avg/gas_f1 (30 min)
3. **Document gimbal limitation** (1 hour)
4. **Test with real data** (2 hours)
5. **Update all documentation** (1 hour)

**Total:** ~6-7 hours of fixes

### Alternative: Pause and Reassess

**Option A:** Fix issues now before Phase 2
**Option B:** Create minimal viable export (GPS + RMLD only)
**Option C:** Redesign to include Echo Server data

---

## Lessons Learned

1. ✅ **Always validate against actual code**, not specifications
2. ✅ **Test with real data** before claiming completion
3. ✅ **Check data flow end-to-end** (backend → network → frontend)
4. ✅ **Question assumptions** about what data is available
5. ✅ **User questions are valuable** - they catch oversights

---

**Status:** 🔴 Phase 1 NOT complete
**Next Step:** Fix critical gaps before proceeding
**Risk:** HIGH if we proceed without fixes

---

**Created:** 2025-10-06
**Severity:** CRITICAL
**Action Required:** IMMEDIATE
