"""Static acceptance-routing audit, not a test execution or release decision."""
import ast
from dataclasses import dataclass
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
DJANGO = ".github/workflows/django-tests.yml"


@dataclass(frozen=True)
class Route:
    group: str
    path: str
    mode: str
    marker: str = ""


# Existing gates rather than duplicate suites. Explicit local checks cannot
# be inferred from Django discovery or a green required CI context.
ROUTES = (
    Route("integration","apps/internal_ops/test_iw16_priorities.py","ci_explicit","apps.internal_ops.test_iw16_priorities"),
    Route("integration","apps/internal_ops/test_iw16_controls.py","ci_explicit","apps.internal_ops.test_iw16_controls"),
    Route("integration","apps/internal_ops/test_iw16_navigation.py","ci_explicit","apps.internal_ops.test_iw16_navigation"),
    Route("integration","apps/internal_ops/test_module_access.py","ci_explicit","apps.internal_ops.test_module_access"),
    Route("integration","apps/internal_ops/test_iw3_performance.py","ci_explicit","apps.internal_ops.test_iw3_performance"),
    Route("integration","apps/internal_ops/test_iw5_intelligence.py","ci_explicit","apps.internal_ops.test_iw5_intelligence"),
    Route("scope","apps/internal_ops/test_iw64_customer_privacy.py","discovery"),
    Route("integration","apps/internal_ops/test_iw7_acceptance.py","discovery"),
    Route("integration","apps/internal_ops/test_iw8_batch_d.py","discovery"),
    Route("scope","apps/internal_ops/test_iw17_security.py","discovery"),
    Route("scope","apps/internal_ops/test_record_scope.py","discovery"),
    Route("scope","apps/accounts/test_auth_security.py","discovery"),
    Route("scope","apps/accounts/test_login_throttle.py","discovery"),
    Route("scope","apps/accounts/test_password_recovery.py","discovery"),
    Route("journeys","apps/internal_ops/test_iw18_business_continuity.py","discovery"),
    Route("journeys","apps/galleries/test_critical_workflows.py","ci_explicit","apps.galleries.test_critical_workflows"),
    Route("journeys","apps/galleries/tests/test_delivery_golden_path.py","ci_explicit","--pattern=test_delivery_golden_path.py"),
    Route("journeys","apps/galleries/tests/test_client_mobile_designs.py","ci_explicit","--pattern=test_client_mobile_designs.py"),
    Route("journeys","apps/galleries/tests/test_client_permission_browser_matrix.py","ci_explicit","--pattern=test_client_permission_browser_matrix.py"),
    Route("journeys","apps/dashboard/test_studio_release_browser.py","ci_explicit","apps.dashboard.test_studio_release_browser"),
    Route("finance","apps/internal_ops/test_iw9_reconciliation_optimization.py","discovery"),
    Route("finance","apps/internal_ops/test_iw15_finance_resources.py","ci_explicit","apps.internal_ops.test_iw15_finance_resources"),
    Route("finance","apps/internal_ops/test_iw10_batch_a.py","ci_explicit","apps.internal_ops.test_iw10_batch_a"),
    Route("automation","apps/internal_ops/test_iw11_incidents.py","ci_explicit","apps.internal_ops.test_iw11_incidents"),
    Route("scope","apps/internal_ops/test_iw13_governance.py","ci_explicit","apps.internal_ops.test_iw13_governance"),
    Route("reporting","apps/internal_ops/test_iw14_workspace.py","ci_explicit","apps.internal_ops.test_iw14_workspace"),
    Route("automation","apps/automation/test_iw12_execution.py","ci_explicit","apps.automation.test_iw12_execution"),
    Route("automation","apps/notifications/test_provider_reconciliation.py","ci_explicit","apps.notifications.test_provider_reconciliation"),
    Route("automation","apps/internal_ops/iw16_concurrency_acceptance.py","ci_explicit","apps.internal_ops.iw16_concurrency_acceptance"),
    Route("reporting","apps/internal_ops/test_iw15_business.py","ci_explicit","apps.internal_ops.test_iw15_business"),
    Route("reporting","apps/internal_ops/test_iw15_execution.py","ci_explicit","apps.internal_ops.test_iw15_execution"),
    Route("browser","apps/internal_ops/iw4_browser_acceptance.py","ci_explicit","apps.internal_ops.iw4_browser_acceptance"),
    Route("browser","apps/internal_ops/support_browser_acceptance.py","ci_explicit","apps.internal_ops.support_browser_acceptance"),
    Route("browser","apps/internal_ops/iw11_workspace_browser_acceptance.py","ci_explicit","apps.internal_ops.iw11_workspace_browser_acceptance"),
    Route("browser","apps/internal_ops/iw12_workspace_browser_acceptance.py","ci_explicit","apps.internal_ops.iw12_workspace_browser_acceptance"),
    Route("browser","apps/internal_ops/iw13_workspace_browser_acceptance.py","ci_explicit","apps.internal_ops.iw13_workspace_browser_acceptance"),
    Route("browser","apps/internal_ops/iw14_browser_acceptance.py","ci_explicit","apps.internal_ops.iw14_browser_acceptance"),
    Route("browser","apps/internal_ops/iw15_browser_acceptance.py","ci_explicit","apps.internal_ops.iw15_browser_acceptance"),
    Route("browser","apps/internal_ops/iw16_browser_acceptance.py","ci_explicit","apps.internal_ops.iw16_browser_acceptance"),
    Route("supplemental","apps/accounts/iw18_auth_throttle_redis_acceptance.py","explicit_local"),
    Route("supplemental","apps/internal_ops/iw17_recovery_acceptance.py","explicit_local"),
    Route("supplemental","apps/internal_ops/iw17_restore_acceptance.py","explicit_local"),
    Route("supplemental","apps/internal_ops/iw18_gunicorn_launcher_acceptance.py","explicit_local"),
    Route("supplemental","apps/internal_ops/iw18_multiprocess_acceptance.py","explicit_local"),
    Route("supplemental","apps/internal_ops/iw18_monitor_transport_acceptance.py","explicit_local"),
)


def audit(root, routes=ROUTES):
    root=Path(root)
    workflow=(root/DJANGO).read_text(encoding="utf-8")
    errors=[]
    seen=set()
    counts={mode:0 for mode in ("ci_explicit","discovery","explicit_local")}
    for route in routes:
        if route.path in seen:
            errors.append("Duplicate route: "+route.path)
        seen.add(route.path)
        if route.mode not in counts:
            errors.append("Invalid route classification: "+route.path)
            continue
        counts[route.mode]+=1
        name=Path(route.path).name
        if route.mode=="discovery":
            if not name.startswith("test"):
                errors.append("Discovery route not named as test: "+route.path)
            if route.marker:
                errors.append("Discovery route has invalid explicit marker: "+route.path)
        elif route.mode=="ci_explicit":
            if not route.marker or route.marker not in workflow:
                errors.append("Missing explicit CI reference: "+route.path)
        elif route.marker or name.startswith("test"):
            errors.append("Supplemental route must be explicit and non-discovered: "+route.path)
        try:
            code=ast.parse((root/route.path).read_text(encoding="utf-8"))
        except (OSError,SyntaxError,UnicodeError):
            errors.append("Missing or invalid acceptance module: "+route.path)
            continue
        if not any(isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and
                   node.name.startswith("test_") for node in ast.walk(code)):
            errors.append("No local test definition found: "+route.path)
    return counts,errors


def main():
    try:
        counts,errors=audit(ROOT)
    except (OSError,UnicodeError):
        print("IW18 continuity routing could not read required workflow.",file=sys.stderr)
        return 1
    if errors:
        for error in errors:
            print(error,file=sys.stderr)
        return 1
    print("IW18 continuity routes verified (static only): "+", ".join(f"{k}={v}" for k,v in counts.items()))
    print("No tests executed; required CI, supplemental execution and infrastructure evidence remain separate.")
    return 0


if __name__=="__main__":
    sys.exit(main())
