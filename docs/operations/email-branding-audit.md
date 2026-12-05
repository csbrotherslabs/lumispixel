# Transactional email branding

The shared email shell is `templates/email/client_base.html`. Use it for account, studio, client and support notifications. The reusable action and fallback-link templates preserve secure destinations. Newly queued plain text and trusted rendered HTML fragments receive a branded HTML alternative via `apps/notifications/email_formatting.py`; existing complete documents are passed through unchanged. No existing queue records are rewritten.

Reviewed producers on the premium homepage branch: account verification and password recovery; gallery invitations and expiration reminders; marketplace booking acknowledgment and updates; contract review and signed copy; invoices (issue/reminder); payment receipts and booking balance reminders; team and employee invitations; support ticket notifications. Existing domain content, recipients, token guards, encryption, expiry, transport and retry policies remain unchanged.

Validation pending: run the formatting tests, existing email lifecycle and domain suites, inspect rendered messages in Gmail/Outlook/mobile, and confirm all producers using a local repository-wide inventory. Never send real customer email during preview validation. Existing placeholder or externally managed templates, historical queued payloads, and any unindexed full HTML documents are outside the verified source inventory.
