# Transactional email branding

The shared email shell is `templates/email/client_base.html`. Use it for account, studio, client and support notifications. The reusable action and fallback-link templates preserve secure destinations. Newly queued plain text and trusted rendered HTML fragments receive a branded HTML alternative via `apps/notifications/email_formatting.py`; existing complete documents are passed through unchanged. No existing queue records are rewritten.

Reviewed producers on the premium homepage branch: account verification and password recovery; gallery invitations and expiration reminders; marketplace booking acknowledgment and updates; contract review and signed copy; invoices (issue/reminder); payment receipts and booking balance reminders; team and employee invitations; support ticket notifications. Existing domain content, recipients, token guards, encryption, expiry, transport and retry policies remain unchanged.

Validation pending: run the formatting tests, existing email lifecycle and domain suites, inspect rendered messages in Gmail/Outlook/mobile, and confirm all producers using a local repository-wide inventory. Never send real customer email during preview validation. Existing placeholder or externally managed templates, historical queued payloads, and any unindexed full HTML documents are outside the verified source inventory.

## MP7.13 email acceptance

- Gallery expiry has its own HTML and text templates; it deliberately uses existing invitations rather than issuing new access credentials.
- Invoice issue, resend and reminder share a purpose-aware design; both MIME parts distinguish total, payments received and the model's outstanding balance.
- Run `python scripts/audit_email_branding.py` in a complete checkout. This read-only AST/template inventory reports direct queue call sites and standalone full documents requiring migration; inspect dynamic calls and partials manually.
- Run `python manage.py test apps.notifications.test_email_formatting` with the existing local test configuration, then all domain and delivery/security regression suites.
- Render synthetic examples in Gmail, Outlook and Apple Mail on desktop and mobile. Confirm both MIME parts, accessible buttons, secure fallback links, receipt amounts, invitation expiry and accurate booking status.
- Verify provider and retry evidence only with approved synthetic recipients and an explicitly configured development transport. No live email or deployment is authorized by this change.
- Do not mark MP7.13 accepted until full-checkout inventory and email-client previews are reviewed.
