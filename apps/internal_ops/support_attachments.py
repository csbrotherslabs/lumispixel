import os

from django.core.exceptions import ValidationError

from .models import SupportTicketAttachment

MAX_SUPPORT_ATTACHMENT_BYTES = 10 * 1024 * 1024
ALLOWED_SUPPORT_ATTACHMENT_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif",
    ".pdf", ".txt", ".log", ".csv", ".doc", ".docx",
}


def validate_support_attachment(upload):
    if not upload:
        return
    if upload.size <= 0:
        raise ValidationError("Choose a non-empty attachment.")
    if upload.size > MAX_SUPPORT_ATTACHMENT_BYTES:
        raise ValidationError("Attachments must be 10 MB or smaller.")
    extension = os.path.splitext(upload.name)[1].lower()
    if extension not in ALLOWED_SUPPORT_ATTACHMENT_EXTENSIONS:
        raise ValidationError("Unsupported attachment type. Use an image, PDF, text/log, CSV, Word document, or WebP file.")

    # Reject common extension spoofing without decoding images or extracting archives.
    # This is not a malware scanner; all downloads remain forced attachments.
    position = upload.tell()
    try:
        upload.seek(0)
        header = upload.read(1024)
    finally:
        upload.seek(position)
    signatures = {
        ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",),
        ".png": (b"\x89PNG\r\n\x1a\n",), ".gif": (b"GIF87a", b"GIF89a"),
        ".pdf": (b"%PDF-",), ".doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
        ".docx": (b"PK\x03\x04",),
    }
    if extension in signatures and not header.startswith(signatures[extension]):
        raise ValidationError("The attachment contents do not match its file type.")
    if extension == ".webp" and not (header.startswith(b"RIFF") and header[8:12] == b"WEBP"):
        raise ValidationError("The attachment contents do not match its file type.")


def create_support_attachment(*, ticket, upload, comment=None, user=None, employee=None, is_internal=False):
    validate_support_attachment(upload)
    if comment is not None and (comment.ticket_id != ticket.pk or comment.is_internal != is_internal):
        raise ValidationError("Attachment must match its ticket and conversation audience.")
    if comment is None and is_internal:
        raise ValidationError("Private attachments require an internal note.")
    if bool(user) == bool(employee):
        raise ValidationError("Exactly one attachment author is required.")
    if comment is not None and (comment.author_user_id != getattr(user,"pk",None) or comment.author_employee_id != getattr(employee,"pk",None)):
        raise ValidationError("Attachment author must match the comment author.")
    return SupportTicketAttachment.objects.create(
        ticket=ticket,
        comment=comment,
        file=upload,
        original_name="".join(ch for ch in os.path.basename(upload.name.replace("\\","/")) if ord(ch)>=32 and ord(ch)!=127)[:255] or "attachment",
        content_type=(getattr(upload, "content_type", "") or "")[:120],
        size_bytes=upload.size,
        uploaded_by_user=user,
        uploaded_by_employee=employee,
        is_internal=is_internal,
    )
