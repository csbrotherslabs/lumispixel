from datetime import date, timedelta
from math import ceil
from urllib.parse import urlencode

from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_safe

from .access import Capability
from .customer_command import DAYS,STATUS_KEYS,command_snapshot
from .decorators import internal_capability_required
from .customer_directory import directory_context


# Presentation-only helpers. Inputs are validated aggregate counts, never source rows.
COLORS = {"client_only":"#34465e","photographer_only":"#8294ab",
          "dual_profile":"#b51d42","membership_only":"#8563a4"}
ICONS = {"operational":"bi-people","photographer_profiles":"bi-camera",
         "login_eligible":"bi-person-check","attention":"bi-shield-exclamation"}
STATUS_TONES = {"status_active":"positive","status_pending_email_verification":"warning",
                "status_restricted":"warning","status_suspended":"danger",
                "status_scheduled_for_deletion":"danger"}


def _distribution(cards, total):
    offset=0.0
    for card in cards:
        value=card["value"]
        percent=value*100/total if value is not None and total else 0
        card["percent"]=round(percent,1)
        card["dash"]=f"{percent:.8f} {100-percent:.8f}"
        card["offset"]=f"{-offset:.8f}"
        card["color"]=COLORS.get(card["key"],"#8294ab")
        card["tone"]=STATUS_TONES.get(card["key"],"neutral")
        offset+=percent
    return cards


def _chart(trend):
    if not trend:
        return [],[]
    maximum=max(item["value"] for item in trend)
    # Integer ticks, with a readable rounded scale for larger volumes.
    step=max(1,ceil(maximum/4))
    power=10**(len(str(step))-1)
    step=next(n*power for n in (1,2,5,10) if n*power>=step)
    top=max(step,ceil(maximum/step)*step)
    ticks=[{"value":n,"y":round(146-n/top*126,2)} for n in range(0,top+1,step)]
    width=574/len(trend)
    labels={0,len(trend)//3,2*len(trend)//3,len(trend)-1}
    for i,item in enumerate(trend):
        height=item["value"]/top*126
        item.update(x=round(52+i*width+width*.15,2), y=round(146-height,2),
                    bar_width=round(width*.7,2), bar_height=round(height,2),
                    label_x=round(52+(i+.5)*width,2), show_label=i in labels,
                    short_date=date.fromisoformat(item["date"]).strftime("%b %d"))
    return ticks,trend


def _drill_url(key, **extra):
    return reverse("internal_ops:customer_cohort")+"?"+urlencode({"metric":key,**extra})


@internal_capability_required(Capability.CUSTOMER_READ)
@require_safe
def customer_command_center(request):
    raw=request.GET.get("days","30")
    if raw not in tuple(str(d) for d in DAYS):
        return HttpResponseBadRequest("Unsupported reporting period.")
    report=command_snapshot(request.user,int(raw))
    metrics=report.pop("metrics")
    def cards(keys):
        return [{**metrics[k],"url":_drill_url(k)} for k in keys if k in metrics]
    trend=report["trend"]
    for item in trend:
        start=date.fromisoformat(item["date"])
        item["url"]=_drill_url("operational",start=start.isoformat(),end=(start+timedelta(days=1)).isoformat())
    ticks,trend=_chart(trend)
    total=metrics["operational"]["value"]
    headline=cards(("operational","photographer_profiles","login_eligible","attention"))
    for metric in headline:
        metric["icon"]=ICONS[metric["key"]]
    composition=_distribution(cards(("client_only","photographer_only","dual_profile","membership_only")),total)
    statuses=_distribution(cards(tuple("status_"+k for k in STATUS_KEYS)),total)
    attention=cards(("status_suspended","status_restricted","status_scheduled_for_deletion",
                     "status_pending_email_verification","unverified","onboarding_incomplete","owner_onboarding_incomplete"))
    # Positive counts first, then measured zero, then unavailable; preserve
    # explicit operational ordering within each group. Not a risk score.
    attention.sort(key=lambda m: 2 if m["value"] is None else 0 if m["value"]>0 else 1)
    definitions=cards(tuple(metrics))
    trend_url=""
    if report["period_end"]:
        end=date.fromisoformat(report["period_end"])
        trend_url=_drill_url("operational",start=(end-timedelta(days=report["days"])).isoformat(),end=end.isoformat())
    return render(request,"internal_ops/customers/command.html",{
        **report,"period_options":DAYS,"trend_ticks":ticks,"trend_url":trend_url,
        "headline":headline,"composition":composition,"status_cards":statuses,"total":total,
        "workspace_cards":cards(("individual","studio","member_accounts","owner_onboarding_incomplete","business_unknown")),
        "attention_cards":attention,"definitions":definitions,
        "legacy_cards":cards(("legacy","client_profiles")),
    })


@internal_capability_required(Capability.CUSTOMER_READ)
@require_safe
def customer_cohort(request):
    try:
        context=directory_context(request)
    except (ValueError, OverflowError):
        return HttpResponseBadRequest("Invalid customer directory filters or registration range.")
    return render(request,"internal_ops/customers/cohort.html",context)
