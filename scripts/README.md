# Validation Scripts

This directory contains scripts for validating Vanguard simulation packages.

## Available Scripts

### validate-simulation-package.py (Python)

Validates simulation packages using Python's jsonschema library.

**Setup:**
```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install jsonschema
```

**Usage:**
```bash
python validate-simulation-package.py <path-to-json-file>
```

### validate-simulation-package.js (Node.js)

Validates simulation packages using ajv (Another JSON Schema Validator).

**Setup:**
```bash
# Install ajv globally
npm install -g ajv ajv-cli

# Or install locally in project
cd /path/to/VangaurdV0.1
npm install ajv
```

**Usage:**
```bash
node validate-simulation-package.js <path-to-json-file>
```

## Example

Validate the example simulation package:

```bash
python validate-simulation-package.py ../schemas/simulation-package.example.json
```

## What the Scripts Check

Both scripts perform the following validations:

1. **JSON Schema Validation** - Ensures the package conforms to the schema definition
2. **Required Fields Check** - Verifies critical fields like RMLD `avg` and `f1` are present
3. **Data Consistency** - Checks:
   - GPS and RMLD data points exist
   - Timestamps are valid and monotonically increasing
   - Start/end times are logical
4. **Status Codes** - Validates GPS and RMLD status codes are within valid ranges
5. **Coordinate Ranges** - Ensures latitude, longitude, altitude are reasonable

## Output

The scripts provide:
- ✅ **Pass/Fail** results for each validation check
- ⚠️ **Warnings** for non-critical issues
- 📊 **Summary statistics** about the package (data points, file size, etc.)

## Exit Codes

- `0` - Validation passed
- `1` - Validation failed or error occurred

## Alternative: Command-line ajv

If you have ajv-cli installed, you can validate directly:

```bash
ajv validate -s ../schemas/simulation-package.schema.json -d your-package.json
```

## Troubleshooting

### Python: "externally-managed-environment" error

Use a virtual environment as shown in the setup instructions above.

### Node.js: "Cannot find module 'ajv'"

Install ajv: `npm install -g ajv` or `npm install ajv` locally.

### Schema not found error

Make sure you're running the script from the `scripts/` directory or provide absolute paths.
