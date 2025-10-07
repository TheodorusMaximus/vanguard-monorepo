# Vanguard Methane Detection System - Monorepo

**Enterprise-grade methane leak detection system with real-time aerial monitoring**

[![License](https://img.shields.io/badge/license-Proprietary-red.svg)](LICENSE)
[![Flutter](https://img.shields.io/badge/Flutter-3.x-02569B?logo=flutter)](https://flutter.dev)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python)](https://python.org)

---

## 🏗️ Monorepo Structure

```
vanguard-monorepo/
├── packages/
│   ├── flutter-app/         # iPad operator interface
│   └── backend/             # Raspberry Pi backend (NAH)
├── schemas/                 # JSON schemas for data interchange
├── scripts/                 # Development and validation tools
├── docs/                    # Technical documentation and analysis
└── README.md               # This file
```

---

## 📦 Packages

### Flutter App (`packages/flutter-app/`)
**iPad-based operator interface for real-time methane detection**

- **Platform**: iOS/iPadOS
- **Framework**: Flutter 3.x
- **Features**:
  - Real-time sensor data visualization
  - GPS-tracked flight recording
  - KMZ/CSV export capabilities
  - Alarm threshold management
  - Point of Interest (POI) marking
  - Area of Concern (AOC) documentation
  - **Simulation package export** (Phase 1 complete)

**Quick Start:**
```bash
cd packages/flutter-app
flutter pub get
flutter run
```

### Backend (`packages/backend/`)
**Raspberry Pi-based sensor fusion and data acquisition system (NAH - "Not A Helicopter")**

- **Platform**: Raspberry Pi 4
- **Language**: Python 3.11+
- **Package Manager**: Hatch
- **Architecture**:
  - REST API (port 8081) - 1Hz polling
  - Echo Server (port 8082) - 10Hz streaming
- **Sensors**:
  - RMLD (Remote Methane Leak Detector)
  - GPS (dual-antenna with heading)
  - Rangefinder
  - Gimbal/IMU
  - Camera (MJPEG stream)

**Quick Start:**
```bash
cd packages/backend
hatch build
hatch run dev   # Development server
```

---

## 🚀 Simulation Mode (Phase 1 Complete)

### Overview
Export real flight data for simulation replay and testing.

### Features
- ✅ Complete sensor data export (GPS, RMLD, rangefinder)
- ✅ POI and AOC event capture
- ✅ Camera image embedding (base64)
- ✅ Alarm threshold configuration
- ✅ JSON schema validation
- ✅ Metadata preservation

### Export Format
Simulation packages are JSON files containing:
- Flight metadata (pod info, duration, timestamps)
- Sensor timeseries data (GPS, RMLD, rangefinder, gimbal)
- Events (POI, AOC, segments)
- Embedded images (base64)
- Configuration (thresholds, bore sight)

**Schema**: `schemas/simulation-package.schema.json`

### Usage

**Export from Flutter App:**
1. Complete a flight recording
2. Tap recording menu
3. Select "Export Simulation Package"
4. Share generated JSON file

**Validate Package:**
```bash
# Python
python scripts/validate-simulation-package.py exported-package.json

# Node.js
node scripts/validate-simulation-package.js exported-package.json
```

---

## 📊 Data Flow

```
┌─────────────┐         ┌──────────────┐         ┌─────────────┐
│   Sensors   │ ─1Hz─→  │   Backend    │ ─1Hz─→  │ Flutter App │
│  (Hardware) │         │  (REST API)  │         │  (iPad UI)  │
└─────────────┘         └──────────────┘         └─────────────┘
                              │
                              │ 10Hz (Echo Server)
                              ↓
                        ┌─────────────┐
                        │   Camera    │
                        │  Controller │
                        └─────────────┘
```

### Critical Data Fields

**Backend → Flutter:**
- `gas_avg` - Moving average PPM-M (CRITICAL for alarms)
- `gas_f1` - F1 sensor value (CRITICAL for detection)
- `rf1_m` - Raw rangefinder distance (meters)
- `height_m` - Calculated height above land (meters)
- `speed_mph` - Aircraft speed (Kalman filtered)

See `docs/DATA_FLOW_ANALYSIS.md` for complete field mapping.

---

## 🛠️ Development

### Prerequisites
- **Flutter**: 3.x+ ([install](https://docs.flutter.dev/get-started/install))
- **Python**: 3.11+ ([install](https://www.python.org/downloads/))
- **Hatch**: Package manager ([install](https://hatch.pypa.io/))
- **Node.js**: 18+ (for validation scripts)

### Project Setup

```bash
# Clone repository
git clone https://github.com/TheodorusMaximus/vanguard-monorepo.git
cd vanguard-monorepo

# Flutter app
cd packages/flutter-app
flutter pub get
flutter analyze

# Backend
cd ../backend
hatch build
hatch run test
```

### Build Commands

**Flutter App:**
```bash
cd packages/flutter-app
flutter build ios --release     # iOS production build
flutter build ipa               # App Store distribution
```

**Backend:**
```bash
cd packages/backend
hatch build                     # Build wheel
hatch run nah:start            # Start production server
hatch run nah:simulate flight.json  # Simulation mode (Phase 2)
```

---

## 📚 Documentation

### Technical Documents (`docs/`)
- **SIMULATION_MODE_ANALYSIS.md** - 78-page complete technical specification
- **DATA_FLOW_ANALYSIS.md** - Surgical backend→frontend field mapping
- **PHASE_1_COMPLETION_REPORT.md** - Phase 1 implementation and corrections
- **PHASE_1_CRITICAL_GAPS.md** - Discovery of critical issues and fixes
- **PHASE_1_FLUTTER_CHANGES_APPLIED.md** - Record of code changes
- **CHANGELOG.md** - Version history and changes
- **PROJECT_PLAN.md** - Overall project roadmap (7 phases)

### API Documentation
- Backend API: `packages/backend/docs/API.md`
- Flutter services: `packages/flutter-app/lib/services/README.md`

---

## 🧪 Testing

### Validation Scripts
```bash
# Validate simulation package
python scripts/validate-simulation-package.py <file.json>

# Alternative (Node.js)
node scripts/validate-simulation-package.js <file.json>
```

### Unit Tests
```bash
# Backend tests
cd packages/backend
hatch run test

# Flutter tests
cd packages/flutter-app
flutter test
```

---

## 🗺️ Roadmap

### Phase 1: Data Export Enhancement ✅ COMPLETE
- [x] JSON schema for simulation packages
- [x] Flutter export implementation
- [x] Model updates (SensorData, KPoint)
- [x] Validation scripts
- [x] Documentation

### Phase 2: Backend Simulation Infrastructure 🚧 IN PROGRESS
- [ ] Parse simulation package JSON
- [ ] SimulationDataSource class
- [ ] SimulatedDevice implementations
- [ ] `--simulate` CLI flag
- [ ] Temporal synchronization

### Phase 3: Playback Control
- [ ] Time management system
- [ ] REST API control endpoints
- [ ] Variable playback speeds
- [ ] Seek/loop functionality

### Phase 4: Frontend Simulation Mode
- [ ] Simulation detection
- [ ] Visual indicators
- [ ] Optional playback UI
- [ ] Recording modifications

### Phase 5: Image Serving
- [ ] Camera image replay
- [ ] Timestamp synchronization
- [ ] Performance optimization
- [ ] POI/AOC image display

### Phase 6: Scenario Library
- [ ] Demo flight packages
- [ ] UI scenario selector
- [ ] Use case documentation
- [ ] Distribution packaging

### Phase 7: Production Ready
- [ ] Comprehensive testing
- [ ] Performance optimization
- [ ] User documentation
- [ ] Training materials

---

## 📖 Key Features

### Real-time Monitoring
- GPS-tracked flight paths
- PPM-M methane concentration
- Automatic alarm thresholds
- Rangefinder terrain tracking

### Data Export
- KMZ (Google Earth)
- CSV (spreadsheet analysis)
- PDF (flight reports)
- JSON (simulation replay)

### Operator Tools
- POI marking with camera capture
- AOC documentation with checklists
- Flight segmentation
- Bore sight calibration

---

## 🤝 Contributing

This is a proprietary system. Internal development guidelines:

1. **Branch naming**: `feature/description`, `fix/description`, `docs/description`
2. **Commits**: Follow [Conventional Commits](https://www.conventionalcommits.org/)
3. **Testing**: All changes must pass `flutter analyze` and `hatch run test`
4. **Documentation**: Update relevant docs for user-facing changes

---

## 📄 License

Proprietary - All Rights Reserved

---

## 🙏 Acknowledgments

- **Backend**: james_rpi by gunderbolt
- **Flutter App**: vanguard by aaronscherbing
- **Integration & Simulation**: Phase 1 by TheodorusMaximus

---

## 📞 Support

For technical support or questions:
- Backend issues: See `packages/backend/README.md`
- Flutter issues: See `packages/flutter-app/README.md`
- Simulation mode: See `docs/SIMULATION_MODE_ANALYSIS.md`

---

**Built with ❤️ for methane leak detection**
