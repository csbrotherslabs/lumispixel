"""Report-only CI planning. Never execute a path or test supplied by a diff."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

FULL = "all-existing-required-jobs"
CORE = {"system", "security", "critical"}
SUITES = {
    "system": ["manage.py check", "manage.py makemigrations --check --dry-run"],
    "security": ["config.test_production_configuration", "apps.galleries.test_private_photo_delivery"],
    "critical": ["apps.galleries.test_critical_workflows", "config.test_postgresql_behavior"],
    "gallery": ["apps.galleries", "apps.dashboard.test_private_gallery_request_browser"],
    "sharing": ["apps.social_previews", "apps.galleries.test_ss1_exports",
                "apps.galleries.test_ss1_links", "apps.galleries.test_ss1_policy",
                "apps.galleries.test_tiled_watermarks", "apps.galleries.test_watermark_density"],
    "browser": ["apps/galleries/tests --pattern=test_client_mobile_designs.py", "apps.galleries.activation_acceptance", "apps.galleries.governance_acceptance",
                "apps.galleries.deletion_browser_acceptance", "apps.galleries.upload_uat_acceptance"],
    "semantic": ["semantic-search-integration.yml"],
    "media": ["media-worker-contracts.yml"],
    "email": ["email-architecture.yml"],
    "public": ["apps.core.test_public_performance_guardrails", "apps.core.test_cinematic_hero_browser"],
}
# These are impact groups. Future executors must deduplicate labels per backend.
GROUPS = {
    "docs": set(),
    "photo": {"gallery", "sharing", "browser", "media", "semantic"},
    "search": {"semantic", "gallery", "browser", "media", "sharing"},
    "marketing": {"public"},
    "mail": {"email"},
}
PHOTO_FILES = {
    "static/js/" + name + ".js" for name in (
        "gallery_sharing", "client_photo_viewer", "client_photo_share", "sharing_settings",
        "social_cards", "client_gallery_interactions", "client_gallery_watermark",
        "client_gallery_pagination", "client_gallery_mobile_grid", "gallery_thumbnail_refresh")
} | {"static/css/gallery_sharing.css", "templates/partials/gallery_social_preview.html",
     "apps/galleries/photo_downloads.py", "apps/galleries/photo_sharing.py",
     "apps/galleries/test_ss1_exports.py", "apps/galleries/test_ss1_links.py",
     "apps/galleries/tests/test_client_mobile_designs.py", "apps/core/templatetags/social_preview.py"}
RISK = re.compile(r"(^|[/_.-])(auth[a-z]*|permissions?|polic(?:y|ies)|security|access|"
                  r"privacy|tenant|settings|models?|migrations?|middleware|signals|"
                  r"storage|urls|routing|celery|dependencies|requirements|conftest|"
                  r"secrets?|tokens?|password|login|roles?|billing|payments?)(?=$|[/_.-])")


def classify(path):
    if (not re.fullmatch(r"[a-zA-Z0-9_./-]+", path) or
            any(part in ("", ".", "..") for part in path.split("/"))):
        return "unknown"
    if path == "README.md" or (path.startswith("docs/") and path.endswith(".md")):
        return "docs"
    if RISK.search(path.lower()):
        return "sensitive"
    if path in PHOTO_FILES or (path.startswith("templates/galleries/") and path.endswith(".html")):
        return "photo"
    if path in {"apps/social_previews/" + name + ".py" for name in (
            "service", "imaging", "cards", "tests", "links", "views", "watermarks", "tasks")}:
        return "photo"
    if path in {"apps/visual_search/query_inference.py"}:
        return "search"
    if path.startswith(("templates/emails/", "templates/email/")) and path.endswith((".html", ".txt")):
        return "mail"
    if path in {"static/css/public_signup_action.css", "static/css/public_get_started.css", "templates/index.html"}:
        return "marketing"
    return "unknown"


def plan(target, paths, error=None):
    reasons = set()
    if target != "dev":
        reasons.add("release" if target == "main" else "unsupported-base")
    if error:
        reasons.add(error)
    if not paths:
        reasons.add("empty-diff")
    if len(paths) > 100:
        reasons.add("large-diff")
    groups = sorted({classify(p) for p in paths})
    reasons.update(set(groups) - GROUPS.keys())
    suites = CORE.union(*(GROUPS.get(k, set()) for k in groups))
    return dict(mode="shadow", base=target if target in ("dev", "main") else "other",
                target_minutes={"dev": "5-10", "main": "15-20"}.get(target),
                changed_count=len(paths), groups=groups, reasons=sorted(reasons),
                profile="full" if reasons else "focused",
                suites=[FULL] if reasons else sorted(suites),
                labels=[] if reasons else sorted({t for k in suites for t in SUITES[k]}))


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL, timeout=30)


def candidate(target, base, head, merge):
    try:
        if not all(re.fullmatch("[a-f0-9]{40}", s) for s in (base, head, merge)):
            return plan(target, [], "invalid-sha")
        actual = git("rev-list", "--parents", "-1", "HEAD").decode().split()
        if actual != [merge, base, head]:
            return plan(target, [], "candidate-mismatch")
        raw = git("diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                  "--ignore-submodules=none", "--name-status", "-z", base, merge, "--")
        tokens = raw.decode().split("\0")
        if tokens.pop() or len(tokens) % 2:
            return plan(target, [], "invalid-diff")
        # Renames are deletion + addition. Preserve both paths and fail broad.
        risk = any(status not in ("A", "M") for status in tokens[::2])
        return plan(target, tokens[1::2], "deletion-or-type-change" if risk else None)
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return plan(target, [], "diff-unavailable")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--merge", required=True)
    args = vars(parser.parse_args())
    report = candidate(**args)
    report["candidate"] = {k: v for k, v in args.items() if re.fullmatch("[a-f0-9]{40}", v)}
    payload = json.dumps(report, indent=2, sort_keys=True)
    print(payload)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf8") as out:
            out.write("## CI1 shadow plan (no checks skipped)\n\n```json\n" + payload + "\n```\n")


if __name__ == "__main__":
    main()
