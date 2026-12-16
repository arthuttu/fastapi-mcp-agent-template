import json

from commute.main import app
from commute.scripts.export_openapi import output_path


def test_that_generated_openapi_doc_is_up_to_date() -> None:
    """Check that the generated OpenAPI spec is up to date."""

    commited = json.loads(output_path.read_text(encoding="utf-8"))
    live = app.openapi()
    assert commited == live, "openapi.json is stale. Run `make gen-openapi`."
