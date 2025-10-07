# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Structure

This repository contains two main projects:
- **james_rpi/** - Python backend package called "NAH" (methane sensing control system for Raspberry Pi)
- **vanguard/** - Contains both a duplicate of the backend (JamesRPIBackend/) and a Flutter mobile app (FlutterApp/)

Both james_rpi/ and vanguard/JamesRPIBackend/ use identical pyproject.toml configurations and share the same "nah" package structure.

## NAH Python Backend (james_rpi/ and vanguard/JamesRPIBackend/)

### Common Commands

Built with Hatch package manager:
- **Build**: `hatch build`
- **Run tests**: `hatch run test` or `pytest {args:tests}`
- **Lint/style check**: `hatch run lint:style`
- **Format code**: `hatch run lint:fmt`
- **Run all linting**: `hatch run lint:all`
- **Type checking**: `hatch run lint:typing`
- **Run the application**: `python -m nah` (from james_rpi/ directory)

### Version Management

Uses Hatch versioning (stored in `src/nah/__about__.py`):
- `hatch version minor` - Increment minor version for API additions
- `hatch version major` - Increment major version for breaking API changes
- `hatch version patch` - Increment patch version for bug fixes
- `hatch version dev` - Add dev suffix for development builds
- `hatch version rc` - Create release candidate
- `hatch version release` - Finalize version (remove dev/rc suffixes)

Version strategy:
- **major**: Breaking changes in RESTful API
- **minor**: Non-breaking changes/additions to RESTful API
- **patch**: Bug fixes only

### Architecture

The NAH system is a methane sensing control application that runs on Raspberry Pi pods, providing RESTful endpoints and real-time sensor data streaming.

**Entry Point**: `src/nah/main.py` → `src/nah/__main__.py`

**Core Components**:

1. **ControllerThread** (`controller.py`):
   - Central coordinator running in its own thread
   - Manages all sensor devices: GPS, RMLD (methane sensor), gimbal, rangefinder
   - Handles airplane tracking and pipeline detection
   - Coordinates data collection and reporting

2. **EndpointsServer** (`server.py`):
   - Pyramid-based REST API server on port 8081
   - Key endpoints: `/sensors`, `/settings`, `/report.zip`, `/version`, `/shutdown`, `/init_selftest`
   - Serves static web interface for status monitoring

3. **EchoServer** (`echo_server.py`):
   - TCP server on port 8082 for real-time data streaming
   - Uses Trio async framework in guest mode
   - Protocol version 2
   - Buffers ~1 minute of sensor data

4. **Device Management**:
   - Base classes in `devices/`: Device, DeviceThread, SerialDevice
   - Device-specific modules: `rmld/`, `gimbal/`, `rangefinder/`, `read_gps.py`
   - Each device runs in its own thread via DeviceThread wrapper
   - Serial communication abstraction for hardware sensors

5. **Tracking System**:
   - **Airplane** (`airplane.py`): Tracks aircraft position, velocity, extrapolation
   - **Pipeline** (`pipeline.py`): Loads pipeline KML/GeoJSON, finds crossings, uses R-tree spatial indexing
   - **Tracker** (`tracker.py`): Automated gimbal positioning for pipeline tracking

6. **Reporting** (`reporting/`):
   - **Report**: Manages data collection and archival
   - **CSVDataLogger**: Device-specific CSV logging
   - **RuntimeLogger**: Tracks pod runtime hours
   - **LogManager**: Coordinates log file rotation

**Configuration**: Global config loaded via `common.init_global_config()`, typically from JSON file

**Key Subsystems**:
- RMLD: Methane sensor with self-test capability, moving average filtering
- Gimbal: BaseCam gimbal controller for roll/pitch/yaw positioning
- Rangefinder: Distance measurement with Morse code beeping
- GPS: Position tracking with time synchronization

## Flutter App (vanguard/FlutterApp/)

### Common Commands

- **Build for iOS**: `flutter build ipa`
- **Run**: `flutter run`
- **Get dependencies**: `flutter pub get`
- **Clean**: `flutter clean`

### Requirements

- Mapbox GL requires secret access token in `~/.netrc` (see README in FlutterApp/)
- iOS build workaround for Xcode 14.3.1: https://stackoverflow.com/questions/76108478

### Architecture

Mobile app for monitoring and controlling NAH sensor pods.

**Key Components**:
- `main.dart`: App entry, navigation setup, FMTC (map tile caching) initialization
- `home.component.dart`: Main interface
- `map.component.dart`: Real-time map with sensor data visualization
- `aoc-list.component.dart`: Aircraft of concern list

**Services**:
- `api.service.dart`: Backend communication
- `state.service.dart`: App state management
- `kml.service.dart`: Pipeline/route data handling
- `map_settings.service.dart`: Map configuration
- `download.service.dart`: Data download management

Uses flutter_map with tile caching, Syncfusion charts for data visualization, and custom audio alerts.
