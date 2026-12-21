"""Fixed IW12 metrics. Counts represent retained source evidence, not inferred events."""

AUTOMATION_STOCK = (
    ("platform_pending", "Pending platform jobs", "Current pending platform jobs."),
    ("platform_retry", "Platform retries", "Current platform jobs scheduled for retry."),
    ("platform_running", "Running platform jobs", "Current claimed platform jobs, not worker replies."),
    ("platform_stale", "Stale platform claims", "Running claims older than the execution safety interval; not proof of interruption."),
    ("workflow_pending", "Queued workflow executions", "Current queued photographer workflow executions."),
    ("workflow_retry", "Workflow retries", "Current photographer executions scheduled for retry."),
    ("workflow_running", "Running workflow executions", "Current running photographer workflow executions."),
    ("workflow_failed", "Failed workflow executions", "Current failed photographer executions excluding legacy ambiguous outcomes."),
    ("workflow_uncertain", "Ambiguous workflow executions", "Current legacy failed executions with unknown outcome."),
    ("workflow_overdue", "Overdue workflow executions", "Queued/retry execution eligibility more than 15 minutes ago."),
    ("workflow_stale", "Stale workflow claims", "Running claims older than the execution safety interval; not proof of interruption."),
    ("support_pending", "Pending support notifications", "Current pending support notification events."),
    ("support_retry", "Support notification retries", "Current support events scheduled for retry."),
    ("support_failed", "Failed support notification events", "Current failed support events, not failed email."),
    ("support_overdue", "Overdue support notifications", "Pending/retry support notifications eligible more than 15 minutes ago."),
    ("exceptions_active", "Active automation findings", "Persisted open and acknowledged findings; multiple findings may concern one obligation."),
    ("exceptions_unavailable", "Findings with unavailable evidence", "Active persisted findings whose authoritative source evidence is unavailable."),
    ("exceptions_unassigned", "Unassigned automation findings", "Active persisted findings without an assigned operator."),
    ("exception_sources_expected", "Configured discovery sources", "Current registered exception discovery sources, not all business obligations."),
    ("exception_sources_complete", "Recently traversed discovery sources", "Configured sources with a completed bounded traversal in the preceding hour; not proof of complete reconciliation."),
)

AUTOMATION_FLOW = (
    ("support_committed", "Support events committed", "Retained currently queued support events with finished_at in period; not recipient delivery or attempt history."),
    ("support_superseded", "Support events superseded", "Retained currently superseded support events with finished_at in period."),
)

# Attempt starts and ends are different UTC cohorts. In particular, attempts
# may finish on a later day and interrupted attempts are not job failures.
EXECUTION_ATTEMPT_FLOW = (
    ("attempt_starts", "observed attempt starts", "Retained attempt records started in period; pre-instrumentation attempts are not inferred."),
    ("attempt_ends", "observed attempt ends", "Retained attempt records with valid finish timestamps in period."),
    ("attempt_succeeded", "successful attempts", "Observed ended attempts whose recorded outcome is succeeded; database effects only."),
    ("attempt_failed", "failed attempts", "Observed ended attempts whose recorded outcome is failed; not distinct jobs."),
    ("attempt_retry", "retry attempts", "Observed ended attempts whose recorded outcome is retry."),
    ("attempt_interrupted", "interrupted attempts", "Observed ended attempts whose recorded outcome is interrupted."),
)

EMAIL_STOCK = (
    ("queued", "Pending email records", "Current pending outbox records."),
    ("sending", "Sending email records", "Current claimed outbox records, not submission proof."),
    ("retrying", "Email retries", "Current outbox records scheduled for retry."),
    ("blocked", "Blocked email records", "Current retry records with known configuration, decryption or development policy blockers."),
    ("missing_intents", "Missing required email records", "Overdue uncancelled email intents without an outbox record."),
    ("active_suppressions", "Active recipient suppressions", "Active hashed recipient suppression decisions; not delivery records."),
)

EMAIL_FLOW = (
    ("created", "Email records created", "Retained outbox records created in period."),
    ("partial_delivery", "Partial delivery evidence", "Creation cohort with some but not all recipients evidenced delivered on current attempt."),
    ("provider_failure", "Provider failure evidence", "Creation cohort with current-attempt provider failure evidence; may overlap delivery evidence."),
    ("complaint", "Provider complaint evidence", "Creation cohort with current-attempt spam evidence; not distinct recipients."),
    ("attempt_starts", "Email attempt starts", "Retained attempts started in period, including retries."),
    ("attempt_ends", "Email attempt ends", "Retained attempts with valid finish timestamps in period."),
    ("attempt_sent", "Email attempts recorded accepted", "Ended attempts with current recorded sent outcome; not inbox delivery."),
    ("attempt_uncertain", "Uncertain email attempts", "Ended attempts with current recorded uncertain outcome."),
    ("attempt_dead", "Dead email attempts", "Ended attempts with recorded dead outcome."),
    ("attempt_retry", "Email attempts scheduled for retry", "Ended attempts with recorded retry outcome."),
    ("events_received", "Stored provider events received", "Unique retained provider evidence by received_at in period; not webhook request volume."),
    ("events_unmatched", "Unmatched provider events received", "Received cohort still unlinked at observation time."),
)

def automation_rows():
    rows = [(key, label, "count", "stock", detail) for key, label, detail in AUTOMATION_STOCK]
    rows += [(key, label, "count", "flow", detail) for key, label, detail in AUTOMATION_FLOW]
    for prefix, label in (("platform", "Platform"), ("workflow", "Workflow")):
        rows += [(prefix + "_" + key, label + " " + name, "count", "flow", detail)
                 for key, name, detail in EXECUTION_ATTEMPT_FLOW]
        rows.append((prefix + "_attempt_success_rate", label + " attempt success rate", "percent", "flow",
                     "Successful observed ended attempts divided by all observed ended attempts, including skipped and interrupted; not job success rate."))
        rows.append((prefix + "_attempt_total_seconds", label + " total attempt duration", "seconds", "flow",
                     "Sum of valid ended attempt wall-clock durations, not CPU time or queue latency."))
        rows.append((prefix + "_attempt_seconds", label + " mean attempt duration", "seconds", "flow",
                     "Wall-clock duration per observed ended attempt; zero denominator is unavailable."))
    return rows

def email_rows():
    return ([(key, label, "count", "stock", detail) for key, label, detail in EMAIL_STOCK] +
            [(key, label, "count", "flow", detail) for key, label, detail in EMAIL_FLOW] +
            [("attempt_total_seconds", "Total email attempt duration", "seconds", "flow",
              "Sum of valid ended attempt wall-clock durations; not provider delivery latency."),
             ("attempt_seconds", "Mean email attempt duration", "seconds", "flow",
              "Wall-clock duration per observed ended email attempt; not queue or recipient delivery latency.")])
