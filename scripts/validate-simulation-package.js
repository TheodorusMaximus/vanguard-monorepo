#!/usr/bin/env node
/**
 * Validation script for Vanguard simulation packages.
 *
 * This script validates simulation package JSON files against the schema
 * and performs additional checks for data integrity.
 *
 * Usage:
 *     node validate-simulation-package.js <path-to-json-file>
 */

const fs = require('fs');
const path = require('path');

// Check if ajv is available
let Ajv;
try {
  Ajv = require('ajv');
} catch (e) {
  console.error('ERROR: ajv library not installed');
  console.error('Install with: npm install -g ajv');
  console.error('\nAlternatively, use Python validation script:');
  console.error('  python3 -m venv venv');
  console.error('  source venv/bin/activate');
  console.error('  pip install jsonschema');
  console.error('  python validate-simulation-package.py <file>');
  process.exit(1);
}

function loadSchema() {
  const schemaPath = path.join(__dirname, '..', 'schemas', 'simulation-package.schema.json');

  if (!fs.existsSync(schemaPath)) {
    console.error(`ERROR: Schema file not found: ${schemaPath}`);
    process.exit(1);
  }

  return JSON.parse(fs.readFileSync(schemaPath, 'utf8'));
}

function loadPackage(packagePath) {
  if (!fs.existsSync(packagePath)) {
    console.error(`ERROR: Package file not found: ${packagePath}`);
    process.exit(1);
  }

  return JSON.parse(fs.readFileSync(packagePath, 'utf8'));
}

function validateSchema(package, schema) {
  const ajv = new Ajv({ allErrors: true });
  const validate = ajv.compile(schema);
  const valid = validate(package);

  if (!valid) {
    return { valid: false, errors: validate.errors };
  }

  return { valid: true, errors: null };
}

function checkRequiredFields(package) {
  const issues = [];
  const rmldData = package.sensors?.rmld || [];

  rmldData.forEach((reading, i) => {
    if (!reading.hasOwnProperty('avg')) {
      issues.push(`RMLD reading ${i}: Missing 'avg' field (REQUIRED for alarm logic)`);
    }
    if (!reading.hasOwnProperty('f1')) {
      issues.push(`RMLD reading ${i}: Missing 'f1' field (REQUIRED for detection)`);
    }
  });

  return issues;
}

function checkDataConsistency(package) {
  const issues = [];

  const gpsCount = package.sensors?.gps?.length || 0;
  const rmldCount = package.sensors?.rmld?.length || 0;
  const rfCount = package.sensors?.rangefinder?.length || 0;

  if (gpsCount === 0) {
    issues.push('No GPS data points found');
  }

  if (rmldCount === 0) {
    issues.push('No RMLD data points found');
  }

  const metadata = package.metadata || {};

  if (metadata.start_time && metadata.end_time) {
    if (metadata.end_time <= metadata.start_time) {
      issues.push(`end_time (${metadata.end_time}) must be greater than start_time (${metadata.start_time})`);
    }
  }

  if (metadata.flight_duration_sec !== undefined && metadata.flight_duration_sec < 0) {
    issues.push(`flight_duration_sec cannot be negative: ${metadata.flight_duration_sec}`);
  }

  // Check timestamp ordering
  const gpsData = package.sensors?.gps || [];
  let prevTs = null;
  for (let i = 0; i < gpsData.length; i++) {
    const ts = gpsData[i].ts;
    if (ts !== undefined && prevTs !== null && ts < prevTs) {
      issues.push(`GPS timestamps not monotonically increasing at index ${i}`);
      break;
    }
    if (ts !== undefined) prevTs = ts;
  }

  return issues;
}

function checkStatusCodes(package) {
  const issues = [];

  // GPS status codes
  const gpsData = package.sensors?.gps || [];
  gpsData.forEach((reading, i) => {
    const status = reading.status;
    if (status !== undefined && ![0, 1, 2, 3].includes(status)) {
      issues.push(`GPS reading ${i}: Invalid status code ${status} (must be 0-3)`);
    }
  });

  // RMLD status codes
  const validRmldStatus = [0, 1, 2, 4, 8, 16];
  const rmldData = package.sensors?.rmld || [];
  rmldData.forEach((reading, i) => {
    const status = reading.status;
    if (status !== undefined && !validRmldStatus.includes(status)) {
      issues.push(`RMLD reading ${i}: Invalid status code ${status}`);
    }
  });

  return issues;
}

function checkCoordinateRanges(package) {
  const issues = [];

  const gpsData = package.sensors?.gps || [];
  gpsData.forEach((reading, i) => {
    const { lat, lon, alt } = reading;

    if (lat !== undefined && (lat < -90 || lat > 90)) {
      issues.push(`GPS reading ${i}: Latitude ${lat} out of range [-90, 90]`);
    }

    if (lon !== undefined && (lon < -180 || lon > 180)) {
      issues.push(`GPS reading ${i}: Longitude ${lon} out of range [-180, 180]`);
    }

    if (alt !== undefined && (alt < -1000 || alt > 50000)) {
      issues.push(`GPS reading ${i}: Altitude ${alt} suspicious (< -1000 or > 50000 meters)`);
    }
  });

  return issues;
}

function printSummary(package) {
  const metadata = package.metadata || {};
  const sensors = package.sensors || {};
  const events = package.events || {};

  console.log('\n' + '='.repeat(60));
  console.log('SIMULATION PACKAGE SUMMARY');
  console.log('='.repeat(60));

  console.log('\nMetadata:');
  console.log(`  Version: ${metadata.version || 'N/A'}`);
  console.log(`  Created: ${metadata.created_at || 'N/A'}`);
  console.log(`  Pod: ${metadata.pod_designation || 'N/A'} (v${metadata.pod_version || 'N/A'})`);
  console.log(`  Camera: v${metadata.camera_version || 'N/A'}`);
  console.log(`  Flight Duration: ${(metadata.flight_duration_sec || 0).toFixed(1)} seconds`);

  if (metadata.ppm_alarm_threshold !== undefined) {
    console.log('\nThresholds:');
    console.log(`  PPM Alarm: ${metadata.ppm_alarm_threshold}`);
    console.log(`  PPM Noise: ${metadata.ppm_noise_threshold}`);
    console.log(`  Auto Threshold: ${metadata.auto_threshold_enabled}`);
    if (metadata.auto_threshold_enabled) {
      console.log(`  Std Deviations: ${metadata.num_standard_deviations}`);
    }
  }

  console.log('\nSensor Data Points:');
  console.log(`  GPS: ${sensors.gps?.length || 0}`);
  console.log(`  RMLD: ${sensors.rmld?.length || 0}`);
  console.log(`  Rangefinder: ${sensors.rangefinder?.length || 0}`);
  console.log(`  Gimbal: ${sensors.gimbal?.length || 0} (expected empty)`);

  console.log('\nEvents:');
  console.log(`  POI: ${events.poi?.length || 0}`);
  console.log(`  AOC: ${events.aoc?.length || 0}`);
  console.log(`  Segments: ${events.segments?.length || 0}`);

  console.log(`\nImages: ${Object.keys(package.images || {}).length}`);

  // Calculate size
  const jsonStr = JSON.stringify(package);
  const sizeMB = Buffer.byteLength(jsonStr, 'utf8') / (1024 * 1024);
  console.log(`\nEstimated Size: ${sizeMB.toFixed(2)} MB uncompressed`);

  console.log('='.repeat(60) + '\n');
}

function main() {
  if (process.argv.length < 3) {
    console.log('Usage: node validate-simulation-package.js <path-to-json-file>');
    process.exit(1);
  }

  const packagePath = process.argv[2];

  console.log(`Loading simulation package: ${packagePath}`);
  const package = loadPackage(packagePath);

  console.log('Loading schema...');
  const schema = loadSchema();

  console.log('\n' + '='.repeat(60));
  console.log('VALIDATION RESULTS');
  console.log('='.repeat(60) + '\n');

  // Schema validation
  console.log('1. JSON Schema Validation...');
  const { valid, errors } = validateSchema(package, schema);
  if (valid) {
    console.log('   ✅ PASS: Package conforms to schema');
  } else {
    console.log('   ❌ FAIL: Schema validation failed');
    console.log('   Errors:');
    errors.forEach(err => {
      console.log(`      - ${err.instancePath || 'root'}: ${err.message}`);
    });
    process.exit(1);
  }

  // Required fields check
  console.log('\n2. Required Fields Check...');
  let issues = checkRequiredFields(package);
  if (issues.length === 0) {
    console.log('   ✅ PASS: All required fields present');
  } else {
    console.log('   ⚠️  WARNINGS:');
    issues.forEach(issue => console.log(`      - ${issue}`));
  }

  // Data consistency check
  console.log('\n3. Data Consistency Check...');
  issues = checkDataConsistency(package);
  if (issues.length === 0) {
    console.log('   ✅ PASS: Data is consistent');
  } else {
    console.log('   ⚠️  ISSUES FOUND:');
    issues.forEach(issue => console.log(`      - ${issue}`));
  }

  // Status codes check
  console.log('\n4. Status Codes Validation...');
  issues = checkStatusCodes(package);
  if (issues.length === 0) {
    console.log('   ✅ PASS: All status codes valid');
  } else {
    console.log('   ⚠️  ISSUES FOUND:');
    issues.forEach(issue => console.log(`      - ${issue}`));
  }

  // Coordinate ranges check
  console.log('\n5. Coordinate Ranges Check...');
  issues = checkCoordinateRanges(package);
  if (issues.length === 0) {
    console.log('   ✅ PASS: All coordinates within valid ranges');
  } else {
    console.log('   ⚠️  ISSUES FOUND:');
    issues.forEach(issue => console.log(`      - ${issue}`));
  }

  // Print summary
  printSummary(package);

  console.log('✅ Validation complete!\n');
}

if (require.main === module) {
  main();
}
