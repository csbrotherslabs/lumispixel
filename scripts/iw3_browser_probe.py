"""Measure authenticated internal pages on an explicitly isolated loopback server.

Use the existing config.settings_internal_performance profile. User signs in
manually; no credentials, session cookies, HTML, URLs or identifiers are saved.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from iw3_profile_report import ROUTES

PATHS = {
    "dashboard": "/internal/", "customers": "/internal/customers/",
    "employees": "/internal/employees/", "tickets": "/internal/tickets/",
    "ai_operations": "/internal/ai-operations/", "storage_operations": "/internal/storage-operations/",
    "billing_operations": "/internal/billing-operations/", "automation_center": "/internal/automation/",
    "email_exceptions": "/internal/automation/email/", "email_operations": "/internal/automation/email/operations/",
    "approvals": "/internal/approvals/", "audit": "/internal/audit/", "system": "/internal/system/",
}
OBSERVER = """
window.__iw3 = {lcp: null};
try {
  const observer = new PerformanceObserver(list => {
    const entries = list.getEntries();
    if (entries.length) window.__iw3.lcp = entries[entries.length-1].startTime;
  });
  observer.observe({type: 'largest-contentful-paint', buffered: true});
} catch (_) {}
"""
MEASURE = """
() => {
  const n = performance.getEntriesByType('navigation')[0];
  return {ttfb_ms: n.responseStart - n.requestStart,
          response_end_ms: n.responseEnd,
          dom_content_loaded_ms: n.domContentLoadedEventEnd,
          load_ms: n.loadEventEnd,
          lcp_ms: window.__iw3 ? window.__iw3.lcp : null};
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", default="http://127.0.0.1:8765")
    parser.add_argument("--samples", type=int, default=31)
    parser.add_argument("--output", required=True)
    parser.add_argument("--server-log")
    parser.add_argument("--server-output")
    args = parser.parse_args()
    if args.origin != "http://127.0.0.1:8765":
        parser.error("Only the audited loopback server http://127.0.0.1:8765 is supported.")
    if not 31 <= args.samples <= 100:
        parser.error("Use 31–100 samples per route.")
    if bool(args.server_log) != bool(args.server_output):
        parser.error("Supply both server log and server output, or neither.")
    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        # Diagnostics should not contact external origins. This limits browser
        # measurements to the loopback app and its local assets.
        context.route("**/*", lambda route: route.continue_()
            if route.request.url.startswith(args.origin + "/") else route.abort())
        context.add_init_script(OBSERVER)
        page = context.new_page()
        page.goto(args.origin + PATHS["dashboard"])
        input("Sign in manually as an authorized synthetic superuser, then press Enter here. ")
        if urlsplit(page.url).path != PATHS["dashboard"]:
            raise RuntimeError("Expected authenticated Internal Workspace dashboard.")
        offset = Path(args.server_log).stat().st_size if args.server_log else 0
        for sample in range(args.samples):
            for route in ROUTES:
                response = page.goto(args.origin + PATHS[route], wait_until="load")
                if response is None or response.status != 200 or urlsplit(page.url).path != PATHS[route]:
                    raise RuntimeError(f"Unexpected navigation outcome for {route}")
                page.wait_for_timeout(700)
                metrics = page.evaluate(MEASURE)
                results.append({"route": route, "sample": sample, **metrics})
            print(f"Completed sample round {sample+1}/{args.samples}")
        browser.close()

    output = Path(args.output)
    if args.server_log and output.resolve() in (Path(args.server_log).resolve(), Path(args.server_output).resolve()):
        raise ValueError("Output paths must be distinct.")
    output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    if args.server_log:
        source = Path(args.server_log)
        destination = Path(args.server_output)
        if source.resolve() == destination.resolve():
            raise ValueError("Server output cannot overwrite input log.")
        with source.open("rb") as stream:
            stream.seek(offset)
            lines = stream.read().decode("utf-8", errors="replace").splitlines()
        allowed = ("event", "route", "status", "html_bytes", "app_ms", "db_queries", "db_ms",
                   "target_mode", "gallery_storage")
        rows = []
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get("event") != "internal_request_timing":
                continue
            if row.get("route") not in {"internal_ops:"+route for route in ROUTES}:
                continue
            safe = {key: row.get(key) for key in allowed}
            safe["database"] = {"connect_ms": row["database"]["connect_ms"]}
            safe["connection_policy"] = {key: row["connection_policy"].get(key) for key in
                ("engine", "max_age", "health_checks", "transaction_pooling")}
            rows.append(safe)
        if len(rows) != args.samples*len(ROUTES):
            raise RuntimeError("Server sample count mismatch. Use a dedicated idle diagnostic server.")
        destination.write_text("\n".join(json.dumps(row) for row in rows)+"\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
