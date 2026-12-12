from datetime import date, timedelta
from urllib.parse import urlencode

from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_safe

from .access import Capability
from .customer_command import DAYS,FILTERS,STATUS_KEYS,command_snapshot,live_cohort
from .customer_identity import classify
from .decorators import internal_capability_required
from .pagination import window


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
    maximum=max((d["value"] for d in trend),default=0)
    for item in trend:
        start=date.fromisoformat(item["date"])
        item["height"]=round(item["value"]/maximum*100,2) if maximum else 0
        item["url"]=_drill_url("operational",start=start.isoformat(),end=(start+timedelta(days=1)).isoformat())
    # SVG coordinates are generated from validated integer counts only.
    points=" ".join(f"{i*600/max(1,len(trend)-1):.2f},{120-item['height']*1.1:.2f}"
                    for i,item in enumerate(trend))
    trend_url=""
    if report["period_end"]:
        end=date.fromisoformat(report["period_end"])
        trend_url=_drill_url("operational",start=(end-timedelta(days=report["days"])).isoformat(),end=end.isoformat())
    return render(request,"internal_ops/customers/command.html",{
        **report,"period_options":DAYS,"trend_points":points,"trend_url":trend_url,
        "headline":cards(("operational","photographer_profiles","login_eligible","attention")),
        "composition":cards(("client_only","photographer_only","dual_profile","membership_only")),
        "status_cards":cards(tuple("status_"+k for k in STATUS_KEYS)),
        "workspace_cards":cards(("studio","individual","business_unknown","member_accounts","owner_onboarding_incomplete")),
        "attention_cards":cards(("unverified","onboarding_incomplete","status_restricted","status_suspended","status_scheduled_for_deletion")),
        "legacy_cards":cards(("legacy","client_profiles")),
    })


@internal_capability_required(Capability.CUSTOMER_READ)
@require_safe
def customer_cohort(request):
    key=request.GET.get("metric","operational")
    if key not in FILTERS:
        return HttpResponseBadRequest("Unknown customer metric.")
    try:
        raw_start,raw_end=request.GET.get("start"),request.GET.get("end")
        start=date.fromisoformat(raw_start) if raw_start is not None else None
        end=date.fromisoformat(raw_end) if raw_end is not None else None
        qs=live_cohort(request.user,key,start=start,end=end)
    except (ValueError,OverflowError):
        return HttpResponseBadRequest("Invalid registration range.")
    rows,nav=window(request,qs.values("pk","email","first_name","last_name","date_joined",
        "account_status","client_profile__pk","photographer_profile__pk","has_member"),
        ("-date_joined","-pk"))
    for row in rows:
        c,p=row.pop("client_profile__pk"),row.pop("photographer_profile__pk")
        row["classification"]=classify(client=c is not None,owner=p is not None,
                                       member=row.pop("has_member")).value.replace("_"," ").title()
        row["legacy"]=c is not None or p is not None
        row["display_name"]=(row.pop("first_name")+" "+row.pop("last_name")).strip() or row["email"]
    label,_,definition,_=FILTERS[key]
    return render(request,"internal_ops/customers/cohort.html",{
        "rows":rows,"navigation":nav,"label":label,"definition":definition,"start":start,"end":end})
