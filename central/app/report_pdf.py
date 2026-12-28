"""Render an immutable diagnostic snapshot without contacting the PC again."""
import io
import os
import tempfile
import threading
from pathlib import Path
from uuid import UUID
from datetime import datetime
from xml.sax.saxutils import escape

LOCK = threading.Lock()


def metrics(report):
    d = report.get("diagnostic_data") or {}
    kind = report.get("category")
    def val(obj, field, suffix=""):
        return str(obj[field])+suffix if obj.get(field) is not None else "Unavailable"
    if kind == "pc_health":
        p = d.get("performance") or {}
        return [("CPU usage", val(p,"cpu_usage_percent","%")),
                ("Memory usage",val(p,"ram_usage_percent","%")),
                ("Uptime",val(d.get("uptime") or {},"days"," days"))] + [
                    (str(disk.get("device","Drive"))+" free space", val(disk,"free_percent","%"))
                    for disk in d.get("storage") or []
                ]
    if kind == "printer":
        s = d.get("summary") or {}
        return [(k,val(s,f)) for k,f in [("Installed printers","printer_count"),("Queued jobs","print_job_count"),("Spooler","spooler_status")]]
    if kind == "network":
        rows = []
        for label, key in [("DNS","dns_resolution"),("Gateway","gateway_ping"),("Public ping","public_ip_ping"),("HTTPS","https_connectivity")]:
            test = (d.get("tests") or {}).get(key) or {}
            ok = test.get("ping_success" if "ping" in key else "success")
            if "ping" in key and test.get("command_completed") is False:
                ok = None
            rows.append((label,"Pass" if ok is True else "No reply" if ok is False and "ping" in key else "Failed" if ok is False else "Unavailable"))
        return rows
    disks = (d.get("storage") or {}).get("partitions") or []
    rows = [(str(x.get("mountpoint","Drive"))+" free space",val(x,"free_gb"," GB")+" ("+val(x,"free_percent","%")+")") for x in disks] or [("Storage","Unavailable")]
    physical = d.get("physical_disk_health") or {}
    if not physical.get("available") or not physical.get("disks"):
        rows.append(("Physical disk health","Unavailable"))
    else:
        rows.extend((str(x.get("name") or "Physical disk"),val(x,"health_status")) for x in physical["disks"])
    return rows


def render_pdf(report):
    with LOCK:
        return _render(report)


def _render(report):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.colors import HexColor
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    normal, bold = "Helvetica","Helvetica-Bold"
    fonts = Path(os.getenv("WINDIR","C:/Windows")) / "Fonts"
    for regular, heavy in [(fonts/"arial.ttf",fonts/"arialbd.ttf"),
                           (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))]:
        if regular.exists() and heavy.exists():
            if "WBody" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("WBody",str(regular)))
                pdfmetrics.registerFont(TTFont("WHead",str(heavy)))
            normal,bold="WBody","WHead"
            break
    out = io.BytesIO()
    w,h=A4
    doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=40,rightMargin=40,topMargin=88,bottomMargin=64,
                          title="WITDA diagnostic report",author="WITDA")
    ink,teal,muted="#14293D","#007564","#516578"
    rid=str(UUID(report["report_id"]))
    def frame(c,doc):
        c.saveState()
        c.setFillColor(HexColor(ink))
        c.rect(0,h-65,w,65,fill=1,stroke=0)
        c.setFillColor(HexColor("#64E1C2"))
        c.setFont(bold,17)
        c.drawString(44,h-40,"WITDA")
        c.setFillColor(HexColor("#FFFFFF"))
        c.setFont(normal,10)
        c.drawRightString(w-44,h-39,"Workplace IT Diagnostic Assistant")
        c.setStrokeColor(HexColor("#D3E0E6"))
        c.line(44,48,w-44,48)
        c.setFillColor(HexColor(muted))
        c.setFont(normal,8)
        c.drawString(44,31,"Report ID   "+rid)
        c.drawRightString(w-44,31,"Page "+str(doc.page))
        c.restoreState()
    story=[]
    def line(text,size=10,color=ink,strong=False,gap=4,keep=False):
        clean=" ".join(str(text).split())
        if clean:
            story.append(Paragraph(escape(clean),ParagraphStyle("line",fontName=bold if strong else normal,
                fontSize=size,leading=size*1.3,textColor=HexColor(color),spaceAfter=gap,keepWithNext=keep)))
    def section(name):
        story.extend([Spacer(1,5),HRFlowable(width="100%",color=HexColor("#CDDBE2")),Spacer(1,6)])
        line(name,13,teal,True,5,True)
    stamp=str(report.get("timestamp","Unavailable"))
    try:
        stamp=datetime.fromisoformat(stamp).strftime("%d %b %Y   %H:%M:%S %z")
    except ValueError:
        pass
    status=str(report.get("overall_status","unknown")).lower()
    items=report.get("findings") or []
    line(report.get("module","Diagnostic report"),23,ink,True)
    line("Device   "+str((report.get("device") or {}).get("hostname","Unavailable"))+"     |     "+stamp,10,muted)
    line(status.upper()+"     /     "+str(len(items))+" finding"+("" if len(items)==1 else "s"),11,
         {"normal":teal,"warning":"#995500","critical":"#B82C43"}.get(status,muted),True)
    elapsed=(report.get("diagnostic_data") or {}).get("duration_seconds")
    if elapsed is not None:
        line(f"Diagnostic time: {elapsed} s",9,muted)
    section("Key measurements")
    for key,value in metrics(report):
        line(f"{key}    /    {value}")
    section("Findings and next steps")
    def priority(item):
        return str(item.get("severity","unknown")).lower() if isinstance(item,dict) else "unknown"
    order={"critical":0,"high":1,"medium":2,"low":3}
    for item in sorted(items,key=lambda x:order.get(priority(x),4)):
        f=item if isinstance(item,dict) else {"message":str(item)}
        desc=f.get("message") or f.get("description") or f.get("issue")
        title=f.get("title") or f.get("name") or desc or "Finding"
        line(priority(f).upper()+"   /   "+str(title),10,ink,True,4,bool(desc or f.get("recommendation")))
        if desc and desc!=title:
            line(desc,10,muted)
        if f.get("recommendation"):
            line("Next step: "+str(f["recommendation"]),10,teal,gap=7)
    if not items:
        line("This scan recorded no findings. Review unavailable measurements before closing the ticket.")
    limits=report.get("limitations") or []
    if limits:
        section("Scope and limitations")
        for note in limits if isinstance(limits,list) else [limits]:
            line(note,9,muted,False,4)
    doc.build(story,onFirstPage=frame,onLaterPages=frame)
    return out.getvalue()


def save_pdf(report, folder):
    target=folder/(str(UUID(report["report_id"]))+".pdf")
    if target.is_file() and target.stat().st_size:
        return target
    payload=render_pdf(report)
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
        temp=Path(f.name)
    try:
        temp.write_bytes(payload)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target
