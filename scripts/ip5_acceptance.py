"""Guided, low-volume browser acceptance for the existing IP1 diagnostics.

Run from the repository root. No credentials, URLs, screenshots, traces, raw
logs, storage state or browser exception strings are exported in the report.
"""
import argparse
import json
import math
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:8765"
WORKSPACE = "photographer_workspace:"
GALLERY = ("galleries:client_gallery_access", "galleries:stable_gallery_access")
# Fixed labels, not user-supplied report text.
CASES = (
    ("owner_dashboard", "owner", (WORKSPACE+"dashboard",), None, None),
    ("galleries_list", "owner", (WORKSPACE+"all_galleries", WORKSPACE+"galleries"), None, None),
    ("gallery_overview", "owner", (WORKSPACE+"gallery_workspace",), "overview", None),
    ("gallery_photos", "owner", (WORKSPACE+"gallery_workspace",), "photos", None),
    ("album_workspace", "owner", (WORKSPACE+"album_workspace",), None, None),
    ("clients_list", "owner", (WORKSPACE+"clients",), None, None),
    ("schedule", "owner", (WORKSPACE+"schedule", WORKSPACE+"calendar"), None, None),
    ("assigned_gallery", "member", (WORKSPACE+"gallery_workspace",), "photos", None),
    ("client_dashboard", "client", ("clients:dashboard",), None, None),
    ("delivered_standard", "client", GALLERY, None, "sf-client-gallery"),
    ("delivered_story", "client", GALLERY, None, "story-client"),
    ("delivered_masonry", "client", GALLERY, None, "ms-client"),
    ("delivered_cinematic", "client", GALLERY, None, "cp-client"),
    ("internal_dashboard", "employee", ("internal_ops:dashboard",), None, None),
)
TARGETS = {
    "owner_dashboard": 800, "galleries_list": 600, "gallery_overview": 1200,
    "gallery_photos": 1200, "clients_list": 600, "schedule": 800,
    "client_dashboard": 600, "delivered_standard": 1000, "delivered_story": 1000,
    "delivered_masonry": 1000, "delivered_cinematic": 1000, "internal_dashboard": 600,
}
# These are historical route-level medians; the baseline did not tag tabs,
# roles, designs or fixture counts. Comparison is explicitly descriptive.
HISTORICAL = {
    WORKSPACE+"dashboard": (3839,46), WORKSPACE+"all_galleries": (2815,23),
    WORKSPACE+"galleries": (2815,23), WORKSPACE+"gallery_workspace": (5176,48),
    WORKSPACE+"clients": (2312,21), WORKSPACE+"schedule": (3277,28),
    WORKSPACE+"calendar": (3277,28), "clients:dashboard": (2404,18),
    "internal_ops:dashboard": (2535,25),
    **{route:(4221,37) for route in GALLERY},
}
INIT = r"""
(() => {
  const m=window.__ip5={lcp:null,cls:0,longTaskMs:0,firstGrid:null,shiftRegions:{},errors:[]};
  const knownScripts=['theme.js','client_dashboard.js','workspace_switcher.js','notification_drawer.js','app_alerts.js','password_visibility.js','homepage_pricing.js','jquery-3.6.0.min.js','bootstrap.min.js','isotope-init.js','cursor-effect.js','swiper-bundle.min.js'];
  window.addEventListener('error',e=>{
    if(!(e instanceof ErrorEvent)||m.errors.length>=20)return;
    let source='other';
    try {const name=new URL(e.filename,location.href).pathname.split('/').pop();if(knownScripts.includes(name))source=name;}catch(_){}
    const name=e.error&&e.error.name;
    const kind=['TypeError','ReferenceError','SyntaxError','RangeError','Error'].includes(name)?name:'other';
    m.errors.push({source,kind,line:source==='other'?null:Number(e.lineno)||null});
  });
  window.addEventListener('unhandledrejection',e=>{
    if(m.errors.length>=20)return;
    const name=e.reason&&e.reason.name;
    m.errors.push({source:'promise',kind:['TypeError','ReferenceError','SyntaxError','RangeError','Error'].includes(name)?name:'other',line:null});
  });
  const region=node=>{
    const el=node&&node.nodeType===1?node:node&&node.parentElement;
    if(!el)return 'other';
    for(const [label,selector] of [['navigation','header.header'],['client_header','.client-hub__header'],['client_galleries','.client-hub__galleries'],['client_search','.client-hub__search'],['client_activity','.client-hub__activity'],['client_utility','.client-hub__utility'],['footer','footer'],['main','main']]){
      if(el.closest(selector))return label;
    }
    return 'other';
  };
  let sessionValue=0, sessionStart=0, last=0;
  const observe=(type,fn)=>{try{if(PerformanceObserver.supportedEntryTypes.includes(type))
    new PerformanceObserver(list=>list.getEntries().forEach(fn)).observe({type,buffered:true});}catch(_){}};
  observe('largest-contentful-paint',e=>{m.lcp=e.startTime;});
  observe('layout-shift',e=>{if(e.hadRecentInput)return;
    if(!sessionStart||e.startTime-last>1000||e.startTime-sessionStart>5000){sessionStart=e.startTime;sessionValue=0;}
    sessionValue+=e.value;last=e.startTime;m.cls=Math.max(m.cls,sessionValue);
    for(const key of new Set((e.sources||[]).map(s=>region(s.node))))m.shiftRegions[key]=(m.shiftRegions[key]||0)+e.value;});
  observe('longtask',e=>{m.longTaskMs+=Math.max(0,e.duration-50);});
  const check=()=>{
    if(m.firstGrid!==null)return;
    for(const img of document.querySelectorAll('[data-gallery-thumbnail], .lp-album-photo-grid img')){
      const r=img.getBoundingClientRect();
      if(img.complete&&img.naturalWidth&&r.width&&r.height&&r.bottom>0&&r.top<innerHeight&&getComputedStyle(img).visibility!=='hidden'){
        m.firstGrid=performance.now();return;
      }
    }
    if(performance.now()<60000)setTimeout(check,100);
  };
  document.addEventListener('DOMContentLoaded',()=>{
    if(document.querySelector('[data-gallery-thumbnail], .lp-album-photo-grid img'))check();
  },{once:true});
})();
"""
MEASURE = r"""
() => {
  const n=performance.getEntriesByType('navigation')[0], r=performance.getEntriesByType('resource');
  const m=window.__ip5||{};
  const imgs=[...document.querySelectorAll('[data-gallery-thumbnail], .lp-album-photo-grid img')];
  return {
    foreground:document.visibilityState==='visible',
    error_categories:m.errors||[],
    shift_regions:Object.fromEntries(Object.entries(m.shiftRegions||{}).map(([key,value])=>[key,Math.round(value*10000)/10000])),
    ttfb_ms:n?Math.round(n.responseStart):null,
    dom_content_loaded_ms:n?Math.round(n.domContentLoadedEventEnd):null,
    load_ms:n?Math.round(n.loadEventEnd):null,
    lcp_ms:m.lcp==null?null:Math.round(m.lcp),
    cls:typeof m.cls==='number'?Math.round(m.cls*10000)/10000:null,
    long_task_blocking_ms:Math.round(m.longTaskMs||0),
    first_visible_grid_ms:m.firstGrid==null?null:Math.round(m.firstGrid),
    dom_nodes:document.querySelectorAll('*').length,
    photo_cards:document.querySelectorAll('[data-photo-check], [data-client-photo], [data-album-photo-check]').length,
    thumbnails:imgs.length, loaded_thumbnails:imgs.filter(i=>i.complete&&i.naturalWidth).length,
    failed_thumbnails:imgs.filter(i=>i.complete&&!i.naturalWidth&&i.getAttribute('src')).length,
    document_transfer_bytes:n?n.transferSize:null,
    observable_resource_bytes:r.reduce((a,e)=>a+e.transferSize,0),
    resources:r.length, zero_transfer_entries:r.filter(e=>e.transferSize===0).length
  };
}
"""

def allowed_url(url):
    try:
        p=urlsplit(url)
        return p.scheme=="http" and p.hostname=="127.0.0.1" and p.port==8765 and not p.username and not p.password
    except ValueError:
        return False

def events_since(path, offset):
    with path.open("rb") as f:
        f.seek(offset)
        for raw in f:
            if not raw.startswith(b'{"event":"internal_request_timing"'):
                continue
            try:
                event=json.loads(raw)
            except (ValueError, UnicodeError):
                continue
            if event.get("event")=="internal_request_timing":
                yield event

def backend_match(events, routes, tab):
    matches=[e for e in events if e.get("route") in routes
             and e.get("status")==200 and e.get("html_bytes") is not None
             and (tab is None or e.get("tab")==tab)]
    if len(matches)!=1:
        return None
    e=matches[0]
    # Explicit projection; never forward a raw server event.
    return {
        "route":e["route"], "variant":e["variant"], "tab":e.get("tab"),
        "app_ms":e["app_ms"], "db_queries":e["db_queries"], "db_ms":e["db_ms"],
        "html_bytes":e["html_bytes"], "connect_count":e["database"]["connect_count"],
        "connect_ms":e["database"]["connect_ms"], "health_ms":e["database"]["health_ms"],
        "max_age":e["connection_policy"]["max_age"],
        "transaction_pooling":e["connection_policy"]["transaction_pooling"],
        "target_mode":e["target_mode"], "gallery_storage":e["gallery_storage"],
        "phases":{name:{key:values[key] for key in ("ms","db_queries","db_ms")}
                  for name,values in e.get("phases",{}).items()
                  if name in {"authentication","pricing","workspace_navigation","internal_navigation",
                              "notifications","page_render","dashboard_subscription","dashboard_data",
                              "dashboard_onboarding","dashboard_storage","gallery_access_policy",
                              "gallery_access_tracking","gallery_page_data","gallery_interactions","gallery_store"}},
    }

def median(rows, key):
    values=[r[key] for r in rows if isinstance(r.get(key),(int,float)) and not isinstance(r[key],bool)]
    return round(statistics.median(values),2) if values else None

def summarize(case, samples):
    valid=[s for s in samples if s.get("ok")]
    # First measured visit is after manual route capture: not cold.
    warm=[s for s in valid if s["sample"]>1]
    result={"valid":len(valid),"attempted":len(samples),"warm_samples":len(warm)}
    rows=[s["backend"] for s in warm]
    for key in ("app_ms","db_queries","db_ms","html_bytes","connect_ms","health_ms"):
        result["median_"+key]=median(rows,key)
    for key in ("ttfb_ms","lcp_ms","cls","long_task_blocking_ms","first_visible_grid_ms","dom_nodes","photo_cards"):
        result["median_"+key]=median([s["browser"] for s in warm if s["browser"].get("foreground") or key not in {"lcp_ms","cls","first_visible_grid_ms"}],key)
    result["new_connections"]=sum(r["connect_count"] for r in rows)
    result["p95_app_ms"]=None
    if len(rows)>=50:
        vals=sorted(r["app_ms"] for r in rows)
        result["p95_app_ms"]=vals[math.ceil(.95*len(vals))-1]
    target=TARGETS.get(case)
    actual=result["median_app_ms"]
    result["median_target_ms"]=target
    result["median_target_met"]=actual<=target if actual is not None and target is not None else None
    if rows and rows[0]["route"] in HISTORICAL:
        old, queries=HISTORICAL[rows[0]["route"]]
        result["historical_route_median_ms"]=old
        result["historical_route_median_queries"]=queries
        result["historical_descriptive_reduction_pct"]=round(100*(1-actual/old),1)
    return result

def capture(context, page, case):
    """Capture a settled loopback document without evaluating a navigating page.

    Sync Playwright does not dispatch all pending browser events while CMD
    input blocks. Pump events before reading the URL and recover from a
    closed/replaced tab or a transient navigation rather than aborting the run.
    """
    print("\n"+case+": navigate in the automation browser to the requested synthetic page.",flush=True)
    print("Wait for it to finish loading. Enter = capture; s = skip.",flush=True)
    while True:
        answer=input("> ").strip().lower()
        if answer=="s":
            return page, None
        try:
            # Dispatch queued page creation, closure and navigation events.
            # BrowserContext cookies() works independently of a document's JS
            # execution context. Values are discarded, never logged or stored.
            context.cookies([ORIGIN])
            candidates=[p for p in context.pages if not p.is_closed()]
            if not candidates:
                page=context.new_page()
                page.goto(ORIGIN,wait_until="domcontentloaded",timeout=90000)
                print("The previous tab was closed. Navigate in the new tab and press Enter.",flush=True)
                continue
            if len(candidates)>1:
                # Explicitly choose, rather than silently benchmarking a stale
                # tab. No tab URLs, titles or credentials are printed.
                print("Multiple tabs are open. Close extra tabs (keep the desired page) and press Enter again.",flush=True)
                continue
            page=candidates[0]
            page.wait_for_load_state("domcontentloaded",timeout=30000)
            page.wait_for_timeout(500)
            url=page.url
            if allowed_url(url):
                return page, url
            print("Only the loopback diagnostic server is permitted. Navigate there or skip.",flush=True)
        except Exception:
            print("The browser tab was unavailable or still navigating. Keep one tab open, wait for the page, and press Enter again (or s to skip).",flush=True)


def sample(page, url, routes, tab, design, log, index, settle_ms):
    offset=log.stat().st_size
    errors=[]
    def error(_): errors.append(1)
    page.on("pageerror",error)
    try:
        response=page.goto(url,wait_until="load",timeout=90000)
        if not response or response.status!=200 or not allowed_url(page.url):
            return {"sample":index,"ok":False,"reason":"navigation_status_or_origin"}
        # Redirects are not comparable to direct document visits.
        if response.request.redirected_from:
            return {"sample":index,"ok":False,"reason":"redirect_capture_final_page"}
        if design and not page.locator("body").evaluate("(el,c)=>el.classList.contains(c)",design):
            detected=page.locator("body").evaluate("(el)=>['sf-client-gallery','story-client','ms-client','cp-client'].find(c=>el.classList.contains(c))||'unknown'")
            return {"sample":index,"ok":False,"reason":"wrong_design","detected_design":detected}
        page.wait_for_timeout(settle_ms)
        metrics=page.evaluate(MEASURE)
        back=backend_match(events_since(log,offset),routes,tab)
        if back is None:
            return {"sample":index,"ok":False,"reason":"missing_or_ambiguous_diagnostic"}
        return {"sample":index,"ok":True,"backend":back,"browser":metrics,"page_errors":len(errors)}
    except Exception:
        return {"sample":index,"ok":False,"reason":"navigation_or_browser_error"}
    finally:
        page.remove_listener("pageerror",error)

def gallery_smoke(page, case):
    """Non-destructive interactions; normal gallery analytics may be recorded."""
    checks={}
    try:
        if case=="gallery_photos":
            if page.locator("[data-photo-check]").count()==0:
                return {"selection":"not_exercised_empty"}
            page.locator("[data-bulk-clear]").click() if page.locator("[data-bulk-clear]").is_visible() else None
            first=page.locator("[data-photo-check]").first
            first.scroll_into_view_if_needed()
            first.check()
            checks["selection_count"]=page.locator("[data-photo-count]").inner_text().strip()=="1"
            next_page=page.locator(".lp-photo-pagination a").filter(has_text="Next")
            if next_page.count():
                next_page.click()
                page.wait_for_load_state("load")
                checks["cross_page_selection"]=page.locator("[data-photo-count]").inner_text().strip()=="1"
                checks["page_bound"]=0<page.locator("[data-photo-check]").count()<=60
            else:
                checks["cross_page_selection"]="not_exercised_single_page"
            page.locator("[data-bulk-clear]").click()
            checks["clear_selection"]=not page.locator("[data-photo-bulk]").is_visible()
            # The displayed matching total is numeric and contains no identifiers.
            total_text=page.locator("[data-photo-bulk]").get_attribute("data-photo-total") or ""
            digits="".join(ch for ch in total_text if ch.isascii() and ch.isdigit())
            total=int(digits) if digits else 0
            if 0<total<=10000:
                matching=page.locator("[data-select-matching]")
                if matching.count():
                    matching.click()
                else:
                    page.locator("[data-photo-select-all]").check()
                try:
                    page.wait_for_function("(n)=>Number(document.querySelector('[data-photo-count]').textContent)===n",arg=total,timeout=15000)
                    checks["all_matching_selection"]=True
                except Exception: checks["all_matching_selection"]=False
                if page.locator("[data-bulk-clear]").is_visible(): page.locator("[data-bulk-clear]").click()
            else: checks["all_matching_selection"]="not_exercised_outside_limit"
            preview=page.locator("[data-photo-preview]").first
            if preview.count():
                preview.locator("xpath=ancestor::article").hover()
                preview.click()
                checks["preview_opens"]=page.locator("[data-photo-preview-dialog]").is_visible()
                try:
                    page.wait_for_function("()=>{const i=document.querySelector('[data-photo-preview-image]');return i&&i.complete&&i.naturalWidth>0;}",timeout=15000)
                    checks["preview_image_loaded"]=True
                except Exception: checks["preview_image_loaded"]=False
                page.locator("[data-preview-close]").click()
        elif case=="album_workspace":
            first=page.locator("[data-album-photo-check]").first
            if first.count():
                first.check()
                next_page=page.locator(".lp-photo-pagination a").filter(has_text="Next")
                if next_page.count():
                    next_page.click()
                    page.wait_for_load_state("load")
                    checks["cross_page_selection"]=page.locator("[data-album-bulk] strong span").inner_text().strip()=="1"
                    checks["page_bound"]=0<page.locator("[data-album-photo-check]").count()<=60
                else: checks["cross_page_selection"]="not_exercised_single_page"
                page.locator("[data-album-clear]").click()
                checks["clear_selection"]=not page.locator("[data-album-bulk]").is_visible()
            else: checks["selection"]="not_exercised_empty"
        elif case.startswith("delivered_"):
            if case=="delivered_cinematic":
                button=page.locator('[data-open-gallery][data-filter="all"]').first
                if button.count():
                    button.click()
                    checks["browser_opens"]=page.locator("[data-browser]").is_visible()
            checks["page_bound"]=0<page.locator("[data-client-photo]").count()<=60
            next_page=page.locator(".lp-photo-pagination a").filter(has_text="Next")
            if next_page.count() and next_page.is_visible():
                next_page.click()
                page.wait_for_load_state("load")
                checks["next_page_bound"]=0<page.locator("[data-client-photo]").count()<=60
            else: checks["next_page_bound"]="not_exercised_single_page"
            button=page.locator("[data-client-photo]:visible [data-full-view]").first
            if button.count():
                button.locator("xpath=ancestor::article[1]").hover()
                button.click()
                checks["preview_opens"]=page.locator(".lp-viewer").is_visible()
                try:
                    page.wait_for_function("()=>{const i=document.querySelector('[data-photo-lightbox-image]');return i&&i.complete&&i.naturalWidth>0;}",timeout=15000)
                    checks["preview_image_loaded"]=True
                except Exception: checks["preview_image_loaded"]=False
                page.locator("[data-photo-lightbox-close]").click()
            else: checks["preview_opens"]="not_exercised"
            if case=="delivered_cinematic" and page.locator("[data-close-gallery]").is_visible():
                page.locator("[data-close-gallery]").click()
            album=page.locator('[data-filter^="album-"]:visible').first
            if album.count():
                album.click()
                page.wait_for_load_state("load")
                checks["server_album_filter"]="album=" in urlsplit(page.url).query and page.locator("[data-client-photo]").count()<=60
            else: checks["server_album_filter"]="not_exercised_no_album"
            favorite=page.locator("[data-show-favorites]:visible, [data-browser-favorites]:visible").first
            if favorite.count():
                favorite.click()
                page.wait_for_load_state("load")
                checks["server_favorite_filter"]="favorites=1" in urlsplit(page.url).query and page.locator("[data-client-photo]").count()<=60
            else: checks["server_favorite_filter"]="not_exercised_unavailable"
    except Exception:
        checks["interaction_error"]=True
    return checks

def wait_server(process):
    for _ in range(80):
        if process.poll() is not None:
            raise RuntimeError("Diagnostic server exited. Inspect local log privately.")
        try:
            with socket.create_connection(("127.0.0.1",8765),timeout=.25):
                return
        except OSError:
            time.sleep(.25)
    raise RuntimeError("Diagnostic server did not start.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples",type=int,default=6,choices=range(3,52),metavar="3..51")
    parser.add_argument("--settle-ms",type=int,default=2000,choices=range(1000,5001),metavar="1000..5000")
    parser.add_argument("--cases",nargs="+",choices=[c[0] for c in CASES])
    args=parser.parse_args()
    if os.environ.get("LUMISPIXEL_IP1_SYNTHETIC")!="1":
        sys.exit("Restore the approved IP1 synthetic environment and target pin first.")
    if input("Confirm isolated synthetic database/media and stopped workers (type YES): ").strip()!="YES":
        sys.exit("Not confirmed; no server started.")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Playwright is not installed in the active Python environment.")
    with socket.socket() as test:
        if test.connect_ex(("127.0.0.1",8765))==0:
            sys.exit("Stop the existing diagnostic server on port 8765 first.")
    folder=ROOT/"tmp"/"ip5"
    folder.mkdir(parents=True,exist_ok=True)
    stamp=time.strftime("%Y%m%d-%H%M%S")
    log=folder/("server-"+stamp+".log")
    output=folder/("ip5-report-"+stamp+".json")
    report={"schema":1,"method":"guided_local_chromium_warm_navigation",
            "viewport":{"width":1440,"height":900},"settle_ms":args.settle_ms,
            "throttling":"none","lighthouse_tbt":"not_measured",
            "historical_comparison":"descriptive_unmatched_route_medians",
            "cases":{},"run_status":"running"}
    def save():
        output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    save()
    with log.open("wb") as stream:
        process=subprocess.Popen([sys.executable,"-u","manage.py","runserver","127.0.0.1:8765",
            "--settings=config.settings_internal_performance","--noreload","--nothreading"],
            cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT)
        stage="server_startup"
        exit_code=0
        try:
            print("Starting diagnostic server...",flush=True)
            wait_server(process)
            stage="playwright_initialization"
            print("Initializing Playwright...",flush=True)
            with sync_playwright() as pw:
                stage="chromium_executable"
                if not Path(pw.chromium.executable_path).is_file():
                    print("Chromium is missing. Run: python -m playwright install chromium",flush=True)
                    raise RuntimeError("Chromium is missing")
                stage="chromium_launch"
                print("Launching Chromium...",flush=True)
                browser=pw.chromium.launch(headless=False)
                print("Chromium launched.",flush=True)
                context=None
                last_role=None
                for case,role,routes,tab,design in CASES:
                    if args.cases and case not in args.cases: continue
                    if role!=last_role:
                        stage="browser_context"
                        if context: context.close()
                        context=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
                        context.add_init_script(INIT)
                        page=context.new_page()
                        stage="initial_navigation"
                        print("\nRole:",role,"— opening the diagnostic homepage. Sign in using synthetic credentials only.",flush=True)
                        page.goto(ORIGIN,wait_until="domcontentloaded",timeout=90000)
                        last_role=role
                    stage="case_capture"
                    page,url=capture(context,page,case)
                    if url is None:
                        report["cases"][case]={"skipped":True};save();continue
                    stage="case_measurement"
                    samples=[]
                    report["cases"][case]={"samples":samples,"summary":summarize(case,samples),"status":"measuring"}
                    save()
                    for i in range(1,args.samples+1):
                        item=sample(page,url,routes,tab,design,log,i,args.settle_ms)
                        samples.append(item)
                        report["cases"][case]["summary"]=summarize(case,samples)
                        save()
                        print(f"  {case} sample {i}: "+("OK" if item["ok"] else item["reason"]))
                        if not item["ok"] and i==1: break
                    entry=report["cases"][case]
                    entry["status"]="measured"
                    save()
                    if any(s.get("ok") for s in samples):
                        stage="case_smoke"
                        entry["smoke"]=gallery_smoke(page,case)
                    entry["status"]="finished"
                    save()
                stage="browser_cleanup"
                if context: context.close()
                browser.close()
            report["run_status"]="finished"
        except KeyboardInterrupt:
            report["run_status"]="interrupted"
            report["failure_stage"]=stage
            exit_code=130
            print("Interrupted at",stage,"; completed cases are saved.",flush=True)
        except Exception as exc:
            report["run_status"]="failed"
            report["failure_stage"]=stage
            # Never expose exception messages, stack traces, URLs or credentials.
            kind=type(exc).__name__
            report["failure_kind"]=kind if kind in {"Error","TimeoutError","RuntimeError","OSError","FileNotFoundError","PermissionError","EOFError","TargetClosedError","ValueError","KeyError","NotImplementedError"} else "OtherError"
            exit_code=1
            print("Runner failed at",stage,"("+report["failure_kind"]+"). Completed cases are saved.",flush=True)
            if stage=="chromium_launch":
                print("Check Chromium installation in the active environment: python -m playwright install chromium",flush=True)
        finally:
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill();process.wait()
            save()
    print("Share only",output.name,"from tmp/ip5. Do not share server logs or browser data.")
    if exit_code:
        sys.exit(exit_code)

if __name__=="__main__":
    main()
