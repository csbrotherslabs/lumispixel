"""One bounded, minimized report projection for all three document formats."""
import csv
import hashlib
import io
import json
import re
from decimal import Decimal
from xml.sax.saxutils import escape

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 3500
SCHEMA = 1
HEADERS = ("Metric", "Label", "Observation", "Start UTC", "End UTC (exclusive)", "Value", "State",
           "Unit", "Currency", "Observed UTC", "Coverage", "Expected", "Capture IDs",
           "Source", "Source version", "Method", "Definition")
MIME = {"pdf": "application/pdf", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "csv": "text/csv; charset=utf-8"}


def plain(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Invalid numeric report evidence")
        return format(value, "f")
    if hasattr(value, "isoformat"):
        return value.isoformat()
    # Never include control characters in PDF/XML or spreadsheet cells.
    result="".join(ch if ch >= " " and ch != "\x7f" else " " for ch in str(value))
    if len(result)>4096:
        raise ValueError("Report cell budget exceeded")
    return result


def snapshot(report):
    """Only the approved projection leaves the adapter; no raw snapshot rows."""
    rows = []
    def add(key,label,kind,period,value,status,unit="",currency="",observed=None,coverage=None,expected=None,
            runs=(),source="",version=None,method="",definition=""):
        if status not in ("measured","stale","unavailable","suppressed"):
            raise ValueError("Invalid report evidence state")
        if status in ("unavailable","suppressed"):
            value, observed, runs = None,None,()
            if status == "suppressed":
                coverage, expected = None,None
        rows.append(tuple(plain(x) for x in (key,label,kind,period.start if period else None,
            period.end if period else None,value,status,unit,currency,observed,coverage,expected,
            ",".join(str(r) for r in runs),source,version,method,definition)))
        if len(rows) > MAX_ROWS:
            raise ValueError("Report row budget exceeded")
    from ..intelligence_contracts import Period
    for metric in report.metrics:
        def obs(kind,period,value):
            add(metric.key,metric.label,kind,period,value.value,value.status,metric.unit,metric.currency,
                value.observed_at,value.coverage,value.expected,value.run_ids,metric.source,metric.metric_version,
                value.method,metric.definition)
        obs("current",report.period,metric.current)
        if report.previous_period:
            obs("previous",report.previous_period,metric.previous)
        if metric.absolute_change is not None:
            add(metric.key,metric.label,"absolute change",report.period,metric.absolute_change,"measured",
                "percentage points" if metric.unit=="percent" else metric.unit,metric.currency,
                source=metric.source,version=metric.metric_version,method="current minus previous",definition=metric.definition)
        if metric.relative_change_percent is not None:
            add(metric.key,metric.label,"relative change",report.period,metric.relative_change_percent,"measured",
                "percent",source=metric.source,version=metric.metric_version,method="relative to previous",definition=metric.definition)
        for point in metric.trend:
            obs("daily",Period(point.start,point.end),point.observation)
    segment = report.segments
    if segment:
        for m in segment.metrics:
            add(m.key,m.label,"current observation",None,m.value,m.status,"count",observed=segment.observed_at,
                source=segment.source,version=segment.source_version,method=segment.basis,definition=m.definition)
    for kind, attr, period in (("current plan","plan_current",report.period),("previous plan","plan_previous",report.previous_period)):
        distribution=getattr(report,attr,None)
        if distribution:
            add("plan_distribution","Plan distribution evidence",kind,period,
                len(distribution.counts) if distribution.status in ("measured","stale") else None,
                distribution.status,"reported plan groups",observed=distribution.observed_at,
                runs=(distribution.run_id,) if distribution.run_id is not None else (),source=distribution.source)
            for plan in distribution.counts:
                add("plan:"+str(plan.plan_id),plan.label,kind,period,plan.value,distribution.status,"count",
                    observed=distribution.observed_at,runs=(distribution.run_id,),source=distribution.source)
    for kind, attr in (("current cost","costs"),("previous cost","previous_costs")):
        for item in getattr(report,attr,()):
            add("cost."+item.provenance,item.provenance.replace("_"," ").title(),kind,None,item.value,item.status,
                "currency",item.currency,item.imported_at,item.pool_count,source=item.source,
                method=item.month.isoformat()+"; "+report.cost_basis)
        if hasattr(report,attr) and report.definition.key=="IR05" and not getattr(report,attr):
            add("cost.coverage","Monthly reviewed cost evidence",kind,None,None,"unavailable",
                "currency",report.currency,source="IW10 reviewed cost pools",method=report.cost_basis)
    inventory=getattr(report,"inventory",None)
    if inventory:
        for field in ("current_bytes","retained_bytes","observed_bytes","original_size_mismatches",
                      "original_candidates","original_unresolved"):
            add("inventory."+field,field.replace("_"," ").title(),"current observation",None,getattr(inventory,field),
                inventory.status,"bytes" if field.endswith("bytes") else "count",observed=inventory.observed_at,
                source="IW10 storage inventory",method=inventory.basis)
    for m in getattr(report,"current_evidence",()):
        add(m.key,m.label,"current observation",None,m.value,m.status,observed=m.observed_at,
            source=m.source,version=m.source_version,definition=m.basis)
    return {"schema":SCHEMA,"key":report.definition.key,"title":report.definition.title,
            "version":report.definition.version,"start":plain(report.period.start),"end":plain(report.period.end),
            "previous_start":plain(report.previous_period.start if report.previous_period else None),
            "previous_end":plain(report.previous_period.end if report.previous_period else None),
            "scope":plain(getattr(report,"scope","Authorized aggregate evidence")),
            "rows":rows}


def digest(document):
    return hashlib.sha256(json.dumps(document,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def _csv_cell(value):
    # A negative numeric result is safe; neutralize every other formula prefix.
    if value.lstrip().startswith(("=", "+", "-", "@")) and not re.fullmatch(r"-?\d+(\.\d+)?",value):
        return "'"+value
    return value


def _metadata(document):
    return (("Report",document["title"]),("Definition",f'{document["key"]} v{document["version"]}'),
            ("Period UTC",document["start"]+" / "+document["end"]),
            ("Prior period UTC",document["previous_start"]+" / "+document["previous_end"] if document["previous_start"] else "Not applicable"),
            ("Scope",document["scope"]),("Schema",str(document["schema"])))


def _csv(document):
    out=io.StringIO(newline="")
    writer=csv.writer(out)
    # Rectangular CSV: report context repeated per row for reliable consumers.
    writer.writerow(("Report","Definition version","Selected start UTC","Selected end UTC","Scope",*HEADERS))
    for row in document["rows"]:
        writer.writerow([_csv_cell(plain(v)) for v in (document["key"],document["version"],
            document["start"],document["end"],document["scope"],*row)])
    return out.getvalue().encode("utf-8-sig")


def _xlsx(document):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb=Workbook()
    overview=wb.active
    overview.title="Report"
    for key,value in _metadata(document):
        overview.append((key,value))
    overview.column_dimensions["A"].width=24
    overview.column_dimensions["B"].width=90
    summary=wb.create_sheet("Summary")
    detail=wb.create_sheet("Evidence")
    for ws in (summary,detail):
        ws.append(HEADERS)
        ws.freeze_panes="F2"
        for cell in ws[1]:
            cell.fill=PatternFill("solid",fgColor="17365D")
            cell.font=Font(color="FFFFFF",bold=True)
        widths=(35,44,24,27,27,20,15,20,12,27,12,12,25,48,14,45,75)
        for i,width in enumerate(widths,1):
            ws.column_dimensions[get_column_letter(i)].width=width
    for row in document["rows"]:
        detail.append(row)
        if row[2]!="daily":
            summary.append(row)
    # Preserve exact financial decimals/large counts as text. Force every
    # source string to string type so even '=...' cannot execute as a formula.
    for ws in (overview,summary,detail):
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value,str):
                    cell.data_type="s"
        if ws!=overview:
            ws.auto_filter.ref=ws.dimensions
    out=io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _pdf(document):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, TableStyle
    out=io.BytesIO()
    styles=getSampleStyleSheet()
    compact=ParagraphStyle("cell",fontName="Helvetica",fontSize=7,leading=9)
    doc=SimpleDocTemplate(out,pagesize=landscape(letter),leftMargin=28,rightMargin=28,topMargin=34,bottomMargin=35,
                         title=document["title"],author="LumisPixel")
    def p(value,style=compact):
        return Paragraph(escape(plain(value)) or "—",style)
    story=[p(document["title"],styles["Title"])]
    for key,value in _metadata(document)[1:]:
        story.append(p(f"{key}: {value}",styles["Normal"]))
    story.append(Spacer(1,14))
    headers=("Metric / definition","Observation / date","Value / unit","State / coverage","Source / version / lineage")
    def table(rows):
        data=[[p(v) for v in headers]]
        for r in rows:
            data.append([p(r[1]+" — "+r[16]),p(r[2]+" "+r[3][:10]+" / "+r[4][:10]),
                         p(" ".join(x for x in (r[5],r[8],r[7]) if x)),
                         p(" / ".join(x for x in (r[6],r[10],r[11]) if x)),
                         p(" · ".join(x for x in (r[13],r[14],r[15],r[9],r[12]) if x))])
        obj=LongTable(data,colWidths=[218,122,105,88,203],repeatRows=1,hAlign="LEFT")
        obj.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#DCE6F1")),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F5F7FA")]),
            ("VALIGN",(0,0),(-1,-1),"TOP"),("LINEBELOW",(0,0),(-1,0),0.6,colors.HexColor("#17365D"))]))
        return obj
    story.extend([p("Performance summary",styles["Heading2"]),table([r for r in document["rows"] if r[2]!="daily"])])
    daily=[r for r in document["rows"] if r[2]=="daily"]
    if daily:
        story.extend([Spacer(1,12),p("Daily evidence",styles["Heading2"]),table(daily)])
    def footer(canvas,doc):
        canvas.setFont("Helvetica",8)
        canvas.setFillColor(colors.HexColor("#334155"))
        canvas.drawString(28,18,"LumisPixel | Confidential internal reporting")
        canvas.drawRightString(764,18,f"Page {doc.page}")
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return out.getvalue()


def render(document, format):
    if format not in MIME or not 0 < len(document["rows"]) <= MAX_ROWS:
        raise ValueError("Invalid report export")
    data={"csv":_csv,"xlsx":_xlsx,"pdf":_pdf}[format](document)
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Report artifact budget exceeded")
    return data
