# Phase 1: Data Export Enhancement - Detailed Implementation Plan

**Phase:** Data Export Enhancement  
**Duration:** 2 weeks (Weeks 1-2)  
**Branch:** `feature/sim-export-enhancement`  
**Dependencies:** None  
**Lead Developer:** TBD  

## Overview

This phase focuses on enhancing the Flutter app's data export capabilities to create simulation-ready packages. The primary deliverable is a new export format that contains all necessary sensor data, events, and metadata in a structured JSON format optimized for replay.

## Detailed Task Breakdown

### Task 1.1: Design Simulation Package JSON Schema
**Estimated Time:** 2 days  
**Priority:** High  
**Dependencies:** None  

**Deliverables:**
- Complete JSON schema specification
- Validation rules and constraints
- Example data structure
- Documentation

**Implementation Steps:**
1. Review existing data structures in Flutter app
2. Design metadata section (pod info, timestamps, configuration)
3. Design sensors section (GPS, RMLD, rangefinder, gimbal)
4. Design events section (POI, AOC, segments)
5. Design images section (base64 encoding strategy)
6. Create JSON schema file with validation
7. Write comprehensive documentation

**Files to Create:**
- `docs/simulation-package-schema.json`
- `docs/simulation-package-example.json`
- `docs/schema-validation.md`

### Task 1.2: Implement Simulation Export in Flutter KML Service
**Estimated Time:** 4 days  
**Priority:** High  
**Dependencies:** Task 1.1  

**Deliverables:**
- `exportSimulationPackage()` method
- Data transformation logic
- Image processing and encoding
- Error handling

**Implementation Steps:**
1. Analyze existing `KML` service structure
2. Add new method to `KML` class
3. Implement data flattening from segments
4. Add image base64 encoding
5. Implement AOC data processing
6. Add error handling and validation
7. Write unit tests

**Files to Modify:**
- `vanguard/FlutterApp/lib/services/kml.service.dart`

**New Methods:**
```dart
Future<String?> exportSimulationPackage() async {
  // Implementation details
}

Map<String, dynamic> _buildMetadata() {
  // Pod info, timestamps, configuration
}

Map<String, dynamic> _buildSensorsData() {
  // GPS, RMLD, rangefinder, gimbal data
}

Map<String, dynamic> _buildEventsData() {
  // POI, AOC, segments
}

Map<String, String> _buildImagesData() async {
  // Base64 encoded images
}
```

### Task 1.3: Add Export UI Integration
**Estimated Time:** 2 days  
**Priority:** Medium  
**Dependencies:** Task 1.2  

**Deliverables:**
- Export button in UI
- Progress indicator
- Success/error feedback
- File sharing capability

**Implementation Steps:**
1. Add export button to main UI
2. Implement progress indicator
3. Add success/error dialogs
4. Integrate file sharing
5. Add confirmation dialog
6. Test UI interactions

**Files to Modify:**
- `vanguard/FlutterApp/lib/home.component.dart`
- `vanguard/FlutterApp/lib/components/` (new component)

### Task 1.4: Create Sample Flight Data
**Estimated Time:** 2 days  
**Priority:** Medium  
**Dependencies:** Task 1.1  

**Deliverables:**
- 3-5 sample flight recordings
- Various scenario types
- Data validation scripts
- Documentation

**Implementation Steps:**
1. Record sample flights with different scenarios
2. Create high PPM scenario
3. Create GPS loss scenario
4. Create multi-segment flight
5. Create AOC marking scenario
6. Validate data completeness
7. Document scenarios

**Files to Create:**
- `sample_data/flight_high_ppm.json`
- `sample_data/flight_gps_loss.json`
- `sample_data/flight_multi_segment.json`
- `sample_data/flight_with_aoc.json`
- `scripts/validate_simulation_data.py`

### Task 1.5: Data Validation and Testing
**Estimated Time:** 2 days  
**Priority:** High  
**Dependencies:** Tasks 1.2, 1.4  

**Deliverables:**
- Validation test suite
- Performance benchmarks
- Data integrity checks
- Documentation

**Implementation Steps:**
1. Create validation test suite
2. Test with sample data
3. Performance testing with large datasets
4. Data integrity verification
5. Edge case testing
6. Write test documentation

**Files to Create:**
- `vanguard/FlutterApp/test/simulation_export_test.dart`
- `scripts/validate_simulation_data.py`
- `docs/validation_test_results.md`

## Technical Specifications

### Simulation Package JSON Schema

```json
{
  "metadata": {
    "version": "1.0",
    "created_at": "ISO8601 timestamp",
    "pod_designation": "string",
    "pod_version": "string",
    "camera_version": "string",
    "runtime_hours": "number",
    "bore_sight": [12, -3],
    "flight_duration_sec": "number",
    "start_time": "unix_timestamp",
    "end_time": "unix_timestamp"
  },
  "sensors": {
    "gps": [{"ts": "number", "lat": "number", "lon": "number", "alt": "number", "status": "number", "speed_mph": "number"}],
    "rmld": [{"ts": "number", "ppm": "number", "avg": "number", "f1": "number", "status": "number"}],
    "rangefinder": [{"ts": "number", "dist_m": "number"}],
    "gimbal": [{"ts": "number", "imu_deg": "number", "imu_pitch_deg": "number", "imu_yaw_deg": "number", "frame_deg": "number"}]
  },
  "events": {
    "poi": [{"ts": "number", "lat": "number", "lon": "number", "alt": "number", "ppm": "number", "image": "string"}],
    "aoc": [{"id": "string", "ts": "number", "lat": "number", "lon": "number", "alt": "number", "checked_items": ["string"], "description": "string", "images": ["string"]}],
    "segments": [{"start_ts": "number", "end_ts": "number"}]
  },
  "images": {
    "image_filename": "base64_encoded_string"
  }
}
```

### Performance Requirements

- **Export Time**: < 30 seconds for 30-minute flight
- **File Size**: < 50MB for typical flight (compressed)
- **Memory Usage**: < 200MB during export
- **Validation Time**: < 5 seconds

### Error Handling

- **Missing Data**: Graceful handling of missing sensor data
- **Image Errors**: Skip corrupted images with warning
- **Memory Issues**: Implement streaming for large datasets
- **File I/O Errors**: Retry logic with exponential backoff

## Testing Strategy

### Unit Tests
- Test individual data transformation methods
- Test image encoding/decoding
- Test error handling scenarios
- Test validation logic

### Integration Tests
- Test complete export workflow
- Test with various flight scenarios
- Test UI interactions
- Test file sharing

### Performance Tests
- Test with large datasets
- Memory usage monitoring
- Export time benchmarking
- File size optimization

## Acceptance Criteria

### Functional Requirements
- [ ] Export button available in UI
- [ ] Simulation package created successfully
- [ ] All sensor data included and accurate
- [ ] Images properly encoded and included
- [ ] AOC data correctly formatted
- [ ] File sharing works correctly

### Non-Functional Requirements
- [ ] Export completes within 30 seconds
- [ ] File size under 50MB for typical flight
- [ ] Memory usage under 200MB
- [ ] No crashes or data corruption
- [ ] User-friendly error messages

### Quality Requirements
- [ ] Code coverage > 80%
- [ ] All tests passing
- [ ] Documentation complete
- [ ] Code review approved

## Risk Mitigation

### High-Risk Items
1. **Large File Sizes**: Images may create very large JSON files
2. **Memory Usage**: Base64 encoding may consume excessive memory
3. **Export Performance**: Complex data processing may be slow

### Mitigation Strategies
1. **File Size**: Implement compression and optional image exclusion
2. **Memory**: Use streaming processing for large datasets
3. **Performance**: Optimize data processing algorithms

## Deliverables Checklist

- [ ] JSON schema specification
- [ ] Flutter export implementation
- [ ] UI integration
- [ ] Sample data packages
- [ ] Validation test suite
- [ ] Documentation
- [ ] Code review completed
- [ ] Tests passing
- [ ] Performance benchmarks met

## Next Phase Preparation

### Handoff to Phase 2
- [ ] Simulation package format finalized
- [ ] Sample data available for testing
- [ ] Export functionality validated
- [ ] Documentation complete

### Dependencies for Phase 2
- [ ] JSON schema stable
- [ ] Sample data packages ready
- [ ] Export validation complete

---

**Phase Status:** Planning  
**Start Date:** TBD  
**Target Completion:** TBD  
**Actual Completion:** TBD  
**Phase Lead:** TBD
