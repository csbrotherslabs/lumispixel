"""Bounded synthetic PostgreSQL connection reuse probe; not a load test."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import statistics
import sys
from threading import Barrier
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,choices=(2,4),default=2)
    args=parser.parse_args()
    if os.environ.get("LUMISPIXEL_IP1_SYNTHETIC")!="1":
        sys.exit("Restore verified IP1 synthetic settings first.")
    if input("Confirm isolated synthetic resources and no other test load (type YES): ").strip()!="YES":
        sys.exit("Not confirmed.")
    os.environ["DJANGO_SETTINGS_MODULE"]="config.settings_internal_performance"
    import django
    django.setup()
    from django.db import connections, close_old_connections
    db=connections["default"].settings_dict
    if db["ENGINE"]!="django.db.backends.postgresql" or db.get("CONN_MAX_AGE")!=60:
        sys.exit("Probe requires the approved 60-second PostgreSQL diagnostic experiment.")
    gate=Barrier(args.workers,timeout=30)
    def worker():
        rows=[]
        previous=None
        try:
            for _ in range(5):
                gate.wait()
                close_old_connections()
                conn=connections["default"]
                start=perf_counter()
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    valid=cursor.fetchone()==(1,)
                rows.append({"ok":valid,"reused":previous is not None and conn.connection is previous,
                             "elapsed_ms":round((perf_counter()-start)*1000,2)})
                previous=conn.connection
                close_old_connections()
            return rows
        except Exception:
            gate.abort()
            return rows+[{"ok":False,"reason":"probe_error"}]
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures=[executor.submit(worker) for _ in range(args.workers)]
        rows=[row for future in futures for row in future.result()]
    successes=[r for r in rows if r.get("ok")]
    result={"method":"bounded_thread_local_select_1","workers":args.workers,
            "expected":args.workers*5,"successful":len(successes),
            "reused":sum(r["reused"] for r in successes),
            "median_ms":statistics.median(r["elapsed_ms"] for r in successes) if successes else None,
            "samples":rows,"production_capacity_validated":False}
    folder=ROOT/"tmp"/"ip5"
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"ip5-pool.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print("Share only tmp/ip5/ip5-pool.json. No production settings changed.")
if __name__=="__main__":
    main()
