# Epsilon Middleware

AWS Lambda middleware for extracting data from PostgreSQL databases based on Epsilon archetype definitions.

## Overview

This middleware receives requests with `dataset_id` and `archetype_id`, fetches the archetype schema from the Epsilon API, generates SQL queries with appropriate JOINs, executes them against PostgreSQL, and returns the results as CSV.

## Architecture

```
Request -> Lambda Handler -> Epsilon API (get archetype + credentials)
                          -> Query Builder (generate SQL with JOINs)
                          -> Database Service (execute query)
                          -> CSV Generator (format results)
                          -> Response (CSV content)
```

## Project Structure

```
middleware/
├── src/
│   ├── config/
│   │   └── settings.py       # Configuration management
│   ├── services/
│   │   ├── api_client.py     # Epsilon API client
│   │   ├── database_service.py # PostgreSQL operations
│   │   ├── query_builder.py  # SQL generation
│   │   └── csv_generator.py  # CSV formatting
│   ├── models/
│   │   └── schemas.py        # Pydantic models
│   ├── exceptions/
│   │   └── custom_exceptions.py # Custom exceptions
│   ├── utils/
│   │   └── helpers.py        # Utility functions
│   └── handler.py            # Lambda entry point
├── tests/
│   ├── unit/                 # Unit tests
│   └── integration/          # Integration tests
├── requirements.txt
└── pyproject.toml
```

## Installation

### Development Setup

```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment file and configure
cp .env.example .env
# Edit .env with your configuration
```

## Configuration

Environment variables required:

| Variable | Description | Required |
|----------|-------------|----------|
| `EPSILON_API_BASE_URL` | Base URL for Epsilon API | Yes |
| `EPSILON_CLIENT_ID` | Client ID for API auth | Yes |
| `EPSILON_CLIENT_SECRET` | Client secret for API auth | Yes |
| `API_TIMEOUT` | API request timeout (seconds) | No (default: 30) |
| `API_MAX_RETRIES` | Max retry attempts | No (default: 3) |
| `DB_CONNECTION_TIMEOUT` | DB connection timeout | No (default: 10) |
| `DB_QUERY_TIMEOUT` | Query execution timeout | No (default: 120) |
| `LOG_LEVEL` | Logging level | No (default: INFO) |

## Usage

### Lambda Invocation

```json
{
    "dataset_id": "ds_12345",
    "archetype_id": "arch_67890"
}
```

### Response

Success (200):
```
Content-Type: text/csv
Content-Disposition: attachment; filename=data.csv

Age,BloodPressure
25,120/80
35,130/85
```

Error (4xx/5xx):
```json
{
    "error": "Error message",
    "details": {}
}
```

## Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src --cov-report=html

# Run only unit tests
pytest tests/unit/

# Run specific test file
pytest tests/unit/test_query_builder.py -v
```

## Deployment

### AWS Lambda

1. Install production dependencies:
```bash
pip install -r requirements.txt -t package/
```

2. Copy source code:
```bash
cp -r src/ package/
```

3. Create deployment package:
```bash
cd package && zip -r ../deployment.zip .
```

4. Configure Lambda:
   - Handler: `src.handler.handler`
   - Runtime: Python 3.9+
   - Memory: 256 MB (adjust as needed)
   - Timeout: 5 minutes
   - Environment variables: Set as per Configuration section

## API Endpoints Used

### Get Archetype
```
GET /datasets/{dataset_id}/archetypes/{archetype_id}
```

### Get Credentials
```
GET /datasets/{dataset_id}/credentials
```

## Error Handling

| Status Code | Scenario |
|-------------|----------|
| 400 | Invalid request or schema |
| 401 | API authentication failed |
| 404 | Resource not found |
| 429 | Rate limit exceeded |
| 500 | Internal error |
| 502 | API communication error |
| 503 | Database unavailable |

## License

MIT

## Secret scanning

CI runs [gitleaks](https://github.com/gitleaks/gitleaks) on every PR and blocks commits that add secrets. Run the same check locally before each commit:

```bash
brew install gitleaks            # or download a release binary
git config core.hooksPath .githooks
```
