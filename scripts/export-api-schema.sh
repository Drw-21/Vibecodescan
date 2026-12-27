#!/bin/sh
# Writes the API description, then the TypeScript types the screens use.
set -eu
cd "$(dirname "$0")/../backend"
BUSINESSOS_ENVIRONMENT=test BUSINESSOS_LOG_LEVEL=ERROR uv run -q python -c "
import json, sys
from app.main import app
json.dump(app.openapi(), sys.stdout, indent=1, sort_keys=True)
print()" > ../docs/api/openapi.json
cd ../frontend && npm run -s api:types >/dev/null
