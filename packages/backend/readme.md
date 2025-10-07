# NAH


## Usage

Refer to <scripts/readme.md> for installation instructions for having the program run on system start-up.


## Development


### Version Guidelines

- `major` version segments should be incremented when there are breaking changes in the RESTful API.
- `minor` version segments should be incremented when there are non-breaking changes in or additions to the RESTful API.
- `patch` version segments should be used for bug fixes.
- Update the version to the next `major` or `minor` version at the start of developing new features based on the scope of the feature.
  
  Example: `hatch version minor`
- Use the `dev` or `rc` sequences when testing builds (may be combined with the previous command):

  Examples: `hatch version minor,dev` or `hatch version dev`
- Use `hatch version release` to finalize a version and remove `dev`, `alpha`, `beta`, etc. sequences.
- Changes for each version should be indicated in the [Version History](#version-history) relatively above the previous `major.minor` version.


## Build Checklist

Use this checklist when creating a new version.

- [ ] Version documented (refer to [Version Guidelines](#version-guidelines) and [Docs](https://hatch.pypa.io/1.9/version/#versioning)).
- [ ] RC Version updated: `hatch version rc`
- [ ] Passing Tests, linting: (**TODO**: run tests command)
- [ ] Build RC Packages: `hatch build`
- [ ] Test package on target, especially package dependencies. (**TODO**: include tests in package?)
- [ ] Version finalized: `hatch version release`
- [ ] git: commit and tag version (tag only major.minor versions)
- [ ] Build final package: `hatch build`
- [ ] Archive package wheel and sdist.


## Version History


### 1.6.1 TBD (TBD)

- Fix Runtime Logger from changing with system clock changes.
- Reduce log messages for unknown GPS Mode 0.
- Add video MJPEG Server endpoint for recording and downloading video recording.

Commit ID: TBD

### 1.6.0 Various Improvements and Initial Pipeline Autotracking (2025-04-27)

- Prepare for pipeline autotracking.
- Add `track_pipeline` boolean, `track_timeout` float to the config.
- Add message timestamp `ts` to sensors and version endpoints.
- Add camera offset param to mjpeg_webserve. Add `ts` to version endpoint.
- Record mock rangefinder data.
- Fix (suppress) GPS error messages when there is no GPS device connected.
- Add RMLD F1 value `gas_f1` to sensors endpoint.
- Improved finding serial connections to RMLD and Gimbal.

Commit ID: e23c06d05a38ce2c4c09be24fb0051584233f35f

### 1.5.0 Additional Logs and RMLD Tools (2024-12-31)

- Add Roll Motor and System Power stats to Gimbal Logs.
- Add Runtime Hours to logs, config, version endpoint, and status page.
- Add final info log message when terminating the program.
- Add RMLD calibration tool.
- Updated update_time_gps tool to use RMLD time as a backup.

Commit ID: 2425397d12c5d7b16aeb90ea7181bbc1a6ff5a6e

### 1.4.3 Add Pitch and Yaw Gimbal Data to Logging / Echo Server (2024-11-18)

- Add Pitch and Yaw Gimbal Data to Logging / Echo Server.
- Bumped Echo Server PROTOCOL to 2.

Commit ID: 580840381a679aa7abfb4cdd439051d2c773f60d

### 1.4.2 Logging Improvements and Echo Server Gimbal Data (2024-11-17)

- Add Pod Designation to the log outputs.
- Version and Pod Designation to the new '/version' server endpoint.
- Add Pod Designation and Version to status page.
- Added functionality to delete reports using the status page and the new
  'delete_report_data' server endpoint.
- Added gimbal data to the echo server (Angle message type).

Commit ID: 46d4d5d532fdcdf4447d617ff8c3defff159aa47

### 1.4.1 Rangefinder Readings and RMLD Faults Fixes (2024-11-16)

- GPS Fix no longer required to get rangefinder distance.
- Coordinates are not sent if they are all 0.0.
- Now connects to the RMLD even if it is faulting with no self-test flags field.

Commit ID: 02e8d9f335f8e960066aaebfbfbeec6775c0398f

### 1.4.0 Moderate Additions (2024-11-15)

- Rearranged reporting module. Fixed nuances with data loggers.
- Added nah.tools.serial submodule.
- Added RMLD CSV logger which automatically takes the time offset into account.
- Incorporated rangefinder. Added "rf1_m" and "rf1_ts" to sensors endpoint.
- Added "height_m" to sensors endpoints. Estimates altitude based on the
  rangefinder distance and the pod's roll angle.
- Added rangefinder to the echo server.
- Gimbal will reset if it no longer gets periodic angle data.
- Fixed video stream on status view.
- The status view now stops data requests when it loses focus.

Commit ID: 0243a982e10e9c1c378434f3aa1f6a3bf18e545b

### 1.3.1 Bugfix (2024-08-08)

- Fixed GPS timestamp ms parsing error resulting in GPS resetting.
- Fixed GPS log name.

Commit ID: c7c354075ac88840688272eea005779714c993d6

### 1.3 Minor Additions (2024-07-29)

- Added a 60 second image buffer and updated the html of the MJPEG server.
- Fixed CSV headers not getting rewritten when new logs were created.
- Shutdown monitor tool added that uses the UPS's STA pulse. Sub-module
  created to hold both tools.
- Added -u flag (for unbuffered output) to some of the tool's systemd
  scripts so output gets logged to journalctl.

Commit ID: 2ef17be41e20f91a38850c646c19034e0dd17324

### 1.2 Self-Test and Gimbal Update (2024-07-01)

- A self-test functionality has been added to the RMLD threads.
- This self-test can be initiated by doing a GET on the `init_selftest` endpoint.
- The `gas_status` field `sensors` endpoint has new values for seeing that the
  self-test is running (2) and that it failed (4).
- Roll axis (gimbal) controller positioning added.
- RMLD, Gimbal version logging added.
- GPS time offset added to the log.
- MJPEG and GPS time update scripts moved into `nah.tools` submodule.
- Added auto_shutdown tool based on RPi UPSPack Standard V3P.

Commit ID: 5e323d648d55a26e1a4408c1a2db9bbf5fbc7e69

### 1.1 Echo Server (2024-03-21)

- Implements an echo server for periodic data on port 8082.
  - Refer to document: Echo Server Protocol, Revision: A.
- RMLD now uses the [`maverage`](https://pypi.org/project/maverage/) package.

Commit ID: bbed87d59da8a026ce8ced8d730770d1e718cf22

### 1.0 Initial Package (2024-02-23)

- Restructured code into the nah package using Hatch.
- Displays package version in logs.

Commit ID: 95812cb54ec5d3a78ac48fc682a2298a0aebd1c5
