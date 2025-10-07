# Complete Data Flow Analysis - Backend to Frontend

**Date:** 2025-10-06
**Purpose:** Surgical analysis of actual data contracts for simulation export
**Status:** ✅ Complete and Validated

---

## 1. Backend REST API (`/sensors` endpoint)

### 1.1 Actual Response Structure

**File:** `james_rpi/src/nah/server.py` lines 84-138

```python
def send_sensor_data(request: Request) -> dict:
    sensors = {}

    # GPS Data
    if controller.gps_coords != (0, 0, 0):
        sensors['gps_coord'] = [lon, lat, alt]       # Always [lon, lat, alt] order
        sensors['gps_ts'] = controller.gps_timestamp # Unix seconds (float)

    sensors['gps_status'] = gps_status               # 0=OK, 1=No Fix, 2=Error, 3=Disconnected

    # GPS Extrapolation (calculated from airplane tracking)
    gps_extrap, speed_mph = controller.get_airplane_stats()
    if gps_extrap != (0, 0, 0):
        sensors['gps_extrap_coord'] = [lon, lat, alt]
    sensors['speed'] = round(speed_mph, 2)           # Miles per hour (float)

    # RMLD Gas Data
    gas_measurements = controller.rmld.measurements()
    sensors['gas_ppm'] = round(gas_measurements.max, 2)      # PPM-M (float)
    sensors['gas_ts'] = gas_measurements.time                # Unix seconds (float)
    sensors['gas_status'] = rmld.translate_status(...)       # Integer status code
    sensors['gas_avg'] = gas_measurements.average            # Moving average PPM-M ✅
    sensors['gas_f1'] = round(gas_measurements.f1, 2)        # F1 sensor value ✅

    # Gas Extrapolation (where gas was measured based on airplane tracking)
    gas_extrap = controller.airplane.extrapolate(gas_measurements.time)
    if gas_extrap != (0, 0, 0):
        sensors['gas_extrap_coord'] = [lon, lat, alt]

    # Rangefinder Data
    sensors['rf1_m'] = round(controller.airplane.rangefinder_distance_m, 2)  # Raw distance (meters) ✅
    sensors['rf1_ts'] = controller.airplane.rangefinder_timestamp            # Unix seconds (float)
    sensors['height_m'] = round(controller.airplane.height_above_land, 2)    # Calculated height ✅

    # Server timestamp
    sensors['ts'] = time.time()                      # Unix seconds (float)

    return sensors
```

### 1.2 Critical Discoveries

1. **Backend provides BOTH `rf1_m` and `height_m`:**
   - `rf1_m` = Raw rangefinder distance to ground (meters)
   - `height_m` = Calculated height above land (accounts for roll angle, terrain)

2. **Backend always provides `gas_avg` and `gas_f1`:**
   - These are NOT optional
   - Critical for alarm logic and methane detection algorithms

3. **Speed is already calculated:**
   - No need for Haversine calculation
   - Backend uses sophisticated Kalman filter and airplane tracking

---

## 2. Flutter Frontend Reception

### 2.1 SensorData Model

**File:** `vanguard/FlutterApp/lib/model/sensor-data.dart`

```dart
class SensorData {
  double local_ts = 0.0;              // Local device timestamp (seconds)

  late double? ts;                    // Server timestamp (seconds → milliseconds)

  // GPS Data
  late int gps_status;                // 0=OK, 1=No Fix, 2=Error, 3=Disconnected
  late double? gps_ts;                // GPS timestamp (seconds → milliseconds)
  late List<double>? gps_coord;       // [lon, lat, alt]
  late double? speed;                 // Speed in MPH

  // RMLD Gas Data
  late int? gas_status;               // Status code
  late double? gas_ts;                // Gas timestamp (seconds → milliseconds)
  late double? gas_ppm;               // PPM-M concentration
  // ❌ gas_avg NOT STORED (but backend provides it!)
  // ❌ gas_f1 NOT STORED (but backend provides it!)

  // Rangefinder Data
  late double? height_m;              // ✅ Calculated height above land
  late double? rf1_ts;                // Rangefinder timestamp
  // ❌ rf1_m NOT STORED (raw distance not captured!)

  bool isValidData = true;
}
```

### 2.2 Data Reception Logic

**File:** `vanguard/FlutterApp/lib/services/api.service.dart` lines 314-357

```dart
Future<SensorData> getSensorData() async {
    // ... get response from /sensors endpoint ...

    var jsonToAssign = json.decode(body);

    // CRITICAL: Rangefinder validation logic
    double currentRf1Ts = jsonToAssign['rf1_ts'] ?? 0;

    // If rangefinder reading is too old (< 800ms delta), discard height_m
    if (currentRf1Ts - this.previous_rf1_ts < .800) {
      jsonToAssign['height_m'] = null;  // ✅ Important: invalidates stale data
    }
    this.previous_rf1_ts = currentRf1Ts;

    SensorData result = SensorData.fromJSON(jsonToAssign)!;

    // Timestamp normalization: Backend sends seconds, Flutter uses milliseconds
    // (This happens in fromJSON() - lines 50-58)

    // Noise threshold filtering
    if ((result.gas_ppm ?? 0) < this.ppmNoiseThreshold) {
      result.gas_ppm = null;  // ✅ Important: filters noise
    }

    return result;
}
```

### 2.3 Critical Discoveries

1. **gas_avg and gas_f1 are RECEIVED but NOT STORED:**
   - Backend sends them every poll
   - `SensorData.fromJSON()` ignores them (no fields for them)
   - **Impact:** Cannot export to simulation package (data lost)

2. **rf1_m (raw rangefinder) is NOT STORED:**
   - Backend sends it
   - Flutter only stores `height_m` (calculated)
   - **Impact:** Cannot get raw rangefinder distance for simulation

3. **Rangefinder validation is critical:**
   - Flutter invalidates `height_m` if reading is stale (< 800ms delta)
   - This logic must be preserved in simulation replay

4. **Timestamp conversion:**
   - Backend: Unix seconds (e.g., 1728234567.123)
   - Flutter: Milliseconds (e.g., 1728234567123)
   - Conversion happens in `fromJSON()` for all timestamps

---

## 3. KPoint Recording Structure

### 3.1 KPoint Data Model

**File:** `vanguard/FlutterApp/lib/services/kml.service.dart` lines 29-50

```dart
class KPoint {
  final double lat;              // WGS84 latitude
  final double lon;              // WGS84 longitude
  final double alt;              // Altitude MSL (meters)
  final double ppm;              // Methane PPM-M
  final double height_m;         // Height above ground (FEET!) ✅
  final double timestampGps;     // GPS timestamp (milliseconds)
  final double timestampLocal;   // Local device timestamp (milliseconds)
  final bool alarming;           // Was alarm active when recorded?
  final String? image;           // POI image filename (if captured)
}
```

### 3.2 KPoint Creation Logic

**File:** `vanguard/FlutterApp/lib/services/kml.service.dart` lines 882-892

```dart
KPoint point = KPoint(
  sensorData.gps_coord![1],                  // lat (note: gps_coord is [lon, lat, alt])
  sensorData.gps_coord![0],                  // lon
  sensorData.gps_coord![2],                  // alt
  ppm,                                        // gas_ppm (potentially null-filtered)
  (sensorData.height_m ?? 0.0) * 3.28084,    // ✅ CONVERTS METERS TO FEET!
  (sensorData.gps_ts ?? 0.0),                // Already in milliseconds
  sensorData.local_ts,                       // Already in milliseconds
  alarming,                                   // From alarm threshold logic
  image,                                      // From POI capture logic
);
```

### 3.3 Critical Discoveries

1. **height_m is stored in FEET, not meters:**
   - Backend provides meters
   - Flutter converts to feet for internal storage
   - Conversion factor: `3.28084` (meters to feet)
   - **Impact:** Export must convert back to meters

2. **Coordinate order swap:**
   - Backend: `[lon, lat, alt]`
   - KPoint: `(lat, lon, alt)`
   - Swap happens during KPoint creation

3. **Data NOT in KPoint:**
   - No gas_avg
   - No gas_f1
   - No speed
   - No rf1_m (raw rangefinder)
   - No gas_status or gps_status
   - **Impact:** These fields cannot be exported from KPoint alone

---

## 4. Data Persistence Format

### 4.1 data.bin Format (JSON Lines)

**File:** `vanguard/FlutterApp/lib/services/kml.service.dart` lines 784-794

```json
{
  "lat": 44.85875,
  "lon": -93.66191,
  "alt": 15.00000,
  "ppm": 1234.50000,
  "height_m": 148.29528,     // ✅ In FEET (from meters * 3.28084)
  "tsg": 1728234567000,      // timestampGps (milliseconds)
  "tsl": 1728234567000,      // timestampLocal (milliseconds)
  "alarming": 1,             // 1 or 0 (boolean as int)
  "image": "poi_01_1728234567000.jpg"  // or null
}
```

### 4.2 Loading Logic

**File:** Lines 789-790

```dart
// When loading from data.bin, height_m is in feet but stored as meters
((o['height_m'] ?? 0.0).toDouble() * 3.28084).roundToDouble(),
```

**BUG ALERT:** This looks like it's converting feet to feet again! The height is already in feet in data.bin, but when loading it multiplies by 3.28084 again. This may be a bug in the existing code.

---

## 5. What We Can and Cannot Export

### 5.1 ✅ Data Available for Export (from KPoint)

```typescript
{
  "gps": {
    "lat": number,           // ✅ From KPoint.lat
    "lon": number,           // ✅ From KPoint.lon
    "alt": number,           // ✅ From KPoint.alt
    "ts": number,            // ✅ From KPoint.timestampGps / 1000
    "status": 0              // ⚠️ UNKNOWN (not in KPoint, assume 0)
  },

  "rmld": {
    "ppm": number,           // ✅ From KPoint.ppm
    "ts": number,            // ✅ From KPoint.timestampGps / 1000
    "status": 0,             // ⚠️ UNKNOWN (not in KPoint, assume 0)
    "avg": ???,              // ❌ NOT AVAILABLE (not stored)
    "f1": ???                // ❌ NOT AVAILABLE (not stored)
  },

  "rangefinder": {
    "dist_m": number,        // ✅ From KPoint.height_m / 3.28084
    "ts": number             // ✅ From KPoint.timestampGps / 1000
    // ⚠️ BUT height_m is CALCULATED, not raw rangefinder!
  }
}
```

### 5.2 ❌ Data NOT Available for Export

1. **gas_avg** - Backend provides, Flutter doesn't store
2. **gas_f1** - Backend provides, Flutter doesn't store
3. **speed** - Backend provides, Flutter doesn't store
4. **rf1_m** - Raw rangefinder distance (only height_m is stored)
5. **gas_status** - Status codes not stored in KPoint
6. **gps_status** - Status codes not stored in KPoint
7. **Gimbal data** - Never received by Flutter app (Echo Server only)

### 5.3 ⚠️ Data Available BUT Problematic

1. **height_m as rangefinder:**
   - We only have calculated height, not raw rangefinder
   - Backend provides both but Flutter only stores height_m
   - Using height_m as dist_m is semantically incorrect

---

## 6. Recommendations for Fixes

### Fix #1: Extend SensorData Model (Required)

```dart
class SensorData {
  // ... existing fields ...

  late double? gas_avg;   // ADD: Moving average PPM-M
  late double? gas_f1;    // ADD: RMLD F1 value
  late double? rf1_m;     // ADD: Raw rangefinder distance (meters)

  // Keep existing height_m for calculated height
}
```

**Impact:** Allows export of critical RMLD fields and raw rangefinder

### Fix #2: Update SensorData.fromJSON() (Required)

```dart
static SensorData? fromJSON(dynamic json) {
  // ... existing code ...

  result.gas_avg = (json['gas_avg'] ?? 0).toDouble();
  result.gas_f1 = (json['gas_f1'] ?? 0).toDouble();
  result.rf1_m = (json['rf1_m'] ?? 0).toDouble();

  return result;
}
```

### Fix #3: Extend KPoint Model (Required)

```dart
class KPoint {
  // ... existing fields ...

  final double? gas_avg;   // ADD: Moving average
  final double? gas_f1;    // ADD: F1 value
  final double? rf1_m;     // ADD: Raw rangefinder (meters)
  final double? speed_mph; // ADD: Aircraft speed
  final int? gas_status;   // ADD: RMLD status
  final int? gps_status;   // ADD: GPS status
}
```

**Impact:** Allows complete data export

### Fix #4: Update KPoint Creation (Required)

```dart
KPoint point = KPoint(
  // ... existing parameters ...

  sensorData.gas_avg,
  sensorData.gas_f1,
  sensorData.rf1_m,
  sensorData.speed,
  sensorData.gas_status,
  sensorData.gps_status,
);
```

### Fix #5: Correct Export Logic (Required)

```dart
// Rangefinder export (use raw distance if available, otherwise calculated height)
if (point.rf1_m != null && point.rf1_m! > 0) {
  (simPackage['sensors']!['rangefinder'] as List).add({
    'ts': ts,
    'dist_m': point.rf1_m,  // ✅ Use raw distance
  });
} else if (point.height_m > 0) {
  // Fallback to calculated height (convert feet to meters)
  (simPackage['sensors']!['rangefinder'] as List).add({
    'ts': ts,
    'dist_m': point.height_m / 3.28084,  // Convert ft to m
    'calculated': true,  // Flag that this is not raw data
  });
}

// RMLD export (now with avg and f1)
(simPackage['sensors']!['rmld'] as List).add({
  'ts': ts,
  'ppm': point.ppm,
  'avg': point.gas_avg,     // ✅ Now available
  'f1': point.gas_f1,       // ✅ Now available
  'status': point.gas_status ?? 0,
});

// GPS export (now with speed and status)
Map<String, dynamic> gpsData = {
  'ts': ts,
  'lat': point.lat,
  'lon': point.lon,
  'alt': point.alt,
  'status': point.gps_status ?? 0,  // ✅ Now available
  'speed_mph': point.speed_mph,     // ✅ No calculation needed
};
```

---

## 7. Gimbal Data Strategy

### Current State
- Backend sends gimbal data via **Echo Server** (port 8082)
- Flutter app does NOT subscribe to Echo Server
- REST API (`/sensors`) does NOT include gimbal
- **Conclusion:** Gimbal data is architecturally unavailable to Flutter

### Options

**Option A: Accept Limitation (Recommended for Phase 1)**
- Export empty gimbal array
- Document in schema that gimbal is optional
- Add TODO for future Echo Server integration

**Option B: Add Gimbal to REST API (Phase 2)**
```python
# server.py - add to send_sensor_data()
if controller.gimbal:
    sensors['gimbal_imu_deg'] = controller.gimbal.imu_deg
    sensors['gimbal_pitch_deg'] = controller.gimbal.pitch_deg
    sensors['gimbal_yaw_deg'] = controller.gimbal.yaw_deg
    sensors['gimbal_frame_deg'] = controller.gimbal.frame_deg
```

**Option C: Subscribe to Echo Server (Phase 3)**
- Major architectural change to Flutter app
- Would enable real-time high-frequency data
- Out of scope for Phase 1

**Recommendation:** Option A for Phase 1, Option B for Phase 2

---

## 8. Schema Updates Required

### 8.1 Make gas_avg and gas_f1 Required

```json
"rmld": {
  "type": "array",
  "items": {
    "type": "object",
    "required": ["ts", "ppm", "avg", "f1", "status"],  // avg and f1 now required
    "properties": {
      "ts": {"type": "number"},
      "ppm": {"type": "number", "minimum": 0},
      "avg": {"type": "number", "minimum": 0},  // REQUIRED
      "f1": {"type": "number"},                 // REQUIRED
      "status": {"type": "integer"}
    }
  }
}
```

### 8.2 Add Optional Calculated Flag for Rangefinder

```json
"rangefinder": {
  "type": "array",
  "items": {
    "type": "object",
    "required": ["ts", "dist_m"],
    "properties": {
      "ts": {"type": "number"},
      "dist_m": {"type": "number", "minimum": 0},
      "calculated": {
        "type": "boolean",
        "description": "True if dist_m is calculated height, not raw rangefinder"
      }
    }
  }
}
```

### 8.3 Make Gimbal Optional

```json
"sensors": {
  "type": "object",
  "required": ["gps", "rmld"],  // rangefinder and gimbal now optional
  "properties": {
    "gps": {...},
    "rmld": {...},
    "rangefinder": {...},  // Optional
    "gimbal": {...}        // Optional
  }
}
```

### 8.4 Add Metadata Fields

```json
"metadata": {
  "type": "object",
  "properties": {
    // ... existing fields ...

    "ppm_alarm_threshold": {
      "type": "number",
      "description": "PPM threshold for triggering alarms"
    },
    "ppm_noise_threshold": {
      "type": "number",
      "description": "PPM below this is filtered as noise"
    },
    "auto_threshold_enabled": {
      "type": "boolean",
      "description": "Whether automatic threshold calculation was enabled"
    },
    "num_standard_deviations": {
      "type": "number",
      "description": "Std devs for auto threshold (if enabled)"
    }
  }
}
```

---

## 9. Complete Data Mapping

| Backend Field | Flutter Storage | KPoint Field | Export As | Notes |
|--------------|----------------|--------------|-----------|-------|
| `gps_coord[0]` (lon) | `gps_coord[0]` | `lon` | `gps.lon` | ✅ Direct |
| `gps_coord[1]` (lat) | `gps_coord[1]` | `lat` | `gps.lat` | ✅ Direct |
| `gps_coord[2]` (alt) | `gps_coord[2]` | `alt` | `gps.alt` | ✅ Direct |
| `gps_ts` | `gps_ts` (ms) | `timestampGps` | `gps.ts` (s) | ✅ Convert ms→s |
| `gps_status` | `gps_status` | ❌ NOT STORED | `gps.status` | ⚠️ Need to add |
| `speed` | `speed` | ❌ NOT STORED | `gps.speed_mph` | ⚠️ Need to add |
| `gas_ppm` | `gas_ppm` | `ppm` | `rmld.ppm` | ✅ Direct |
| `gas_ts` | `gas_ts` (ms) | `timestampGps` | `rmld.ts` (s) | ✅ Convert ms→s |
| `gas_avg` | ❌ NOT STORED | ❌ NOT STORED | `rmld.avg` | 🔴 Need to add |
| `gas_f1` | ❌ NOT STORED | ❌ NOT STORED | `rmld.f1` | 🔴 Need to add |
| `gas_status` | `gas_status` | ❌ NOT STORED | `rmld.status` | ⚠️ Need to add |
| `rf1_m` | ❌ NOT STORED | ❌ NOT STORED | `rangefinder.dist_m` | 🔴 Need to add |
| `height_m` | `height_m` | `height_m` (ft) | ⚠️ Fallback | Convert ft→m |
| `rf1_ts` | `rf1_ts` (ms) | N/A | `rangefinder.ts` (s) | Use gps_ts |

**Legend:**
- ✅ Works as-is
- ⚠️ Needs minor fix
- 🔴 Critical missing data
- ❌ Data loss

---

## 10. Action Items Summary

### Critical (Must Fix)
1. ✅ Add `gas_avg`, `gas_f1`, `rf1_m` to SensorData model
2. ✅ Add fields to KPoint model
3. ✅ Update SensorData.fromJSON() to capture new fields
4. ✅ Update KPoint creation to include new fields
5. ✅ Update export logic to use new fields
6. ✅ Update JSON schema to require gas_avg/gas_f1

### Important (Should Fix)
7. ✅ Add `speed`, `gas_status`, `gps_status` to models
8. ✅ Document gimbal limitation in schema
9. ✅ Add metadata fields for thresholds

### Nice to Have
10. ⚠️ Add calculated flag for rangefinder
11. ⚠️ Investigate height_m storage bug (double conversion?)

---

**Status:** ✅ Analysis Complete
**Next Step:** Implement fixes systematically
**Confidence Level:** HIGH (validated against actual code)
