"""Export the FastAPI OpenAPI 3.x specification deterministically to docs/openapi.json."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Provide throwaway non-production settings strictly for schema introspection if unset.
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("SECRET_KEY", "openapi-export-placeholder-key-not-used-at-runtime-0001")
os.environ.setdefault("ENABLE_IN_APP_SCHEDULER", "false")

from app.main import app  # noqa: E402


def main() -> int:
    output_path = PROJECT_ROOT / "docs" / "openapi.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    spec = app.openapi()
    output_path.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Exported OpenAPI spec to {output_path} ({len(spec.get('paths', {}))} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
