"""Static source call-site inventory; outputs paths, line numbers and symbols only."""
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYMBOLS = {"queue_transactional_email", "require_email", "dispatch_event", "record_event",
           "emit", "owner_event", "enqueue", "shared_task", "register"}


def inventory():
    rows = []
    for path in sorted((ROOT / "apps").rglob("*.py")):
        rel = path.relative_to(ROOT)
        if any(part in {"migrations", "tests", "__pycache__"} for part in rel.parts) or path.name.startswith(("test_", "tests")):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(rel))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                if name in SYMBOLS:
                    rows.append({"path": rel.as_posix(), "line": node.lineno, "symbol": name})
    return sorted(rows, key=lambda row: (row["path"], row["line"], row["symbol"]))


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
