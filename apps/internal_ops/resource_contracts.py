"""IW10 resource evidence contracts. No collection or domain mutation on read.

The IW5 registry remains authoritative for its existing stock/flow definitions.
These contracts describe additional resource reporting boundaries; availability
is not inferred from configured providers or subscription catalog values.
"""
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType

from django.core.exceptions import PermissionDenied, ValidationError

from .access import Capability, fresh_capability_actor


@dataclass(frozen=True)
class ResourceContract:
    key: str
    label: str
    capability: Capability
    source: str
    unit: str
    kind: str
    basis: str
    availability: str
    version: int = 1


A = Capability.AI_READ
S = Capability.STORAGE_READ
C = Capability.INFRASTRUCTURE_COST_READ
_CONTRACTS = (
    ResourceContract("ai.gallery_jobs", "Gallery-level jobs", A, "ai_engine.AIJob", "count", "stock",
        "Retained ownership-consistent jobs by current status; excludes separate indexing pipelines.", "live"),
    ResourceContract("ai.face_jobs", "Face indexing jobs", A, "visual_search.FaceIndexJob", "count", "stock",
        "Separate photo-level job population; never infer credit consumption.", "live"),
    ResourceContract("ai.semantic_jobs", "Semantic indexing jobs", A, "visual_search.SemanticIndexJob", "count", "stock",
        "Separate photo-level population; only new observed attempts have timing evidence.", "live"),
    ResourceContract("ai.attempt_duration", "Attempt execution time", A, "ai_engine.ProcessingAttempt", "seconds", "flow",
        "Elapsed time per observed attempt, not CPU time or original queue age; interrupted attempts have no duration.", "live"),
    ResourceContract("ai.worker_health", "Worker availability", A, "ai_engine.WorkerObservation", "count", "stock",
        "Responding workers only; no response is unavailable and broker connectivity is not worker health.", "live"),
    ResourceContract("ai.credit_balance", "Credit balance", A, "billing.AIUsageAccount / AIUsagePeriod", "units", "stock",
        "Persisted current included allowance; purchased reservations span all periods. Missing period is unknown; units are not payment evidence.", "live"),
    ResourceContract("ai.credit_movements", "Credit movements", A, "billing.AIUsageTransaction", "units", "flow",
        "Reserve, settle, release, reverse and grant remain separate event kinds; reconcile persisted counters against ledger without modifying evidence.", "live"),
    ResourceContract("storage.logical_bytes", "Logical gallery bytes", S, "galleries.Gallery.storage_used", "bytes", "stock",
        "Retained ownership-consistent gallery population; not physical bytes or the admission population.", "live"),
    ResourceContract("storage.committed_bytes", "Committed quota bytes", S, "galleries.storage_quota", "bytes", "stock",
        "All billed gallery bytes plus active multipart reservations; no provisioning from reporting.", "live"),
    ResourceContract("storage.physical_bytes", "Physical object bytes", S, "internal_ops.StorageInventoryObservation", "bytes", "stock",
        "Explicit bounded B2 gallery-prefix version listing; current and retained bytes, partial and stale evidence labelled. Excludes unfinished multipart parts and other buckets. Pending live provider verification.", "pending"),
    ResourceContract("storage.uploads", "Multipart and deletion observations", S, "GalleryMultipartUpload / GalleryStorageDeletion", "count", "stock",
        "Operational state, not confirmed provider inventory; no cleanup mutation.", "live"),
    ResourceContract("cost.storage", "Object storage cost", C, "internal_ops.InfrastructureCostRecord (reviewed imports)", "currency", "flow",
        "Reviewed closed-month provider-reported imports and separately estimated rate-based costs; GB-months are distinct from point-in-time bytes.", "pending"),
    ResourceContract("cost.transfer", "Bandwidth and transfer cost", C, "internal_ops.InfrastructureCostRecord (reviewed imports)", "currency", "flow",
        "Billable transfer quantities, not downloaded logical gallery size.", "pending"),
    ResourceContract("cost.cdn", "CDN and request cost", C, "internal_ops.InfrastructureCostRecord (reviewed imports)", "currency", "flow",
        "Provider billable requests and delivery, without duplicate transfer charges.", "pending"),
    ResourceContract("cost.compute", "Compute and AI cost", C, "internal_ops.InfrastructureCostRecord (reviewed imports)", "currency", "flow",
        "Shared compute cost pool; credits and runtime alone are not cost evidence.", "pending"),
    ResourceContract("cost.database", "Database cost", C, "internal_ops.InfrastructureCostRecord (reviewed imports)", "currency", "flow",
        "Provider-reported charges; account attribution requires an explicit allocation policy.", "pending"),
    ResourceContract("cost.redis", "Redis and background processing cost", C, "internal_ops.InfrastructureCostRecord (reviewed imports)", "currency", "flow",
        "Exclude amounts already represented in shared compute pools.", "pending"),
    ResourceContract("cost.allocation", "Allocated infrastructure cost", C, "internal_ops.InfrastructureAllocationRun / InfrastructureCostAllocation", "currency", "flow",
        "Provider-reported cost pools reconcile to estimated allocated plus unallocated amounts; no cross-currency sums. No automatic allocation.", "pending"),
    ResourceContract("cost.collections", "Verified platform collections", C, "IW9 verified platform payment contract", "currency", "flow",
        "Expected commercial terms and photographer client payments are not platform collections.", "pending"),
    ResourceContract("cost.profitability", "Profitability", C, "Verified revenue and complete expense evidence (planned)", "currency", "flow",
        "Unavailable without sufficient revenue and expense evidence.", "pending"),
)
RESOURCE_CONTRACTS = MappingProxyType({c.key: c for c in _CONTRACTS})


@dataclass(frozen=True)
class ResourceReading:
    """Strict boundary for future measured/estimated resource observations.

    Freshness and coverage are independent of cost provenance. No persisted
    observation is introduced in Batch A; producer services arrive later.
    """
    key: str
    value: Decimal | int | None
    status: str
    provenance: str
    currency: str = ""
    evidence_reference: str = ""

    def __post_init__(self):
        contract = RESOURCE_CONTRACTS.get(self.key)
        if contract is None or self.status not in ("current", "stale", "partial", "unavailable"):
            raise ValidationError("Invalid resource reading.")
        if self.status == "unavailable":
            if self.value is not None or self.provenance != "unavailable" or self.currency or self.evidence_reference:
                raise ValidationError("Unavailable observations cannot contain evidence or values.")
            return
        if self.key == "cost.profitability":
            raise ValidationError("Profitability requires a future verified revenue and expense contract.")
        if self.key == "cost.collections" and self.provenance != "provider_reported":
            raise ValidationError("Collections cannot be estimated.")
        if self.key == "cost.allocation" and self.provenance != "estimated":
            raise ValidationError("Allocated costs must retain calculated provenance.")
        if self.provenance not in ("measured", "provider_reported", "estimated"):
            raise ValidationError("Invalid resource provenance.")
        if not isinstance(self.value, (int, Decimal)) or isinstance(self.value, bool) or not Decimal(self.value).is_finite():
            raise ValidationError("A finite exact value is required.")
        if self.value < 0 and self.key != "cost.profitability":
            raise ValidationError("Negative resource consumption is invalid.")
        if contract.unit in ("count", "bytes", "units") and self.value != int(self.value):
            raise ValidationError("Integral resource units required.")
        if not isinstance(self.evidence_reference, str) or not self.evidence_reference.strip() or len(self.evidence_reference) > 160:
            raise ValidationError("Bounded evidence reference required.")
        if contract.unit == "currency":
            if (not isinstance(self.currency, str) or len(self.currency) != 3 or
                    not self.currency.isascii() or not self.currency.isalpha() or not self.currency.isupper()):
                raise ValidationError("Explicit currency required.")
            if self.provenance == "measured":
                raise ValidationError("Monetary evidence requires reported or estimated provenance.")
        elif self.currency or self.provenance == "provider_reported":
            raise ValidationError("Invalid quantity provenance.")


def contract_rows(user, domain):
    capability = {"ai": A, "storage": S, "cost": C}.get(domain)
    if capability is None:
        raise PermissionDenied
    fresh_capability_actor(user, capability)
    return tuple({"label": c.label, "source": c.source, "unit": c.unit, "kind": c.kind,
                  "basis": c.basis, "version": c.version,
                  "availability": "Existing source" if c.availability == "live" else "Unavailable"}
                 for c in _CONTRACTS if c.capability == capability)


def select_section(request, sections):
    """Allowlisted bookmark state; an unknown section does not trigger a scan."""
    from django.http import Http404
    value = request.GET.get("section", "overview")
    if value not in sections:
        raise Http404("Resource section not found.")
    return value
