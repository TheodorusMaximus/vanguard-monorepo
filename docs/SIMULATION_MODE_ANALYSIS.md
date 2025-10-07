# Full Simulation Mode - Technical Analysis & Requirements

**Date:** 2025-10-06
**Project:** Vanguard Methane Detection System
**Purpose:** Design specification for creating a full simulation/demo mode using exported data

---

## Executive Summary

This document analyzes the complete data flow between the NAH Python backend (james_rpi) and the Vanguard Flutter app to design a simulation system that can:
1. Export real flight data in multiple formats (KMZ, CSV, PDF, images)
2. Replay that exported data to simulate live operations for demos
3. Provide a "faucet" that feeds the Flutter app realistic data streams

---

## 1. Current Data Architecture

### 1.1 Backend → Frontend Communication Channels

The system uses **two independent communication protocols**:

#### **Channel 1: REST API (Port 8081)**
**Server:** `EndpointsServer` (Pyramid framework)
**Polling Frequency:** Configurable (default 1000ms)
**Used For:** Primary sensor data polling, configuration, reports

**Key Endpoints:**

1. **GET `/sensors`** - Primary sensor data endpoint
   ```python
   Response Schema:
   {
     "gps_coord": [lon, lat, alt],        # WGS84 coordinates
     "gps_ts": float,                      # Unix timestamp (seconds)
     "gps_status": int,                    # 0=OK, 1=No Fix, 2=Error, 3=Disconnected
     "gps_extrap_coord": [lon, lat, alt],  # Extrapolated position
     "speed": float,                        # Speed in MPH

     "gas_ppm": float,                     # Methane reading (PPM-M)
     "gas_ts": float,                      # Gas measurement timestamp
     "gas_status": int,                    # 0=OK, 1=Error, 2=Self Test, 4=Test Error, 8=Not Connected, 16=Stopped
     "gas_avg": float,                     # Moving average of gas
     "gas_f1": float,                      # RMLD F1 value
     "gas_extrap_coord": [lon, lat, alt],  # Extrapolated gas position

     "rf1_m": float,                       # Rangefinder distance (meters)
     "rf1_ts": float,                      # Rangefinder timestamp
     "height_m": float,                    # Calculated height above ground

     "ts": float                           # Server timestamp
   }
   ```

2. **GET `/version`** - Pod version information
   ```python
   {
     "version": str,                       # NAH software version
     "pod_designation": str,               # Pod identifier
     "runtime_hours": float,               # Total pod runtime
     "ts": float                           # Timestamp
   }
   ```

3. **GET `/report.zip`** - Download complete flight data package
   - Returns: ZIP file containing all KMZ files, BZ2 compressed CSV logs, and application logs
   - Triggers: `Report.generate()` which packages:
     - All historical KMZ files from report history
     - BZ2 compressed CSV logs (GPS, RMLD, gimbal, rangefinder)
     - Application logs

4. **PATCH `/settings`** - Update pod settings (bidirectional)

5. **GET `/shutdown`** - Initiate pod shutdown

6. **GET `/init_selftest`** - Start RMLD self-test

7. **GET `/delete_report_data`** - Clear all pod reports

#### **Channel 2: Echo Server (Port 8082)**
**Server:** Trio async TCP server
**Protocol:** JSON lines over TCP
**Protocol Version:** 2
**Used For:** Real-time streaming of high-frequency sensor data

**Message Types:**

1. **Server** (initial handshake)
   ```json
   {
     "type": "Server",
     "sw_version": "1.6.1.dev1",
     "protocol": 2,
     "time": 1728234567.123
   }
   ```

2. **PPMM** (methane data, ~10Hz)
   ```json
   {
     "type": "PPMM",
     "ppmm": 1234.5,
     "status": 0,
     "time": 1728234567.123
   }
   ```

3. **GPS** (position data, ~1Hz)
   ```json
   {
     "type": "GPS",
     "lat": 44.858749,
     "lon": -93.661911,
     "alt": 15.0,
     "gps_time": 1728234567,
     "status": 0,
     "time": 1728234567.123
   }
   ```

4. **RF** (rangefinder, ~1Hz)
   ```json
   {
     "type": "RF",
     "id": 1,
     "dist_m": 45.3,
     "time": 1728234567.123
   }
   ```

5. **Angle** (gimbal orientation)
   ```json
   {
     "type": "Angle",
     "imu_deg": 12.3456,
     "imu_pitch_deg": -2.1234,
     "imu_yaw_deg": 178.9012,
     "frame_deg": 12.0000,
     "time": 1728234567.123
   }
   ```

---

## 2. Data Export Formats

The Flutter app exports data in a comprehensive package containing multiple formats:

### 2.1 Export Package Structure

```
vanguard-data-YYYY_MM_DD-HHmmss.zip
├── vanguard-data-YYYY_MM_DD-HHmmss.kmz     # Google Earth visualization
├── vanguard-data-YYYY_MM_DD-HHmmss.csv     # Raw sensor data
├── pod-info.txt                             # Pod metadata
└── Data Interpretation Guide - Falcon-XL Methane.pdf
```

### 2.2 KMZ Format (Compressed KML)

**Internal Structure:**
```
doc.kml                                      # Main KML document
icons/
  ├── red-pushpin.png                       # AOC marker icon
  └── vanguard-logo-white.png               # Branding overlay
images/
  ├── poi_01_<timestamp>.jpg                # Auto-captured high PPM images
  ├── poi_02_<timestamp>.jpg
  └── aoc_<id>_<timestamp>.jpg              # Manually captured AOC images
```

**KML Contents:**
- **Document Description:** Pod version, runtime, bore sight settings, connection status, flight time range
- **Flight Path LineString(s):** Raw GPS coordinates with altitude
- **Gas Measurement LineString(s):** GPS coordinates with PPM-M as altitude (for 3D visualization)
- **Points of Interest (POI):** Auto-captured when PPM exceeds threshold
  - Includes: PPM value, timestamp, coordinates, camera image
- **Areas of Concern (AOC):** Manually marked by operator
  - Includes: Checklist items, description, coordinates, multiple images
- **Screen Overlay:** Vanguard logo

**Key Features:**
- Splits LineStrings when exceeding `maxCoordsPerLineString` (default 28,800 coordinates)
- Filters out invalid GPS coordinates (0, 0, 0)
- Supports multi-segment flights (stop/resume recording)
- Images embedded with relative paths

### 2.3 CSV Format

**Schema:**
```csv
Longitude,Latitude,Altitude,PPM-M,AGL (ft),Time (Device),Unix Time (Device),Time (GPS),Unix Time (GPS),Reference
```

**Columns:**
- **Longitude/Latitude:** WGS84 coordinates (order configurable)
- **Altitude:** Meters MSL
- **PPM-M:** Methane concentration in parts per million-meters
- **AGL (ft):** Height above ground level in feet (from rangefinder + roll angle)
- **Time (Device):** ISO 8601 UTC timestamp from device
- **Unix Time (Device):** Milliseconds since epoch (device)
- **Time (GPS):** ISO 8601 UTC timestamp from GPS
- **Unix Time (GPS):** Milliseconds since epoch (GPS)
- **Reference:** "POI #" or "AOC #" identifier if applicable

**Data Processing:**
- All segments flattened into single CSV
- Invalid GPS coordinates (0,0,0) filtered out
- POI and AOC references cross-linked
- Height data only included when valid (rf1_ts delta < 800ms)

### 2.4 pod-info.txt Format

**Contents:**
```
Generated on: Oct 06, 2025 14:32:10
API Connected when generated:    Yes
Camera Connected when generated: Yes

Vanguard Pod Information

version: 1.6.1.dev1
pod_designation: Pod Alpha
runtime_hours: 245.7
ts: 1728234567.123

Camera (Last Known Information)

version: 1.2.3
pod_designation: Pod Alpha Camera
runtime_hours: 240.1

Bore Sight Settings

12 clicks right
3 clicks down
```

---

## 3. Internal Data Persistence

### 3.1 Backend (Python)

**Report System:**
- **Location:** `reports/report <id> YYYY-MM-DD HH-MM-SS/`
- **Contents:** KMZ files, BZ2 compressed CSVs
- **Retention:** Configurable `max_report_history` (default 100)

**CSV Data Loggers (BZ2 compressed):**
1. `gps_data.csv.bz2` - GPS coordinates, mode, timestamps
2. `rmld_data.csv.bz2` - RMLD methane readings with time offset applied
3. `gimbal_data.csv.bz2` - Gimbal angles, motor stats, power
4. `rangefinder_data.csv.bz2` - Distance measurements

### 3.2 Frontend (Flutter)

**Recording Storage:**
```
<ApplicationSupportDirectory>/recordings/kml/<timestamp>/
├── data.bin                    # Serialized KPoint data (JSON lines)
├── aoc_data.bin               # Serialized AOC metadata (JSON)
├── kmz_data/
│   ├── doc.kml
│   ├── icons/
│   └── images/
└── output/                     # Generated on save
    ├── vanguard-data-*.kmz
    ├── vanguard-data-*.csv
    ├── pod-info.txt
    └── *.pdf
```

**data.bin Format (JSON Lines):**
```json
{"lat":44.85875,"lon":-93.66191,"alt":15.00000,"ppm":1234.50000,"tsg":1728234567000,"tsl":1728234567000,"alarming":1,"image":"poi_01_1728234567000.jpg"}
{"lat":44.85880,"lon":-93.66195,"alt":15.00000,"ppm":1150.00000,"tsg":1728234568000,"tsl":1728234568000,"alarming":0,"image":null}
--- SEGMENT ---
{"lat":44.86000,"lon":-93.66300,"alt":15.00000,"ppm":850.00000,"tsg":1728234600000,"tsl":1728234600000,"alarming":0,"image":null}
```

**aoc_data.bin Format (JSON Array):**
```json
[
  {
    "id": "AOC 1",
    "lat": 44.858749,
    "lon": -93.661911,
    "alt": 15.0,
    "timestampGps": 1728234567000,
    "timestampLocal": 1728234567000,
    "checkedItems": ["Leak Detected", "Requires Repair"],
    "description": "Large methane plume near pipeline junction",
    "images": ["aoc_AOC 1_1728234567000_1.jpg", "aoc_AOC 1_1728234567000_2.jpg"]
  }
]
```

---

## 4. Mock Data Infrastructure (Existing)

The backend already has mock implementations for testing:

### 4.1 MockRMLD
- **Location:** `james_rpi/src/nah/rmld/mock_rmld.py`
- **Behavior:** Generates sinusoidal methane data (0-1000 PPM-M)
- **Rate:** 5 samples/second (configurable via `MOCK_SAMPLES_PER_S`)
- **Features:**
  - Self-test simulation
  - Moving average calculation
  - F1 value with random variation
  - Echo server integration

### 4.2 MockGPSThread
- **Location:** `james_rpi/src/nah/read_gps.py`
- **Behavior:** Can replay GPS data from file
- **Features:**
  - Time offset simulation
  - Status state management
  - Echo server integration

### 4.3 MockRangefinder
- **Location:** `james_rpi/src/nah/rangefinder/mock_rf.py`
- **Behavior:** Generates simulated distance data

### 4.4 Flutter Mock Data
- **Location:** `vanguard/FlutterApp/lib/services/api.service.dart`
- **Lines:** 502-568
- **Format:** Hardcoded JSON strings in array
- **Data:** 66 sample points around Minnesota coordinates
- **Activation:** `Environment.testing` flag

---

## 5. Simulation Mode Requirements

### 5.1 Core Objectives

1. **Demo Mode:** Run realistic flight simulations for demonstrations without hardware
2. **Replay Capability:** Use exported data as input to recreate actual flights
3. **Two-Way Flow:** Export real data → Reload for simulation
4. **Testing:** Validate app behavior with known data sets
5. **Training:** Allow operators to practice with realistic scenarios

### 5.2 Functional Requirements

#### FR-1: Export Data in Simulation Format
- **Input:** Completed flight recording from Flutter app
- **Output:** Simulation-ready package containing:
  - Time-series sensor data (GPS, PPM, rangefinder, gimbal)
  - AOC markers with metadata
  - Camera images with timestamps
  - Pod configuration/metadata
- **Format:** JSON or binary format optimized for replay

#### FR-2: Backend Simulation Server
- **Mode:** `--simulate <data-package>` command-line flag
- **Behavior:**
  - Loads exported data package
  - Replays data streams via both REST API and Echo Server
  - Maintains temporal relationships between sensors
  - Serves camera images at correct timestamps
- **Time Control:**
  - Real-time (1x speed)
  - Accelerated (2x, 5x, 10x)
  - Pause/Resume capability
  - Jump to timestamp

#### FR-3: Frontend Simulation Mode
- **Detection:** Auto-detect when connected to simulation backend
- **UI Indicators:**
  - "SIMULATION MODE" banner
  - Timeline scrubber for playback control
  - Speed control (1x, 2x, 5x)
- **Recording:** Disable or clearly mark simulated recordings

#### FR-4: Data Fidelity
- **Sensor Synchronization:** Maintain original timing relationships
- **Coordinate Accuracy:** Preserve GPS precision
- **Image Alignment:** Serve images at correct gas_ts timestamps
- **State Consistency:** Replicate status changes (GPS fix, self-tests)

#### FR-5: Looping and Scenarios
- **Loop Mode:** Continuously replay flight data
- **Scenario Library:** Pre-packaged demo flights
- **Editing:** Modify PPM values, inject anomalies

---

## 6. Proposed Implementation Architecture

### 6.1 Data Format: Simulation Package

**File:** `vanguard-sim-YYYY_MM_DD-HHmmss.json`

```json
{
  "metadata": {
    "version": "1.0",
    "created_at": "2025-10-06T14:32:10Z",
    "pod_designation": "Pod Alpha",
    "pod_version": "1.6.1.dev1",
    "camera_version": "1.2.3",
    "runtime_hours": 245.7,
    "bore_sight": [12, -3],
    "flight_duration_sec": 1847,
    "start_time": 1728234000.0,
    "end_time": 1728235847.0
  },

  "sensors": {
    "gps": [
      {
        "ts": 1728234000.123,
        "lat": 44.858749,
        "lon": -93.661911,
        "alt": 15.0,
        "status": 0,
        "speed_mph": 42.5
      }
    ],

    "rmld": [
      {
        "ts": 1728234000.123,
        "ppm": 1234.5,
        "avg": 1200.3,
        "f1": 10.23,
        "status": 0
      }
    ],

    "rangefinder": [
      {
        "ts": 1728234000.123,
        "dist_m": 45.3
      }
    ],

    "gimbal": [
      {
        "ts": 1728234000.123,
        "imu_deg": 12.3456,
        "imu_pitch_deg": -2.1234,
        "imu_yaw_deg": 178.9012,
        "frame_deg": 12.0000
      }
    ]
  },

  "events": {
    "poi": [
      {
        "ts": 1728234567.123,
        "lat": 44.858749,
        "lon": -93.661911,
        "alt": 15.0,
        "ppm": 2456.7,
        "image": "poi_01_1728234567123.jpg"
      }
    ],

    "aoc": [
      {
        "id": "AOC 1",
        "ts": 1728234567.123,
        "lat": 44.858749,
        "lon": -93.661911,
        "alt": 15.0,
        "checked_items": ["Leak Detected"],
        "description": "Large plume",
        "images": ["aoc_1_1.jpg", "aoc_1_2.jpg"]
      }
    ],

    "segments": [
      {"start_ts": 1728234000.0, "end_ts": 1728234500.0},
      {"start_ts": 1728234600.0, "end_ts": 1728235847.0}
    ]
  },

  "images": {
    "poi_01_1728234567123.jpg": "<base64-encoded-image>",
    "aoc_1_1.jpg": "<base64-encoded-image>"
  }
}
```

**Alternative: Binary Format**
For larger datasets, use a binary format:
- **Container:** MessagePack or Protocol Buffers
- **Compression:** gzip or bzip2
- **Images:** Store separately, reference by path

### 6.2 Backend Simulation Mode

**New Module:** `james_rpi/src/nah/simulation.py`

```python
class SimulationDataSource:
    """Loads and manages simulation data package."""

    def __init__(self, data_file: Path):
        self.data = self._load_data(data_file)
        self.start_time = self.data['metadata']['start_time']
        self.end_time = self.data['metadata']['end_time']
        self.current_time = self.start_time
        self.playback_speed = 1.0
        self.paused = False

    def get_sensor_data(self, sensor_type: str, timestamp: float) -> dict:
        """Return sensor data at given timestamp (interpolated if needed)."""

    def get_image(self, filename: str) -> bytes:
        """Return camera image by filename."""

class SimulatedRMLD(Device):
    """Replays RMLD data from simulation package."""

    def __init__(self, data_source: SimulationDataSource, echo_server: EchoServer):
        self.data_source = data_source

    def tick(self, wait: WaitFn):
        current_data = self.data_source.get_sensor_data('rmld', self.data_source.current_time)
        # Feed to echo server and REST API

class SimulatedGPSThread(GPSThread):
    """Replays GPS data from simulation package."""
    # Similar structure to SimulatedRMLD

class SimulationController:
    """Manages simulation playback state."""

    def __init__(self, data_file: Path):
        self.data_source = SimulationDataSource(data_file)
        self.rmld = SimulatedRMLD(self.data_source, echo_server)
        self.gps = SimulatedGPSThread(self.data_source, echo_server)
        self.time_controller = TimeController(self.data_source)

    def play(self):
        """Start/resume playback."""

    def pause(self):
        """Pause playback."""

    def set_speed(self, multiplier: float):
        """Set playback speed (1.0 = real-time)."""

    def seek(self, timestamp: float):
        """Jump to specific timestamp."""

    def loop(self, enabled: bool):
        """Enable/disable looping."""
```

**Main Entry Point:**
```python
# src/nah/main.py
def main(name: str) -> None:
    args = parse_cmd_line_args()

    if args.simulate:
        # Simulation mode
        sim_controller = SimulationController(args.simulate)
        controller_thread = sim_controller.start()
    else:
        # Normal hardware mode
        controller_thread = ControllerThread(args, report, echo_server)
```

**New Endpoints:**
```python
# Simulation control endpoints
@view_config(route_name='sim_play', request_method='POST')
def sim_play(request: Request) -> Response:
    controller: SimulationController = request.registry.settings['controller']
    controller.play()
    return Response(b'Simulation playing', status=200)

@view_config(route_name='sim_pause', request_method='POST')
def sim_pause(request: Request) -> Response:
    # ...

@view_config(route_name='sim_speed', request_method='POST')
def sim_speed(request: Request) -> Response:
    speed = request.json_body.get('speed', 1.0)
    # ...

@view_config(route_name='sim_seek', request_method='POST')
def sim_seek(request: Request) -> Response:
    timestamp = request.json_body.get('timestamp')
    # ...
```

### 6.3 Frontend Changes

**Simulation Detection:**
```dart
// lib/services/api.service.dart
class API {
  bool isSimulationMode = false;

  Future<void> _checkApiConnectivity() async {
    // ... existing code ...

    if (response.statusCode == 200) {
      final versionInfo = json.decode(response.body);

      // Check for simulation flag in version endpoint
      if (versionInfo.containsKey('simulation_mode')) {
        this.isSimulationMode = versionInfo['simulation_mode'];
      }
    }
  }
}
```

**UI Indicator:**
```dart
// lib/home.component.dart
Widget build(BuildContext context) {
  return Stack(
    children: [
      // ... existing UI ...

      if (API.instance.isSimulationMode)
        Positioned(
          top: 0,
          left: 0,
          right: 0,
          child: Container(
            color: Colors.orange,
            padding: EdgeInsets.all(8),
            child: Text(
              'SIMULATION MODE',
              style: TextStyle(color: Colors.white, fontWeight: FontWeight.bold),
              textAlign: TextAlign.center,
            ),
          ),
        ),
    ],
  );
}
```

**Playback Controls (Optional):**
```dart
// lib/components/simulation-controls.component.dart
class SimulationControls extends StatefulWidget {
  Widget build(BuildContext context) {
    return Row(
      children: [
        IconButton(icon: Icon(Icons.play_arrow), onPressed: _play),
        IconButton(icon: Icon(Icons.pause), onPressed: _pause),
        DropdownButton<double>(
          value: _speed,
          items: [
            DropdownMenuItem(value: 1.0, child: Text('1x')),
            DropdownMenuItem(value: 2.0, child: Text('2x')),
            DropdownMenuItem(value: 5.0, child: Text('5x')),
          ],
          onChanged: _setSpeed,
        ),
        Slider(
          value: _currentTime,
          min: _startTime,
          max: _endTime,
          onChanged: _seek,
        ),
      ],
    );
  }
}
```

### 6.4 Export to Simulation Format

**New Service Method:**
```dart
// lib/services/kml.service.dart
class KML {
  Future<String?> exportSimulationPackage() async {
    if (this.recording == null || this.recordPath == null) {
      return null;
    }

    Map<String, dynamic> simPackage = {
      'metadata': {
        'version': '1.0',
        'created_at': DateTime.now().toUtc().toIso8601String(),
        // ... pod info ...
      },
      'sensors': {
        'gps': [],
        'rmld': [],
        'rangefinder': [],
      },
      'events': {
        'poi': [],
        'aoc': this.aocItems.map((aoc) => aoc.toJson()).toList(),
        'segments': [],
      },
      'images': {},
    };

    // Flatten all segments and convert KPoints to sensor data
    for (var segment in this.recording!) {
      int segmentStartIdx = simPackage['sensors']['gps'].length;

      for (var point in segment) {
        // Add GPS data
        simPackage['sensors']['gps'].add({
          'ts': point.timestampGps / 1000,
          'lat': point.lat,
          'lon': point.lon,
          'alt': point.alt,
          'status': 0,
        });

        // Add RMLD data
        simPackage['sensors']['rmld'].add({
          'ts': point.timestampGps / 1000,
          'ppm': point.ppm,
          'status': 0,
        });

        // Add rangefinder if available
        if (point.height_m > 0) {
          simPackage['sensors']['rangefinder'].add({
            'ts': point.timestampGps / 1000,
            'dist_m': point.height_m / 3.28084,  // Convert ft back to m
          });
        }

        // Add POI if this point has an image
        if (point.image != null) {
          File imageFile = File('${this.recordPath}/kmz_data/images/${point.image}');
          String base64Image = base64Encode(await imageFile.readAsBytes());

          simPackage['events']['poi'].add({
            'ts': point.timestampGps / 1000,
            'lat': point.lat,
            'lon': point.lon,
            'alt': point.alt,
            'ppm': point.ppm,
            'image': point.image,
          });

          simPackage['images'][point.image!] = base64Image;
        }
      }

      int segmentEndIdx = simPackage['sensors']['gps'].length - 1;
      if (segmentEndIdx >= segmentStartIdx) {
        double segmentStartTime = simPackage['sensors']['gps'][segmentStartIdx]['ts'];
        double segmentEndTime = simPackage['sensors']['gps'][segmentEndIdx]['ts'];
        simPackage['events']['segments'].add({
          'start_ts': segmentStartTime,
          'end_ts': segmentEndTime,
        });
      }
    }

    // Load AOC images
    for (var aoc in this.aocItems) {
      for (var imageName in aoc.images) {
        File imageFile = File('${this.recordPath}/kmz_data/images/$imageName');
        if (await imageFile.exists()) {
          String base64Image = base64Encode(await imageFile.readAsBytes());
          simPackage['images'][imageName] = base64Image;
        }
      }
    }

    // Save to file
    String timestamp = DateFormat('yyyy_MM_dd-HHmmss').format(DateTime.now());
    File simFile = File('${this.recordPath}/output/vanguard-sim-$timestamp.json');
    await simFile.writeAsString(json.encode(simPackage));

    return simFile.path;
  }
}
```

---

## 7. Implementation Phases

### Phase 1: Data Export Enhancement (1-2 weeks)
- [ ] Design simulation package JSON schema
- [ ] Implement `exportSimulationPackage()` in Flutter
- [ ] Add export button to UI
- [ ] Test export with sample flights
- [ ] Validate JSON structure and completeness

### Phase 2: Backend Simulation Infrastructure (2-3 weeks)
- [ ] Create `SimulationDataSource` class
- [ ] Implement `SimulatedRMLD` device
- [ ] Implement `SimulatedGPSThread`
- [ ] Implement `SimulatedRangefinder`
- [ ] Implement `SimulatedGimbal`
- [ ] Add `--simulate` CLI flag
- [ ] Ensure temporal synchronization
- [ ] Test with exported data

### Phase 3: Playback Control (1-2 weeks)
- [ ] Implement `TimeController` for playback
- [ ] Add REST endpoints for playback control
- [ ] Support speed adjustment (1x, 2x, 5x, 10x)
- [ ] Add pause/resume functionality
- [ ] Implement seek capability
- [ ] Add loop mode
- [ ] Test timing accuracy

### Phase 4: Frontend Simulation Mode (1-2 weeks)
- [ ] Add simulation mode detection
- [ ] Display "SIMULATION MODE" banner
- [ ] Add playback control UI (optional)
- [ ] Disable/mark simulated recordings
- [ ] Test user experience
- [ ] Handle edge cases (disconnection, errors)

### Phase 5: Image Serving (1 week)
- [ ] Implement camera image serving from simulation data
- [ ] Align images with `gas_ts` timestamps
- [ ] Test POI and AOC image display
- [ ] Optimize image loading performance

### Phase 6: Scenario Library (1 week)
- [ ] Create 3-5 demo scenarios
- [ ] Package pre-made simulation files
- [ ] Add scenario selector UI
- [ ] Document scenario use cases

### Phase 7: Testing & Polish (1-2 weeks)
- [ ] End-to-end testing
- [ ] Performance optimization
- [ ] Documentation
- [ ] User training materials
- [ ] Demo preparation

---

## 8. Technical Challenges & Solutions

### Challenge 1: Temporal Synchronization
**Problem:** Different sensors have different sample rates and timestamps
**Solution:**
- Use GPS timestamp as master clock
- Interpolate sensor values between samples when needed
- Maintain original timing deltas during playback

### Challenge 2: Large Data Packages
**Problem:** Image-heavy flights create large JSON files (>100MB)
**Solutions:**
- Use binary format (MessagePack) with compression
- Store images separately, reference by path
- Implement streaming/chunked loading for large datasets

### Challenge 3: Playback Timing Accuracy
**Problem:** Python timing inconsistencies during accelerated playback
**Solutions:**
- Use monotonic clock for playback
- Pre-buffer sensor data
- Implement frame-skipping for high speed playback
- Use separate thread for time control

### Challenge 4: State Management
**Problem:** Simulated devices need to maintain state (GPS fix, self-test)
**Solutions:**
- Record state transitions in simulation package
- Replay state changes at correct timestamps
- Implement state machine for each simulated device

### Challenge 5: Camera Image Alignment
**Problem:** Images must be served at exact `gas_ts` for synchronization
**Solutions:**
- Index images by timestamp
- Implement `/camera.jpg?ts=<timestamp>` endpoint
- Pre-load images into memory for fast serving

### Challenge 6: Frontend Detection
**Problem:** App needs to know it's in simulation mode
**Solutions:**
- Add `simulation_mode` flag to `/version` endpoint
- Display persistent UI indicator
- Optional: Add "watermark" to camera images

---

## 9. Use Cases

### Use Case 1: Sales Demo
**Scenario:** Demonstrate system capabilities without hardware
**Requirements:**
- Pre-packaged demo flights with various leak scenarios
- Clean UI (no technical details)
- Smooth playback (no stuttering)
- Professional appearance

### Use Case 2: Operator Training
**Scenario:** Train new operators on system operation
**Requirements:**
- Realistic flight scenarios
- Pause/resume for instruction
- Ability to replay specific sections
- AOC marking practice

### Use Case 3: Algorithm Development
**Scenario:** Develop and test pipeline tracking algorithms
**Requirements:**
- Accurate timing
- Repeatable scenarios
- Fast iteration (10x speed)
- Known ground truth

### Use Case 4: Bug Reproduction
**Scenario:** Reproduce reported issues from field operations
**Requirements:**
- Export data from problem flights
- Replay exact conditions
- Debug with known data
- Verify fixes

### Use Case 5: Performance Testing
**Scenario:** Test app behavior under various conditions
**Requirements:**
- High PPM scenarios
- GPS loss scenarios
- Long duration flights
- Multi-segment flights

---

## 10. Data Flow Diagrams

### Current Live Mode
```
┌─────────────────────────────────────────────────────────────────┐
│                        Hardware Sensors                          │
│  GPS Module  │  RMLD Device  │  Rangefinder  │  Gimbal  │ Camera│
└────┬─────────┴───────┬───────┴───────┬───────┴────┬─────┴───┬───┘
     │                 │               │            │         │
     ▼                 ▼               ▼            ▼         ▼
┌────────────────────────────────────────────────────────────────┐
│              NAH Backend (Python - Raspberry Pi)               │
│  GPSThread  │  RMLD  │  Rangefinder  │  Gimbal  │ Camera Srv │
│             │        │               │          │            │
│  ┌──────────────────────────────────────────────────────────┐ │
│  │            ControllerThread (Coordinator)                 │ │
│  │  - Airplane (position tracking)                          │ │
│  │  - Pipeline (crossing detection)                         │ │
│  │  - Tracker (auto-tracking)                               │ │
│  │  - Report (data logging)                                 │ │
│  └──────────────────────────────────────────────────────────┘ │
│             │                              │                   │
│             ▼                              ▼                   │
│  ┌──────────────────┐         ┌──────────────────────┐       │
│  │  EndpointsServer │         │    EchoServer        │       │
│  │  (REST - 8081)   │         │    (TCP - 8082)      │       │
│  └──────┬───────────┘         └─────────┬────────────┘       │
└─────────┼─────────────────────────────────┼──────────────────┘
          │                                 │
          │ HTTP GET /sensors (1Hz)         │ JSON Lines (10Hz)
          │ HTTP GET /version               │
          ▼                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                   Vanguard Flutter App (iPad)                    │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  API Service                                              │  │
│  │  - Polls /sensors endpoint                               │  │
│  │  - Processes SensorData                                  │  │
│  │  - Triggers alarms                                       │  │
│  └──────────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  KML Service                                              │  │
│  │  - Records KPoint data                                   │  │
│  │  - Captures camera images                                │  │
│  │  - Manages AOC markers                                   │  │
│  │  - Exports KMZ/CSV/ZIP                                   │  │
│  └──────────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  UI Components                                            │  │
│  │  - Map (live tracking)                                   │  │
│  │  - Chart (PPM visualization)                             │  │
│  │  - Camera view                                           │  │
│  └──────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

### Proposed Simulation Mode
```
┌─────────────────────────────────────────────────────────────────┐
│                    Simulation Data Package                       │
│              vanguard-sim-YYYY_MM_DD-HHmmss.json                │
│  - Metadata (pod info, timestamps)                              │
│  - Sensors (GPS, RMLD, rangefinder, gimbal)                    │
│  - Events (POI, AOC, segments)                                  │
│  - Images (base64 encoded)                                      │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         │ Loaded at startup
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│         NAH Backend (Python - Simulation Mode)                  │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  SimulationController                                     │  │
│  │  - SimulationDataSource (data management)                │  │
│  │  - TimeController (playback control)                     │  │
│  │  - PlaybackState (play/pause/seek/speed)                 │  │
│  └──────────────────────────────────────────────────────────┘  │
│             │                                                    │
│             ▼                                                    │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Simulated Devices                                       │   │
│  │  SimulatedGPSThread  │  SimulatedRMLD                   │   │
│  │  SimulatedRangefinder │ SimulatedGimbal                 │   │
│  │  (Read from data source at current playback time)       │   │
│  └─────────────────────────────────────────────────────────┘   │
│             │                                                    │
│             ▼                                                    │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │            ControllerThread (Coordinator)                 │  │
│  │  - Airplane (position tracking)                          │  │
│  │  - Pipeline (crossing detection)                         │  │
│  │  - Tracker (auto-tracking)                               │  │
│  │  [Report disabled in sim mode]                           │  │
│  └──────────────────────────────────────────────────────────┘  │
│             │                              │                    │
│             ▼                              ▼                    │
│  ┌──────────────────┐         ┌──────────────────────┐        │
│  │  EndpointsServer │         │    EchoServer        │        │
│  │  + /sim/play     │         │    (streams sim data)│        │
│  │  + /sim/pause    │         │                      │        │
│  │  + /sim/speed    │         │                      │        │
│  │  + /sim/seek     │         │                      │        │
│  └──────┬───────────┘         └─────────┬────────────┘        │
└─────────┼─────────────────────────────────┼───────────────────┘
          │                                 │
          │ HTTP (Same API)                 │ TCP (Same Protocol)
          ▼                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│            Vanguard Flutter App (Unchanged)                      │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  - Detects simulation_mode flag from /version            │  │
│  │  - Displays "SIMULATION MODE" banner                     │  │
│  │  - Optional: Shows playback controls                     │  │
│  │  - Otherwise operates normally                           │  │
│  └──────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 11. Conclusion

Creating a full simulation mode for the Vanguard system is highly feasible due to:

1. **Well-defined data contracts:** Both REST API and Echo Server protocols are documented and stable
2. **Existing mock infrastructure:** Backend already has mock device implementations
3. **Comprehensive exports:** KMZ/CSV exports contain all necessary sensor data
4. **Modular architecture:** Backend uses device abstraction that simplifies simulation implementation
5. **Clear separation:** Frontend already handles data from abstract sources

### Key Benefits
- **Demo-ready:** Professional demonstrations without hardware
- **Training:** Realistic operator training scenarios
- **Development:** Faster iteration on algorithms and UI
- **Testing:** Reproducible test cases from real flights
- **Support:** Reproduce and debug customer issues

### Estimated Effort
- **Total:** 10-14 weeks (2.5-3.5 months)
- **Complexity:** Medium
- **Risk:** Low (mostly additive, no breaking changes)

### Next Steps
1. Approve simulation package JSON schema
2. Begin Phase 1 implementation (export enhancement)
3. Create 2-3 sample scenarios for testing
4. Iterate on implementation with user feedback

---

## Appendix A: Sample Data Sizes

Based on typical 30-minute flight:
- **GPS data:** ~1,800 points @ 1Hz = ~250 KB
- **RMLD data:** ~18,000 points @ 10Hz = ~2 MB
- **Rangefinder data:** ~1,800 points @ 1Hz = ~200 KB
- **Gimbal data:** ~1,800 points @ 1Hz = ~250 KB
- **POI images:** ~10 images @ 500 KB = ~5 MB
- **AOC images:** ~5 markers * 3 images = ~7.5 MB
- **Metadata:** ~5 KB

**Total per flight:** ~15-20 MB (uncompressed)
**Compressed:** ~5-8 MB

For 10 demo scenarios: ~50-80 MB storage

---

## Appendix B: Configuration Parameters

```json
{
  "simulation": {
    "enabled": true,
    "data_file": "/path/to/simulation.json",
    "playback_speed": 1.0,
    "loop": false,
    "start_paused": false,
    "time_acceleration_max": 10.0
  }
}
```

---

**Document Version:** 1.0
**Last Updated:** 2025-10-06
**Author:** Claude (AI Analysis)
**Status:** Draft for Review
