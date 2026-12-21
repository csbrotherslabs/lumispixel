#!/usr/bin/env python3
"""Report test skip reasons and require critical PostgreSQL/browser evidence."""
import argparse
import re
from pathlib import Path

POSTGRES_REQUIRED = (
    "test_two_workers_record_one_threshold_obligation",
    "test_concurrent_credit_and_payment_cannot_over_settle",
    "test_draft_request_serializes_with_unpublish",
    "test_same_studio_empty_slot_serializes",
    "test_two_studios_cannot_double_book_shared_person",
    "test_only_one_reservation_can_consume_remaining_capacity",
    "test_disabled_postgresql_assignment_trigger_is_rejected",
    "test_database_reports_supported_postgresql_version",
)
TEST_LINE = re.compile(r"^(test_[^ ]+)\s+\(([^)]+)\)\s+\.\.\.(.*)$")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("log")
    parser.add_argument("--require-postgres", action="store_true")
    parser.add_argument("--no-skips", action="store_true")
    args = parser.parse_args()
    text = Path(args.log).read_text(encoding="utf-8-sig", errors="replace")
    # Windows PowerShell redirects some console output as UTF-16.
    if "\x00" in text[:100]:
        text = Path(args.log).read_text(encoding="utf-16")
    seen, skipped = set(), []
    for line in text.splitlines():
        match = TEST_LINE.match(line)
        if not match:
            continue
        name, qualified, outcome = match.groups()
        seen.add(name)
        if "skipped " in outcome:
            skipped.append((name, qualified, outcome.strip()))
    summary = re.findall(r"^OK(?: \(skipped=(\d+)\))?\s*$", text, re.MULTILINE)
    if not summary:
        raise SystemExit("No successful Django test summary found.")
    expected = int(summary[-1] or 0)
    print(f"Skipped tests: {len(skipped)} (summary: {expected})")
    for name, qualified, reason in skipped:
        print(f"{qualified}.{name}: {reason}")
    if len(skipped) != expected:
        raise SystemExit("Skip evidence incomplete; retain a complete verbosity-2 log.")
    if args.no_skips and skipped:
        raise SystemExit("This dedicated suite must not skip tests.")
    if args.require_postgres:
        absent = set(POSTGRES_REQUIRED) - seen
        not_run = set(POSTGRES_REQUIRED) & {row[0] for row in skipped}
        if absent or not_run:
            raise SystemExit(f"Required PostgreSQL tests missing={sorted(absent)}, skipped={sorted(not_run)}")


if __name__ == "__main__":
    main()
