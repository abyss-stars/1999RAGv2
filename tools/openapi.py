"""Export without requiring a running database or secrets."""

import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
from rag1999.entrypoints.api import app

(root / "web").mkdir(exist_ok=True)
(root / "web/openapi.json").write_text(
    json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
    newline="\n",
)
