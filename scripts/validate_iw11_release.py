#!/usr/bin/env python3
"""Fail closed on missing/invalid benchmark records; write sanitized evidence only."""
import argparse
import json
import math
from pathlib import Path

TARGETS={"overview":(300,12),"infrastructure":(400,20),"workers":(400,20),
    "incidents":(500,20),"detail":(300,20),"history":(750,20),"evidence":(400,20)}


def records(path, marker):
    # Django verbosity output can prefix the first measurement with a test name.
    return [json.loads(line.split(marker,1)[1]) for line in Path(path).read_text(encoding="utf-8").splitlines()
        if marker in line]


def numeric(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0


def require(condition,message):
    if not condition:
        raise SystemExit(message)


def baseline(path):
    rows=records(path,"IW11_BASELINE ")
    require(len(rows)==2 and {r["alerts"] for r in rows}=={0,1000},"Incomplete System GET evidence")
    for r in rows:
        require(r["database"]=="postgresql" and r["samples"]>=20 and
            all(numeric(r[k]) for k in ("p50_ms","p95_ms","min_queries","max_queries")) and
            r["p50_ms"]<=r["p95_ms"] and r["min_queries"]<=r["max_queries"],"Invalid System GET evidence")
    return rows


def validate(base,candidate,scale):
    old,new=baseline(base),baseline(candidate)
    rows=records(scale,"IW11_SCALE ")
    captures=[r for r in rows if "capture_seconds" in r]
    pages=[r for r in rows if "page" in r]
    require(len(captures)==1 and len(pages)==len(TARGETS) and {r["page"] for r in pages}==set(TARGETS),
        "Incomplete enterprise scale evidence")
    c=captures[0]
    require(numeric(c["capture_seconds"]) and c["capture_seconds"]<15 and c["observations"]>=1000000
        and c["incidents"]>=10000 and c["alerts"]>=10000 and c["hourly_changed"]>0,"Scale aggregation gate failed")
    for r in pages:
        target,queries=TARGETS[r["page"]]
        require(r["samples"]>=10 and all(numeric(r[k]) for k in ("p50_ms","p95_ms","max_queries")) and
            r["p50_ms"]<=r["p95_ms"]<=target and r["max_queries"]<=queries and r["target_ms"]==target,
            "Scale page gate failed: "+r["page"])
    return {"status":"passed","baseline":old,"candidate":new,"scale":c,"pages":pages}


def main():
    parser=argparse.ArgumentParser()
    for name in ("baseline","candidate","scale","output"):
        parser.add_argument("--"+name,required=True)
    args=parser.parse_args()
    report=validate(args.baseline,args.candidate,args.scale)
    Path(args.output).write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("IW11 benchmark evidence validated")


if __name__=="__main__":
    main()
