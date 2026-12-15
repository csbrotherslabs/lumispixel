"""Attempt evidence written within the caller's locked job transaction."""
from django.utils import timezone
from .models import ProcessingAttempt

SOURCES = {"gallery": "gallery_job_id", "face": "face_job_id", "semantic": "semantic_job_id"}


def begin_attempt(pipeline, job_id, sequence):
    scope = {SOURCES[pipeline]: job_id}
    now = timezone.now()
    ProcessingAttempt.objects.filter(**scope, outcome="active").exclude(sequence=sequence).update(
        outcome="interrupted", observed_at=now)
    ProcessingAttempt.objects.get_or_create(**scope, sequence=sequence, defaults={
        "started_at": now, "observed_at": now, "outcome": "active"})


def finish_attempt(pipeline, job_id, sequence, outcome):
    if outcome not in ("completed", "failed", "retry", "cancelled", "interrupted"):
        raise ValueError("Unknown attempt outcome")
    # Missing historical attempts remain missing. Old/duplicate completions are no-ops.
    now = timezone.now()
    scope = {SOURCES[pipeline]: job_id}
    row = ProcessingAttempt.objects.filter(**scope, sequence=sequence, outcome="active").first()
    if row is not None:
        # A wall-clock correction must not create negative execution time.
        if outcome != "interrupted" and now < row.started_at:
            outcome = "interrupted"
        ProcessingAttempt.objects.filter(pk=row.pk, outcome="active").update(
            outcome=outcome, observed_at=now, ended_at=None if outcome == "interrupted" else now)
