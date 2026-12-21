"""Read-only source inventory; does not load Django, query databases or send mail.

Run from a full checkout: python scripts/audit_email_branding.py
Review dynamic template references manually. The inventory is not proof of runtime coverage.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "email/client_base.html"
SHARED = re.compile(r'{%\s*extends\s+["\']email/client_base\.html["\']')
DOCUMENT = re.compile(r"<!doctype\s+html\b|<html(?:\s|>)", re.I)
QUEUE = {"queue_transactional_email", "send_mail", "send_mass_mail", "mail_admins",
         "mail_managers", "EmailMultiAlternatives", "EmailMessage"}


def is_test(path):
    return (path.name.startswith("test_") or path.name.startswith("tests")
            or any(part in {"tests", "migrations", "__pycache__"} for part in path.parts))


def inventory(root=ROOT):
    templates = root / "templates"
    rows = []
    candidates = set()
    for directory in ("apps", "config"):
        for path in sorted((root / directory).rglob("*.py")):
            if is_test(path):
                continue
            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                    if name in QUEUE:
                        rows.append(f"PRODUCER {path.relative_to(root)}:{node.lineno} {name}")
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    value = node.value
                    if value.endswith(".html") and ("email/" in value or "emails/" in value):
                        candidates.add(value)
    for path in sorted(templates.rglob("*.html")):
        rel = path.relative_to(templates).as_posix()
        if any(part in {"email", "emails"} for part in path.relative_to(templates).parts[:-1]):
            candidates.add(rel)
    findings = []
    for rel in sorted(candidates):
        path = templates / rel
        if not path.is_file():
            findings.append(f"MISSING {rel}")
            continue
        source = path.read_text(encoding="utf-8-sig")
        if rel == BASE or SHARED.search(source):
            rows.append(f"BRANDED {rel}")
        elif DOCUMENT.search(source):
            findings.append(f"UNBRANDED DOCUMENT {rel}")
        else:
            rows.append(f"PARTIAL / REVIEW {rel}")
    return rows, findings


if __name__ == "__main__":
    rows, findings = inventory()
    for line in rows + findings:
        print(line)
    print(f"Inventory: {len(rows)} entries; {len(findings)} unresolved documents/references.")
    print("Review dynamic producers and partials; no email was sent.")
    raise SystemExit(bool(findings))
