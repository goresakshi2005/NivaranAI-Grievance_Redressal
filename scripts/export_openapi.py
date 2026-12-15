"""Writes docs/openapi.json. Run from apps/api: `python ../../scripts/export_openapi.py`."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
from app.main import app  # noqa: E402

(ROOT / "docs" / "openapi.json").write_text(json.dumps(app.openapi(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print(len(app.openapi()["paths"]), "paths exported")
