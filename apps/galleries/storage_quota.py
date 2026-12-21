"""Studio-wide quota admission, independent of a member's visibility.

Admission writers lock the subscription row before checking and consuming quota.
Completion atomically exchanges a reservation for gallery usage; both totals
are read in one SQL statement so a concurrent completion cannot be counted
twice or missed. Abort/deletion only release capacity.
"""
from dataclasses import dataclass

from django.db import connection
from django.db.models import BigIntegerField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Subscription
from apps.billing.services import PlanConfigurationError, ensure_subscription, get_allowance
from .models import Gallery, GalleryMultipartUpload


@dataclass(frozen=True)
class StorageQuota:
    used: int
    reserved: int
    limit: int | None

    @property
    def remaining(self):
        return None if self.limit is None else max(self.limit - self.used - self.reserved, 0)

    def permits(self, size):
        return size > 0 and (self.remaining is None or size <= self.remaining)


def storage_limit(studio):
    allowance = get_allowance(studio, "storage_bytes")
    if allowance.is_unlimited or allowance.is_custom:
        return None
    if allowance.value is None or allowance.value < 0:
        raise PlanConfigurationError("Numeric storage allowance is invalid.")
    return allowance.value


def storage_quota(studio, *, lock=False):
    if lock:
        if not connection.in_atomic_block:
            raise RuntimeError("Quota admission requires a transaction.")
        subscription = ensure_subscription(studio)
        Subscription.objects.select_for_update().get(pk=subscription.pk)
    totals = quota_population(PhotographerProfile.objects.filter(pk=studio.pk)).values_list("quota_used", "quota_reserved").get()
    return StorageQuota(int(totals[0]), int(totals[1]), storage_limit(studio))


def quota_population(queryset):
    """Shared admission population; one statement, no entitlement provisioning."""
    used = Gallery._base_manager.filter(photographer_id=OuterRef("pk")).order_by().values(
        "photographer_id").annotate(total=Sum("storage_used")).values("total")
    reserved = GalleryMultipartUpload._base_manager.filter(photographer_id=OuterRef("pk"),
        completed_at__isnull=True, aborted_at__isnull=True).order_by().values(
        "photographer_id").annotate(total=Sum("file_size")).values("total")
    return queryset.annotate(
        quota_used=Coalesce(Subquery(used, output_field=BigIntegerField()), Value(0), output_field=BigIntegerField()),
        quota_reserved=Coalesce(Subquery(reserved, output_field=BigIntegerField()), Value(0), output_field=BigIntegerField()),
    )
