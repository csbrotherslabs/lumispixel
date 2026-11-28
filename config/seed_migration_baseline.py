"""Synthetic baseline-only migration fixtures. Run from the detached baseline."""
import hashlib
import json
from datetime import timedelta
from pathlib import Path
from decimal import Decimal
from config.validate_migration_target import main as validate

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def run():
    validate()
    from django.apps import apps
    from django.db import transaction, connection
    from django.utils import timezone
    from django.conf import settings
    from django.core.serializers.json import DjangoJSONEncoder
    from django.db.migrations.recorder import MigrationRecorder
    from django.db.migrations.executor import MigrationExecutor
    def model(app, name):
        return apps.get_model(app, name)
    U = model("accounts", "User")
    P = model("accounts", "PhotographerProfile")
    C = model("clients", "Client")
    B = model("clients", "ClientSession")
    K = model("clients", "Contract")
    T = model("clients", "ContractTemplate")
    S = model("clients", "ContractSignature")
    PS = model("clients", "ContractPhotographerSignature")
    I = model("clients", "ClientInvoice")
    Pay = model("clients", "InvoicePayment")
    R = model("clients", "PaymentRefund")
    Cr = model("clients", "InvoiceCredit")
    M = model("dashboard", "StudioMembership")
    G = model("galleries", "Gallery")
    GI = model("galleries", "GalleryInvitation")
    E = model("notifications", "EmailDelivery")
    W = model("accounts", "PhotographerWebsiteProfile")
    models = [U,P,C,B,K,T,S,PS,I,Pay,R,Cr,M,G,GI,E,W]
    now = timezone.now()
    expected_confirm = []
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(821175)")
        executor = MigrationExecutor(connection)
        if MigrationRecorder(connection).migration_qs.count() != 122 or executor.migration_plan(executor.loader.graph.leaf_nodes()):
            raise RuntimeError("Expected fully migrated 122-migration baseline.")
        if any(m._base_manager.exists() for m in models):
            raise RuntimeError("Fixture tables must be empty; refusing duplicate or non-synthetic data.")
        for a in range(5):
            owner = U.objects.create(email=f"owner{a}@migration.invalid", password="!", primary_role="photographer", account_status="active", email_verified=True, email_verified_at=now)
            p, _ = P.objects.get_or_create(user=owner, defaults={"slug":f"migration-{a}", "business_name":f"Synthetic studio {a}"})
            W.objects.get_or_create(photographer_profile=p, defaults={"theme_content":{"headline":f"Synthetic studio {a}"}})
            t = T.objects.create(photographer=p, name="Synthetic agreement", title="Synthetic agreement", content="Synthetic terms only.", created_by=owner)
            clients = [C.objects.create(photographer=p, first_name=f"Client {j}", email=f"client{a}-{j}@migration.invalid") for j in range(10)]
            for j in range(20):
                c = clients[j % 10]
                case = j % 10
                status = {4:"cancelled",5:"confirmed",6:"completed"}.get(case,"tentative")
                b = B.objects.create(photographer=p, client=c, session_type="Synthetic session", starts_at=now+timedelta(days=j-10), status=status, booking_value=500+j*10, cancelled_at=now if status=="cancelled" else None, event_kind="consultation" if case==9 else "booking")
                signed = case in (0,1,2,4,5,6,9)
                photographer_signed = case in (0,1,3,4,5,6,9)
                body = f"Synthetic agreement {a}-{j}; no legal effect."
                k = K.objects.create(photographer=p, client=c, booking=b, template=t, title=f"Synthetic {a}-{j}", content=body, rendered_content=body if signed or photographer_signed else "", status="signed" if signed else "ready" if photographer_signed else "draft", signed_at=now if signed else None, locked_at=now if signed or photographer_signed else None, created_by=owner)
                common = dict(contract=k, signer_name="Synthetic signer", signature_value="Synthetic signer", consent_accepted=True, consent_text="Test only", signed_at=now, content_hash=digest(body), contract_version=1, photographer=p)
                if photographer_signed:
                    PS.objects.create(**common, signed_by=owner)
                if signed:
                    S.objects.create(**{**common,"content_hash":digest("wrong") if case==1 else digest(body)}, client=c, signed_snapshot={"synthetic":True})
                if case==0:
                    expected_confirm.append(b.pk)
                total = Decimal(500+j*10)
                paid = Decimal(200 if j<10 else 100 if j<15 else 0)
                refund = Decimal(25 if j<4 else 0)
                inv = I.objects.create(photographer=p, client=c, booking=b, invoice_number=f"MIG-{a}-{j}", subtotal=total,total=total,amount_paid=paid-refund,status="partially_paid" if paid else "draft" if j%2 else "sent",due_date=(now+timedelta(days=j-10)).date(),sent_at=now if paid or j%2==0 else None)
                model("clients","InvoiceLineItem").objects.create(invoice=inv,description="Synthetic session",quantity=1,unit_price=total,subtotal=total,total=total)
                if j<15:
                    first = Pay.objects.create(photographer=p,invoice=inv,amount=100,submission_key=f"mig-{a}-{j}-1")
                    Pay.objects.create(photographer=p,invoice=inv,amount=100 if j<10 else 50,status="completed" if j<10 else "pending",submission_key=f"mig-{a}-{j}-2")
                    if refund:
                        R.objects.create(photographer=p,payment=first,amount=refund,reason="Synthetic refund")
                if j<4:
                    Cr.objects.create(photographer=p,invoice=inv,amount=50,original_amount=50,remaining_amount=0,reason="Synthetic credit")
                if j<10:
                    g=G.objects.create(photographer=p,client=c,booking=b,name=f"Synthetic gallery {j}",slug=f"migration-{j}",status="published" if j%2 else "draft")
                    for q in range(2):
                        GI.objects.create(gallery=g,client_name="Synthetic client",email=f"gallery{a}-{j}-{q}@migration.invalid",status=("pending","active","disabled")[(j+q)%3])
            for j in range(6):
                status=("invited","active","invitation_expired","inactive","invited","invited")[j]
                member=U.objects.create(email=f"member{a}-{j}@migration.invalid",password="!",account_status="active",email_verified=True) if status=="active" else None
                M.objects.create(studio=p,user=member,invitation_email=f"member{a}-{j}@migration.invalid",invited_by=owner,status=status,invitation_token_digest=digest(f"synthetic-{a}-{j}") if status in ("invited","invitation_expired") else "",invitation_sent_at=now-timedelta(days=8 if j==2 else 1),invitation_expires_at=now+timedelta(days=-1 if j==2 or j==4 else 6))
            for j in range(40):
                status=("pending","retry","sent","dead","failed")[j%5]
                kind=("account-verification","password-reset","contract-review","studio-invite","invoice")[j%5]
                # Deliberately fake legacy credentials; never usable tokens.
                E.objects.create(idempotency_key=digest(f"migration-{a}-{j}"),event_key=f"{kind}:migration-{a}-{j}",subject=f"Synthetic {kind}",plain_body=f"https://migration.invalid/{kind}/FAKE-TEST-TOKEN-{a}-{j}" if kind!="invoice" else "Synthetic invoice notice",recipients=[f"recipient{a}-{j}@migration.invalid"],status=status,attempt_count=0 if status=="pending" else 1,next_attempt_at=now if status=="retry" else None,sent_at=now if status=="sent" else None)
        counts={m._meta.label:m._base_manager.count() for m in models}
        expected={C:50,B:100,K:100,I:100,Pay:150,R:20,Cr:20,M:30,G:50,GI:100,E:200,P:5}
        for m,n in expected.items():
            if counts[m._meta.label]!=n:
                raise RuntimeError(f"Unexpected count {m._meta.label}: {counts[m._meta.label]} != {n}")
        snapshot={"counts":counts,"expected_confirm_booking_ids":expected_confirm,"rows":{m._meta.label:list(m._base_manager.order_by("pk").values()) for m in models}}
        root=Path(settings.MIGRATION_DATA_ROOT)
        root.mkdir(parents=True,exist_ok=True)
        path=root/"baseline_synthetic_snapshot.json"
        if path.exists():
            raise RuntimeError("Snapshot already exists; refusing overwrite.")
        # Write only after all database checks; a failed commit can leave a snapshot.
        path.write_text(json.dumps(snapshot,cls=DjangoJSONEncoder,indent=2),encoding="utf-8")
    print(json.dumps(counts,indent=2))
    print("Expected newly confirmed bookings:",len(expected_confirm))
    print("PASS: synthetic baseline fixtures committed; snapshot:",path)

if __name__=="__main__":
    run()
