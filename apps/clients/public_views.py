from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import render
from django.urls import reverse

from apps.core.views import add
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_http_methods

from apps.clients.contracts import (ContractSignatureForm, DEFAULT_SIGNATURE_CONSENT,
                                    open_contract_review, send_signed_contract_copy_link, sign_contract)
from apps.clients.models import SignedContractDocument

add(
    "for_clients",
    "For Clients",
    "Products",
    description="Help clients find, view, favorite, and purchase photography through simple LumisPixel experiences.",
)


def for_clients(request):
    return render(request, "for_clients.html")


@require_http_methods(["GET", "POST"])
def contract_review(request, token):
    contract = open_contract_review(token)
    if contract is None:
        raise Http404("This contract review link is invalid or has expired.")
    form = ContractSignatureForm(request.POST or None)
    if request.method == "POST" and contract.status != contract.Status.SIGNED and form.is_valid():
        ip_address = request.META.get("REMOTE_ADDR") or None
        try:
            sign_contract(raw_token=token, ip_address=ip_address,
                          user_agent=request.META.get("HTTP_USER_AGENT", ""), **form.cleaned_data)
        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                for field, errors in exc.message_dict.items():
                    for error in errors:
                        form.add_error(field if field in form.fields else None, error)
            else:
                form.add_error(None, exc.messages[0])
        else:
            contract.refresh_from_db()
            try:
                send_signed_contract_copy_link(
                    contract=contract,
                    signed_pdf_url=request.build_absolute_uri(
                        reverse("clients:signed-contract-pdf-download", args=[token])
                    ),
                )
            except Exception:
                # The signed record and PDF status remain authoritative; email can be retried separately.
                pass
    return render(request, "clients/contracts/review.html", {
        "contract": contract, "form": form, "token": token,
        "consent_text": getattr(settings, "CONTRACT_SIGNATURE_CONSENT_TEXT", DEFAULT_SIGNATURE_CONSENT),
    })


def signed_contract_pdf(request, token, disposition="inline"):
    contract = open_contract_review(token)
    if contract is None or contract.status != contract.Status.SIGNED:
        raise Http404("This signed contract link is invalid or has expired.")
    document = getattr(contract, "signed_document", None)
    if document is None or document.status != SignedContractDocument.Status.READY:
        raise Http404("The signed contract PDF is not available.")
    response = FileResponse(document.file.open("rb"), content_type=document.content_type)
    response["Content-Disposition"] = f'{disposition}; filename="signed-contract-{contract.pk}.pdf"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response
