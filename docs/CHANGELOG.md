# Vanguard Simulation Mode - Changelog

All notable changes to the Vanguard Simulation Mode project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added - Phase 1: Data Export Enhancement (In Progress)
- **JSON Schema (v1.0)**: Complete simulation package schema with critical field requirements
  - Required RMLD fields: `avg` (moving average) and `f1` (sensor value) for alarm logic accuracy
  - Optional metadata fields: `ppm_alarm_threshold`, `ppm_noise_threshold`, `auto_threshold_enabled`, `num_standard_deviations`
  - Rangefinder `calculated` flag to distinguish raw sensor data from calculated height
- **Example Simulation Package**: Updated with metadata threshold fields and corrected data structure
- **Schema Documentation**: Comprehensive README with critical field explanations, status codes, and validation guidelines
- **Flutter Model Updates** (pending application via patch):
  - Added `gas_avg`, `gas_f1`, `rf1_m` to SensorData model for complete RMLD and rangefinder data capture
  - Added `gas_avg`, `gas_f1`, `rf1_m`, `speed_mph`, `gas_status`, `gps_status` to KPoint model
- **Flutter exportSimulationPackage() Method** (pending application):
  - Export RMLD data with required `avg` and `f1` fields
  - Prefer raw rangefinder distance (`rf1_m`) over calculated height
  - Use backend-provided speed instead of Haversine calculation
  - Include metadata thresholds from configuration
  - Export gimbal as empty array with documented limitation
- **UI Integration** (pending application): Action sheet "Export Simulation Package" option on home screen
- **Technical Analysis Documents**:
  - PHASE_1_CRITICAL_GAPS.md documenting discovered issues
  - DATA_FLOW_ANALYSIS.md with surgical backend→frontend field mapping
- **Comprehensive Patch File**: phase1-flutter-changes-COMPLETE.patch v2.0 with all model updates and corrected export logic

### Changed
- **JSON Schema Corrections**:
  - Made `avg` and `f1` required fields in RMLD sensor data (previously optional)
  - Added `calculated` boolean flag to rangefinder data to distinguish raw vs calculated distances
  - Added optional metadata fields for threshold configuration
- **Export Logic Corrections** (in patch):
  - Use backend-provided `speed_mph` directly instead of calculating from GPS coordinates
  - Prefer raw rangefinder distance (`rf1_m`) when available, fallback to `height_m` with `calculated: true` flag
  - Export `gas_avg` and `gas_f1` from stored sensor data (requires model updates)
  - Include `gas_status` and `gps_status` in exported data

### Discovered Issues
- **Gimbal Data Unavailable**: Flutter app cannot export gimbal data because it doesn't receive it from backend
  - Root cause: App uses REST API polling (1Hz), gimbal only available on Echo Server (10Hz streaming)
  - Mitigation: Schema allows empty gimbal array, documented limitation in README
  - Future fix options: Add gimbal to REST API response OR subscribe Flutter to Echo Server
- **Missing Critical RMLD Fields**: Flutter SensorData model doesn't capture `gas_avg` and `gas_f1` from backend
  - Impact: Cannot accurately replay alarm logic without moving average
  - Status: Fixed in patch file with model updates
- **Rangefinder Data Confusion**: Previous implementation exported calculated height instead of raw rangefinder distance
  - Root cause: Backend provides both `rf1_m` (raw) and `height_m` (calculated), Flutter only stored `height_m`
  - Status: Fixed in patch file with `rf1_m` field addition and export preference logic
- **Unnecessary Speed Calculation**: Haversine formula implementation was redundant
  - Backend already provides accurate speed from Kalman filter
  - Status: Removed calculation, use backend-provided `speed_mph` directly

### Fixed
- **Schema Validation**: Aligned schema with actual backend data contracts through code analysis
- **Export Data Completeness**: Added all fields required for accurate simulation replay
- **Unit Conversion Tracking**: Documented all conversions (seconds↔milliseconds, meters↔feet, coordinate order swaps)
- **Data Flow Documentation**: Complete field-by-field mapping of backend → Flutter → export pipeline

### Breaking Changes
- **Flutter Model Updates**: Adding new fields to SensorData and KPoint models
  - Old recordings cannot be loaded by updated app (requires migration)
  - New recordings cannot be loaded by old app versions
- **Schema Requirements**: RMLD data now requires `avg` and `f1` fields
  - Old simulation packages missing these fields will fail validation

### Security
- N/A

## [0.1.0] - 2025-01-27

### Added
- Initial commit with existing codebase
- SIMULATION_MODE_ANALYSIS.md technical specification
- Sample output data from real flight
- Project documentation structure

---

## Version History

### v0.1.0 (2025-01-27)
- **Initial Setup**: Repository initialization and project structure
- **Analysis**: Complete technical analysis of simulation mode requirements
- **Planning**: Comprehensive project plan with 7 phases
- **Documentation**: Detailed implementation guides and specifications

### Upcoming Releases

#### v0.2.0 - Phase 1 Complete (Target: 2025-02-10)
- **Data Export Enhancement**: Flutter app simulation package export
- **JSON Schema**: Standardized simulation data format
- **Sample Data**: Test flight scenarios
- **Validation**: Data integrity and performance testing

#### v0.3.0 - Phase 2 Complete (Target: 2025-02-24)
- **Backend Infrastructure**: Simulation data source management
- **Simulated Devices**: Mock sensor implementations
- **CLI Integration**: Command-line simulation mode
- **Temporal Sync**: Sensor timing coordination

#### v0.4.0 - Phase 3 Complete (Target: 2025-03-10)
- **Playback Control**: Time management system
- **REST API**: Simulation control endpoints
- **Speed Control**: Variable playback speeds
- **Seek/Loop**: Advanced playback features

#### v0.5.0 - Phase 4 Complete (Target: 2025-03-24)
- **Frontend Mode**: Simulation detection and UI
- **Visual Indicators**: Simulation mode banners
- **Playback UI**: Optional control interface
- **Recording Mods**: Simulated recording handling

#### v0.6.0 - Phase 5 Complete (Target: 2025-03-31)
- **Image Serving**: Camera image replay
- **Timestamp Sync**: Image-sensor alignment
- **Performance**: Optimized image loading
- **POI/AOC**: Image display integration

#### v0.7.0 - Phase 6 Complete (Target: 2025-04-07)
- **Scenario Library**: Demo flight packages
- **UI Integration**: Scenario selector
- **Documentation**: Use case guides
- **Packaging**: Distribution-ready scenarios

#### v1.0.0 - Phase 7 Complete (Target: 2025-04-21)
- **Testing Suite**: Comprehensive test coverage
- **Performance**: Optimized for production
- **Documentation**: Complete user guides
- **Training**: Operator training materials
- **Demo Ready**: Production-ready simulation mode

---

## Development Notes

### Git Workflow
- **main**: Production-ready code
- **develop**: Integration branch
- **feature/***: Individual feature development
- **hotfix/***: Critical bug fixes

### Branch Naming Convention
- `feature/sim-{phase-name}`: Feature development
- `hotfix/{issue-description}`: Critical fixes
- `release/v{version}`: Release preparation

### Commit Message Format
```
type(scope): description

[optional body]

[optional footer]
```

**Types:**
- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation
- `style`: Code style changes
- `refactor`: Code refactoring
- `test`: Test additions/changes
- `chore`: Build/tooling changes

**Scopes:**
- `sim`: Simulation mode
- `backend`: Python backend
- `frontend`: Flutter app
- `docs`: Documentation
- `ci`: Continuous integration

### Example Commits
```
feat(sim): add simulation package export to Flutter KML service
fix(backend): resolve temporal synchronization issue in simulated devices
docs(sim): update Phase 1 implementation plan
test(sim): add validation tests for simulation package format
```

---

**Last Updated:** 2025-01-27  
**Next Review:** 2025-02-03
