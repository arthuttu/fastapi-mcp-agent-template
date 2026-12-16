"""
This script generates the OpenAPI specification for the FastAPI application and saves it to a JSON file
"""

import json
from pathlib import Path

from commute.main import app

output_path = Path(__file__).resolve().parents[1] / "api" / "openapi.json"
output_path.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
