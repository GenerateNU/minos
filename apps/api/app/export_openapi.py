"""Write the API's OpenAPI schema to openapi.json, for the web app's types.

Run from apps/api: `uv run python -m app.export_openapi`. CI runs it and fails
if the committed file is stale.
"""

import json
from pathlib import Path

from app.main import app

OUT = Path(__file__).resolve().parents[1] / "openapi.json"

if __name__ == "__main__":
    OUT.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
