"""Export the OpenAPI document to ``apps/api/openapi.json``.

Usage (from ``apps/api``)::

    uv run python -m app.openapi_export          # write the file
    uv run python -m app.openapi_export --check  # exit 1 if it is stale
"""

import json
import sys
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.main import create_app

OPENAPI_PATH = Path(__file__).resolve().parents[1] / "openapi.json"


def build_openapi() -> dict[str, Any]:
    # No database needed: the schema depends only on routes and models.
    app = create_app(Settings(database_url=None, app_database_url=None))
    return app.openapi()


def render() -> str:
    return json.dumps(build_openapi(), indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    content = render()
    if "--check" in argv:
        current = (
            OPENAPI_PATH.read_text(encoding="utf-8") if OPENAPI_PATH.exists() else ""
        )
        if current.replace("\r\n", "\n") != content:
            print(f"{OPENAPI_PATH} is stale; run: uv run python -m app.openapi_export")
            return 1
        return 0
    OPENAPI_PATH.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {OPENAPI_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
