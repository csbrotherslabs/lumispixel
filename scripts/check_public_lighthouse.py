"""Offline Lighthouse JSON regression gate; no Node or network required."""
import argparse
import json
import math
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

BUDGETS = Path(__file__).resolve().parents[1] / "config/public_performance_budgets.json"


def load_report(path, profile, audits):
    report = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if report.get("runtimeError"):
        raise ValueError("Lighthouse runtime error")
    config = report["configSettings"]
    if config.get("formFactor") != profile:
        raise ValueError("incorrect profile")
    url = report.get("finalDisplayedUrl") or report.get("finalUrl") or report["requestedUrl"]
    target = urlsplit(url)
    signature = (target.scheme, target.netloc, target.path, target.query,
                 report["lighthouseVersion"], config.get("throttlingMethod"),
                 config.get("throttling"), config.get("screenEmulation"))
    values = {"score": report["categories"]["performance"]["score"]}
    for name in audits:
        values[name] = report["audits"][name]["numericValue"]
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or
           not math.isfinite(v) or v < 0 for v in values.values()) or values["score"] > 1:
        raise ValueError("invalid or unavailable metrics")
    return signature, values


def aggregate(paths, profile, audits):
    reports = [load_report(path, profile, audits) for path in paths]
    signature = reports[0][0]
    if any(item[0] != signature for item in reports):
        raise ValueError("incomparable reports")
    return signature, {key: median(item[1][key] for item in reports)
                       for key in reports[0][1]}


def evaluate(current, baseline, budget):
    failures = []
    if current["score"] < budget["min_performance_score"]:
        failures.append("performance score below minimum")
    for name, limit in budget["max_audits"].items():
        value = current[name]
        if value > limit:
            failures.append(f"{name}: {value:.3f} exceeds {limit}")
        if baseline is not None:
            delta = value - baseline[name]
            threshold = max(budget["min_regression_delta"][name],
                            baseline[name] * budget["max_regression_fraction"])
            if delta > threshold:
                failures.append(f"{name}: regression {delta:.3f} exceeds {threshold:.3f}")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("mobile", "desktop"), required=True)
    parser.add_argument("--report", nargs="+", required=True)
    parser.add_argument("--baseline", nargs="+")
    args = parser.parse_args()
    try:
        budget = json.loads(BUDGETS.read_text(encoding="utf-8"))["lighthouse"]
        signature, current = aggregate(args.report, args.profile, budget["max_audits"])
        baseline = None
        if args.baseline:
            baseline_signature, baseline = aggregate(args.baseline, args.profile, budget["max_audits"])
            if signature != baseline_signature:
                raise ValueError("incomparable baseline")
        failures = evaluate(current, baseline, budget)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print("Invalid or incomparable Lighthouse report(s):", type(error).__name__)
        return 2
    print(json.dumps({"profile": args.profile, "runs": len(args.report),
                      "metrics": current, "baseline": baseline, "failures": failures}, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
