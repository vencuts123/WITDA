"""WITDA M10 release builder. Windows x64 / Python 3.14.
Run py -3.14 E:\\WITDA_Release.py from PowerShell. No source edits, uploads, or auto-install.
Use --root D:/ if the two project directories live on another drive.
"""
import argparse
import base64
import datetime
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile

VERSION = "1.0.2"
SETUP = "WITDA-Setup-" + VERSION + "-x64"

PATHS = r'''import os
from pathlib import Path
BASE_DIR = Path(os.environ["WITDA_APP_ROOT"])
REPORTS_DIR = BASE_DIR / "reports"
UNIFIED_REPORTS_DIR = REPORTS_DIR / "unified"
UNIFIED_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
'''

COMMON = r'''import multiprocessing
if __name__ == "__main__":
    multiprocessing.freeze_support()

import json, logging, os, socket, sys, tempfile, threading, time, traceback
import http.client, urllib.parse
from pathlib import Path
from contextlib import contextmanager

test = sys.argv[1] if len(sys.argv)==2 and sys.argv[1] in ("--scan-test","--restart-test","--sync-test") else ""
root = Path(os.environ["WITDA_TEST_ROOT"]) if test else Path(os.environ["LOCALAPPDATA"])/"WITDA"
root.mkdir(parents=True, exist_ok=True)
os.environ.update(WITDA_APP_ROOT=str(root), WITDA_LOCAL_REPORTS=str(root/"reports/unified"),
                  WITDA_CENTRAL_DATA_DIR=str(root/"central"))
if test or sys.stdout is None or sys.stderr is None:
    log = root / ((test[2:] or "desktop")+".log")
    sys.stdout=sys.stderr=log.open("w", encoding="utf-8", buffering=1)
logging.basicConfig(level=logging.WARNING)

@contextmanager
def serve(app):
    import uvicorn
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0))
        port=listener.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,loop="asyncio",
            http="h11",ws="none",lifespan="on",log_config=None,access_log=False,proxy_headers=False))
        thread=threading.Thread(target=server.run, kwargs=dict(sockets=[listener]),daemon=True)
        thread.start()
        try:
            wait_until(lambda:server.started or not thread.is_alive(),"Server startup",35)
            require(server.started and thread.is_alive(),"Backend failed to start")
            yield "http://127.0.0.1:"+str(port)
        finally:
            server.should_exit=True
            thread.join(10)

MODULES=[("health","pc_health","message"),("network","network","networkMessage"),
         ("storage","windows_storage","windowsStorageMessage"),("printer","printer","printerMessage")]

def say(text):
    print(text,flush=True)

def require(test,label):
    if not test: raise RuntimeError(label)

def wait_until(test,label,seconds=20):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            if test():return
        except (OSError,ValueError):
            pass
        time.sleep(.25)
    raise RuntimeError(label+" timed out")

def loopback(url,headers=None,method="GET",status=200):
    parts=urllib.parse.urlsplit(url)
    require(parts.scheme=="http" and parts.hostname=="127.0.0.1","Expected local server")
    conn=http.client.HTTPConnection("127.0.0.1",parts.port,timeout=15)
    try:
        conn.request(method,parts.path or "/",headers=headers or {})
        response=conn.getresponse()
        data=response.read()
        require(response.status==status,f"{parts.path} returned HTTP {response.status}, expected {status}")
        return data
    finally:
        conn.close()

def read(url):
    return loopback(url)

def verified_pdf(blob):
    return blob.startswith(b'%PDF-') and b'%%EOF' in blob[-128:]

def snapshots(root):
    return {p.stem:json.loads(p.read_text(encoding='utf-8-sig')) for p in (root/'reports/unified').glob('*.json')}

'''

LOCAL = r'''def navigate(js,name):
    js("document.querySelector('#rail a[href=\"#"+name+"\"]').click()")
    wait_until(lambda:js("location.hash==='#"+name+"' && document.querySelector('#rail a.active')?.hash==='#"+name+"'"),name+" navigation",6)

def local_test(js,url,root):
    wait_until(lambda:js("document.getElementById('overviewTotal')?.textContent==='0'"),'Empty overview')
    say("PASS  Local dashboard opened with an empty test history")
    for tab,category,msg in MODULES:
        say("RUN   "+category)
        navigate(js,tab)
        before=set(snapshots(root))
        selector='[data-tab="'+tab+'"] button[onclick^="run"]'
        js("document.querySelector("+json.dumps(selector)+").click()")
        status="document.getElementById('"+msg+"').textContent"
        wait_until(lambda:js(status)!="Running diagnostics and saving report…",category+" scan",130)
        result=js(status)
        require(result.startswith("PDF and JSON saved"),category+" did not render and save PDF + JSON. "+result[:120])
        reports=snapshots(root)
        diff=set(reports)-before
        require(len(diff)==1,category+" expected exactly one new JSON")
        key=diff.pop()
        require(reports[key]['category']==category and reports[key]['report_id']==key,category+" incorrect category or ID")
        needed={"pc_health":"performance","network":"tests","windows_storage":"windows","printer":"summary"}
        require(needed[category] in reports[key]["diagnostic_data"],category+" incomplete result")
        require(verified_pdf((root/'reports/pdf'/(key+'.pdf')).read_bytes()),category+" invalid PDF")
        require(verified_pdf(read(url+'/api/reports/'+key+'/pdf')),category+" PDF endpoint")
        wait_until(lambda:js("Number(document.getElementById('overviewTotal').textContent)")==len(reports),'Overview refresh')
        for kind,label in (("pdf","Download PDF"),("json","Export JSON")):
            check_export(js,root,key,kind,'[data-tab="'+tab+'"]',label)
        say("PASS  "+category+" rendered, reports saved and desktop exports verified")
    navigate(js,'history')
    wait_until(lambda:js("document.querySelectorAll('#historyTableContainer tbody tr').length===4"),"History rows")
    js("document.querySelector('#historyTableContainer button').click()")
    wait_until(lambda:js("!!document.querySelector('#historyDetailContent h2')"),"Local report details")
    require(len(snapshots(root))==4,"Viewing a report created a duplicate")
    for kind,label in (("pdf","Download PDF"),("json","Download JSON")):
        key=js("witdaCurrentReport.report_id")
        check_export(js,root,key,kind,"#historyDetails",label)
    say("PASS  Overview, History, report details and desktop exports")

def check_export(js,root,key,kind,scope,label):
    path=root/"exported"/("WITDA-"+key+"."+kind)
    path.unlink(missing_ok=True)
    expression="Array.from(document.querySelectorAll("+json.dumps(scope+" button")+")).find(b=>b.textContent.trim()==="+json.dumps(label)+")"
    wait_until(lambda:js("!!window.pywebview?.api?.export_report && !!("+expression+") && !("+expression+").disabled"),"Export button ready")
    js("("+expression+").click()")
    wait_until(lambda:path.is_file() and js("document.getElementById('exportNotice')?.textContent.startsWith('Saved ·')") and js("!exportPending"),"Desktop "+kind+" export",30)
    original=root/"reports"/("pdf" if kind=="pdf" else "unified")/(key+"."+kind)
    require(path.read_bytes()==original.read_bytes(),"Desktop export differs from saved file")
    say("PASS  Desktop "+kind.upper()+" export")


def desktop():
    from app.main import app
    with serve(app) as url, tempfile.TemporaryDirectory(prefix="witda-view-",ignore_cleanup_errors=True) as profile:
        os.environ["WEBVIEW2_USER_DATA_FOLDER"]=profile
        os.environ["PYWEBVIEW_GUI"]="edgechromium"
        import webview
        webview.settings["ALLOW_DOWNLOADS"]=True
        webview.settings["OPEN_DEVTOOLS_IN_DEBUG"]=False
        require(b'id="rail"' in read(url+"/"),"Missing Local HTML")
        from app.services.desktop_export import DesktopExport
        def test_dialog(dialog_type, **kwargs):
            folder=root/"exported"
            folder.mkdir(exist_ok=True)
            return (str(folder/Path(kwargs["save_filename"]).name),)
        bridge=DesktopExport(url,webview.FileDialog.SAVE,dialog=test_dialog if test else None)
        win=webview.create_window("WITDA Local"+(" | Release check" if test else ""),url+"/?desktop=1",
                                  js_api=bridge,width=1220,height=790,min_size=(850,600))
        bridge._attach(win)
        passed=threading.Event()
        errors=[]
        def on_start():
            try:
                require(win.events.loaded.wait(60),"WebView2 failed to load in 60 seconds")
                if test:
                    js=win.evaluate_js
                    if test=="--scan-test":
                        local_test(js,url,root)
                    else:
                        wait_until(lambda:js("document.getElementById('overviewTotal')?.textContent==='4'"),"Restart overview")
                        rows=json.loads(read(url+"/api/reports"))["reports"]
                        require(len(rows)==4 and {r["report_id"] for r in rows}==set(snapshots(root)),"Restart report IDs")
                        say("PASS  All four reports survived restart")
                passed.set()
            except Exception as exc:
                errors.append(str(exc))
                traceback.print_exc()
            finally:
                if test or errors:
                    win.destroy()
        webview.start(on_start,gui="edgechromium",debug=False,private_mode=False,storage_path=profile)
        if errors or test:
            require(passed.is_set(),errors[0] if errors else "Test window was closed too early")

if __name__=="__main__":
    try:
        desktop()
        if test: say("VERIFIED "+test)
    except Exception as exc:
        traceback.print_exc()
        if not test:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(exc)+"\nSee "+str(root/"desktop.log"),"WITDA Local",16)
        sys.exit(1)
'''

CENTRAL = r'''def check():
    import run_central
    from app.sync import work
    app=run_central.app
    expected=set(snapshots(root))
    require(len(expected)==4,"Expected four Local reports")
    with serve(app) as url:
        require(b'id="rail"' in read(url+"/dashboard"),"Missing Central dashboard")
        def request(path,headers,method="GET",status=200):
            return loopback(url+path,headers,method,status)
        request("/api/overview",{},status=401)
        ticket={"X-Witda-Launch":app.state.launch,"Origin":url}
        token=json.loads(request("/session",ticket,"POST"))["access"]
        request("/session",ticket,"POST",403)
        headers={"Authorization":"Bearer "+token}
        say("PASS  Central session and launch ticket")
        stop=threading.Event()
        worker=threading.Thread(target=work,args=(app,stop),daemon=True)
        worker.start()
        try:
            def ready():
                data=json.loads(request("/api/overview",headers))
                rows=data["reports"]
                return len(data["devices"])==1 and len(rows)==4 and {r["report_id"] for r in rows}==expected
            wait_until(ready,"Central automatic sync",40)
            for key in expected:
                path="/api/reports/"+key+"/pdf"
                request(path,{},status=401)
                require(verified_pdf(request(path,headers)),"Central PDF invalid")
            say("PASS  Central device, report IDs and all four PDF downloads")
        finally:
            stop.set()
            worker.join(5)

if __name__=="__main__":
    if test:
        check()
        say("VERIFIED "+test)
    else:
        import run_central
        run_central.main()
'''

INSTALLER = r'''"""Per-user WITDA setup. The build checks extraction in an empty test folder."""
import ctypes, hashlib, os, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

TITLE="WITDA 1.0.2 Setup"
HASH="@SHA256@"
APPS=(("WITDA Local","Local/WITDA.exe"), ("WITDA Central","Central/WITDA-Central.exe"))

def unpack(folder):
    payload=Path(__file__).with_name("applications.bin")
    with payload.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=HASH:
            raise ValueError("Damaged installation package.")
    with zipfile.ZipFile(payload) as archive:
        for item in archive.infolist():
            parts=Path(item.filename)
            if parts.anchor or ".." in parts.parts or ":" in item.filename or "\\" in item.filename:
                raise ValueError("Unexpected path in installation package.")
            archive.extract(item, folder)
    for _,rel in APPS:
        if not (folder/rel).is_file():raise ValueError("Missing "+rel)

def shortcuts(target):
    cmd=r"""
$ErrorActionPreference='Stop'
$shell=New-Object -ComObject WScript.Shell
$desktop=$shell.SpecialFolders.Item('Desktop')
if (-not $desktop) { throw 'Windows desktop unavailable.' }
$created=@()
try {
    foreach($pair in @(@('WITDA Local','Local\WITDA.exe'),@('WITDA Central','Central\WITDA-Central.exe'))) {
        $link=Join-Path $desktop ($pair[0]+' 1.0.2.lnk')
        if(Test-Path -LiteralPath $link) { throw 'Existing shortcuts were preserved. Move the old versioned shortcuts first.' }
        $exe=Join-Path $env:WITDA_INSTALL_ROOT $pair[1]
        $shortcut=$shell.CreateShortcut($link)
        $shortcut.TargetPath=$exe
        $shortcut.WorkingDirectory=[IO.Path]::GetDirectoryName($exe)
        $shortcut.IconLocation=$exe+',0'
        $shortcut.Save()
        $created+=$link
        if(-not (Test-Path -LiteralPath $link)) {throw 'Shortcut creation failed.'}
    }
} catch {
    foreach($link in $created) {Remove-Item -LiteralPath $link -ErrorAction SilentlyContinue}
    throw
}
"""
    shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    result=subprocess.run([str(shell),"-NoProfile","-NonInteractive","-Command",cmd],
        capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,
        env=dict(os.environ,WITDA_INSTALL_ROOT=str(target)))
    if result.returncode:
        raise RuntimeError("Could not create desktop shortcuts. "+result.stderr.decode(errors="replace")[:280])

def install(target):
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():raise FileExistsError("Already installed. Existing files preserved.\n"+str(target))
    with tempfile.TemporaryDirectory(dir=target.parent,prefix="install-") as temp:
        staged=Path(temp)/"new"
        staged.mkdir()
        unpack(staged)
        staged.rename(target)
        try:
            shortcuts(target)
        except Exception:
            target.rename(staged)
            raise

def box(text,flags=64):
    return ctypes.windll.user32.MessageBoxW(None,text,TITLE,flags)

if __name__=="__main__":
    if sys.argv[1:]==["--verify"]:
        dest=Path(os.environ["WITDA_VERIFY_DEST"])
        try:
            dest.mkdir()
            unpack(dest)
        except Exception as exc:
            Path(os.environ["WITDA_VERIFY_LOG"]).write_text(str(exc),encoding="utf-8")
            sys.exit(1)
    else:
        target=Path(os.environ["LOCALAPPDATA"])/"Programs/WITDA/1.0.2"
        if box("Install WITDA Local and Central for this account and create desktop shortcuts?\n\n"+str(target)+
               "\n\nLocal needs Microsoft Edge WebView2. Existing development history stays in its original location.",36)==6:
            try:
                install(target)
            except Exception as exc:
                box(str(exc),16)
                sys.exit(1)
            box("Installed. Open WITDA Local 1.0.2 or WITDA Central 1.0.2 from the desktop.\n\nUser guide\n"+str(target/"Guide.txt"))
'''

GUIDE = r'''WITDA 1.0.2  |  Windows x64
Workplace IT Diagnostic Assistant

Open WITDA Local from the desktop. WebView2 Runtime is required. A warning
or a critical finding can be a successful scan. Check Overview and History.
Use History to download a new PDF if the saved PDF is missing.

Open WITDA Central separately. Keep its console open for sync and use the
dashboard tab it opens. Ctrl+C in that console stops Central. Stop any older
Central session on port 8100 before starting this copy. A bookmark alone
cannot start a session. Reopen Central for a new ticket.

Reports are stored under %LOCALAPPDATA%\WITDA\reports in unified (JSON)
and pdf (PDF). Central's database and device ID are under
%LOCALAPPDATA%\WITDA\central. Central looks for new reports every 10 seconds.
Only use reports from this PC. Central retains its own copy of synced data.
Developer history is separate. To bring previous Local history over on this
same PC, close both apps, back up both locations and copy only missing
UUID-named reports from reports\unified and reports\pdf into the corresponding
folders above. Never replace newer files. Reopen Central to sync.

This edition uses IPv4 loopback for one trusted Windows account on one PC.
Reports contain device and network identifiers. Restrict access to your
account and review exports before sharing. Reports are not encrypted by WITDA.
Network Diagnostics makes external connectivity checks. Keep personal data,
logs and the database out of source control. Back up the reports and central
folders together with both apps stopped.

If Local fails to open, check %LOCALAPPDATA%\WITDA\desktop.log and WebView2.
To remove this version, stop both apps and remove its desktop shortcuts and
%LOCALAPPDATA%\Programs\WITDA\1.0.2 folder. Reports stay in %LOCALAPPDATA%\WITDA.
'''

LOGO = 'iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAYAAABccqhmAAAQAElEQVR4nOzdCXxU1b0H8N+Zyb5OgCSsyYQERapVBMUdELUiqIhrxSpaq+1r3+d1ee2rrVpqtdX6ea21frq81gWLilZREBWRXUUEWbRatoRsLFkhO1nnvnMuDCYhyyx3Ofee//fzgSSTmWSSzPnfe3/n3P+NgUOlDMmZwGK9+V5o+dBYgQZtLBiGMP4p/ulkDSyFQUsGWCIIiZh2lL+WmvlrqYm/lpr466wZGg4zxor454q6wIq0zkBhU23pTjgQgzN40oaOmQRvzJUeaFdqwBT+B/CCEElomtbFB9PHAbAV6Opc0VBbvpXfHIDkpC0AKSnDMz1JiTMZ067kT/Ny/kSHgRCH4BupGl4VVvK9hxXa0bZ3GhsP1kBCkhWAkUnpmfGz4MGNfJdrFn96SSDE8bQWXhCW84LwSn1VxzvAwRZIQoICQIOeqKR7MYhdDhS2wUa2FgBfZu5EjbH7+btz+DG9B4QogmcGIh94A4Gu39TXlH8Cm9hSANKz8i7nb/6HMcwAIYrTNKwG44Wgsmw1LGZpAUjPyuFTdZ6/MbBLQQjpQROhodb53Ybq/YWwiEVTaQXxaVlpP+d7+Yv54B8HQshJ+GFwPpj33vjkDNbWXPcRLJhGNH0PQN/qw/MK/+EmgRASEr43sJWP/5vqq8r2wUSmBm9pWbnzGLyf0uAnJDxizIixI8YQTGTKHoDP5/chjv2Rf/XbQAiJjoZFdazl26isbIbBDC8AqVk5F3qZ9yX+7hgQQgzBDwmKENBuqq8p3QYDGVoA0jP9N8PDFvIvGg9CiKE0oI2ngjc1VhYvg0EMmwVIz867m79ZyI9dYkAIMRzfsMYwDTfGp6QXtTXX/wsGMKQA+LJyf8QH/lP8n1POLiTEkfgI8/BdgbkJyb5KPlUY9QrCqAtAelbe43zcLwAhxBLsmNnxSb7Wtpa6DxGFqApAepb/Xv5Efg1CiOX42LssLjm9mh8ObEGEIt5lTxuWO4t52DI6iYcQ+4iTigKMzeHB4JuIQEQFwDfMP1XzYgUDSwAhxFYatFbWpV1VV1O6FmEKuwCkDxszmXli1vBHpoIQIgcNjZ2dXec3HS77IpyHhVUAMjLGpmtxgR38YX4QQqTC9wSKWRvOrqsrqQv1MWEdvwdiA8/S4CdETvyQPE+LY38P5zEhzwL4sv3f54Hf90EIkRZjmBAfxhqBkA4BRA9+b6x3O79zHAghktOaOzsCU0LJA0I5BPDwwb+QBj8hTsGS+Zjlh+uDj+9BDwGOL/a5B4QQx+Ab7FH8UKBisEOBAQ8BUlNHDfUkxe2ii3IQ4jzi4iSBlvbxjY0Havu7z4C7CN7E2P+lwU+IM4mx60mMfWSQ+/QtfVjOJOb12tavnBASPXHNQgS6zuvv2gP97wF4PANWDkKI/PSL6Hq8D/f7+b5uFFt/XgC20Pn9hDgf3wvQ+F7AuX3tBfS9B+D1/JgGPyHuoI9lr/e/+/xc7xvSMkePYyz23/wh1NqLEJfg+wCdgQD7SmPNvj3dbz9pD4CxmB/R4CfEXcSY9ngCPzzp9h4fZWcn+7SkCn5rCggh7qKhsU5rGonq6qbgTT32ANK6Eq+mwU+ISzGkpmnJs7vf1KMAeDy4BYQQ1+o9xk8cAqSkDM/0JiUe4McKsSCEuBIPAzu6WMvopsrKKvHxiT2AmOSEeTT4CXE3McZjkHhr8OPuhwBzQAhxPw3Tgu8GC0CcBnYeCCGupzFchOOH/3oB8A3zX0AX9CREDQxsqC/Tf6Z4/9gegOfLXQJCiAKOj/ljBYBRASBEKVr3AqCxs0AIUQibpv+fnOkfHuthh0AIUUublhETq2E8CCHKCcRjvEfzUAEgREWeAMbHMEYFgBAVaXzse3ga6AchRDkMfA+AV4Hh1PvLGSae9VU89MBPIbMHf/Uotu/4DER+YuzH8D0AH6gCOIIYWAmJCZh8tpyztp9s20GD30n42PcwxhJAHOOnP/8lurq6IBvxnMRzI84hxr5H00AFwEG2bv8Uz7/wMmQjnpN4bsQ5xNhn6dl5rXQikLMMHToE2z9eh9QUObq3NTY1YeKUaaitPQziHBrQ5qHB7zxioP3uD3+CLMRzocHvPGLsM192ngbiOHFxcfhk42qMGT0KdirffwCTL5iB9vZ2EOfxgDiSGHALHn4MdhPPgQa/c1EBcLAlbyzXp97ssnb9B/pzIM7ligLgTYyHJyEOKrJrWlB8z/seeAgqEq818ZpzA29CSsYCOFTaeD/G3TMXZ/7iW2itrkPD7lKo5lBFJYYPz8bEM8+AlRYuWowXF78KFY2efTHOfeonSByRiaOHatB+pAFO5bgQUFTfkV87H7nXTUf6aXknbq/fWYwP5y+AiqyeFlR92u/iFx9Bav7oEx+L117p62tx8N2PEGh1Vh7imD2AlLyRGHev2Nrfg5EzzkVCZkaPz4uPD63ZwqtxI1Rz9OhRcQ14TLvkQljh0cefwNp170NF+l7nXdf2uE289rIvnojcGy9D4vChOHqwGu11zngdSr0H4ImPxYjLz0MO39pnnJ4/6P3LeBX+/NHnoCKrpgVVn/Y7/b47kTNn2qD3O/J5IcqXrMWB9z6G1t4BWUlZAJJzhyP3hssxauYFiE1NCvlxnUfbsPrK76HLYbthRpk7Zzae/suTMNNt8+/FWyveg4q8/PBzxoqnEBNGANjR2Iz9b29E2Wur0FxaAdlIUwBYXKy+az/mumkYcuYpiNRnv34G+5euh6qWvPw8pk+9CGZYvXYDbvj6fKhqDN/yn8H3ACJVu2M3yl9fh0OrN0Pr6IQMbC8ASaOz+bHTDL61vxBx6dGHWCqHgcKppxTgw7XvwOv1wkhi2u/C6TOxe08hVNU7/ItUe30T9r/1Pkr/uVrPC+wUAxuwGC+GX3oOP5aajqGTjO1IJmYGUsaOQtO+A1CRGKDizLw7b78VRhJfU+XBL8I/Iwa/IDZ0Y2+dqf+r3bpTz64q1n4CrdP69RyW7gEkjsxE7vV8az/rQsRnpMEsKoeBgtHTgnS2X+jhX6TaDjdg//L3UbZkjb62wCrmTwN6PfrWfsKP5mHCD+bx4/txYYUokUj2j0TJ4ndtqagyMHpaUOVpP0GEf2cuuBeeWPN2mMWYENmX/+Yr9DHSyYPs5rIK/aR9M5m2B5CQPQQ5fGsvVk0lDE2H1VQPA42aFty1ey+mXn610if8RBv+Raq1tg7739zA9wrWorXSnL0vU84F8J1RgEuX/R4Fd8y2ZfALOddOhcrEgL3v/ujX6t+/4BHlz/bLmTsddkgY6kPB/Gv0seQLYR1MJEwpAHWfF9m+Esr3lXw9DFSZmK8XU3eREo+N5vFuIMK/9FP9sFMb3xOo+2IfzGDO2YD8uKXsjbWwm/+my6G6n//i4YjOFhSPEY9VnViFareyZetNywJMOx247PV1ehBlp5FXXqAHOCoLTguGS/VpP8F7/MQzO4kxJBYPmcW0AtBaUYuaTZ/DTiJZHWHzH1AGjzz2O30qL1TivuIxqhMbkBibz/uv3vQv0wJAwdSGIDIcBuRKsAtnt3CbiP7msd9Tk0/IcQhZZuLWXzC1AFSu32Z7GBhcGai6P/31GX1KbzDiPn99eiFUZ+TKv0iJ8K9qwzaYydyWYBQGSkNM5YkpvcGI+wQCAajO7eFfkOk9ASkMlMdg03o07XeMCuFfkOkFQA8DP6YwUBb9TQvStN+XVAj/gizpCixOzrEbhYHH9DctSNN+X1Ih/AuypABQGCiX3tOCNTW1NO13nCrhX5A11wWgMFAqvacFf/1bmvYLUiX8C7LswiAUBsolOC0o/oke/0St8C/Iso5AwTAw8zxrL2DRXTAMVPk04aDu04I07XeMSuFfkKWXBqMwUC407deTSuFfkKUFgMJAIivVwr8gay8OqoeB62A3CgNJb6qFf0GWXx1YHAZQGEhkomL4F2R5AaCVgUQ2KoZ/QbZcF6B0yVpbZwME0eJZtdmANJ5/iN/7sMmn6U1b40S/Rr4z1lhYjpbyKjTsKUXFuk9seSHaya6ef92VL1kDO9hSAKrWb0Vrbb1tDUMF34SxSD0lB417yuBm4nLqY665BHlf/xqSRmb1eR/RjvrY5dguwoQfzkNDUTkqVm1GycvvobP5KNxMhp5/ovtv5YbtsINtlwePTUvCkLNOhd2qP/wUbiUuwDLlyZ9g+PTJiE1NDvlx8UPSMXTyBIy5dioCnR2o+9ychpQyGHf3HH1myE7Fi1fi8NadsIPlGUCQDCsDxfUI3RgGevnx7MRH/gNnPngPL7ShD/ze4nypmPCD2zDpt/8FT1ws3EYP//jxv5308M/GZfK2FQDqGWgOT3wszn3qJxhx2RQYJXvq2Zjy5/v0wuImKod/QbYVAKFs6TrYzVUrAxnDWQ99BxmnF8BoGafn4+xH/xNuouLKv95sLQCV67bSykAD5d4wA8OnTYJZxAzCKd+5AW6g6sq/3mwtALQy0Dix6Sk45d65MFvB/KtdUTBVXfnXm70FALQy0Cjjv3tjWEl/NAruvAZOpvLKv95sLwCyrAy0Ow2ORsLwoRh99SWwyojLztW/p1ONnEnhX5DtBUCQ4TBArAx0KrFFZh7r/pTie4lDAafy30jhX5AUBYDCwMiJufrRsy6C1UbPvlj/3k5D4V9PUhQACgMjN/Ybs+CJtX5Ft/ieebddBaeh8K8nOQoAKAyMRExKkj71Z5fc6y911OIgCv9OJk0BoDAwfP6bLrO1YMUkJcB/8xVwCgr/TiZNARBk6BnolDBQLPnNleCQxX/LFfpzcQIZdv/Ll9j/Gu9OqgJQ9f4OCgNDJApVfEYa7Caew5hrpkJ2Mpz2K8K/yvftOe23P1IVAK2ri8LAEDCvRw//ZJF/x2z9OcmMwr++SfdXozBwcCOvPB8JmRmQhXguI6+Q96xKCv/6J10BoDBwcAXz5VuKW3CXvMuDKfzrn5T7bbQysH/Zl5yN5JzhkI14TlkXnwUZ0cq//klZAKo2bKcwsB8yb2nHfXMOZEMr/wYmZQGgMLBvQyadZnv/uoGI5zbkbPv7PHZH4d/ApI1uKQw8Wf7t8iT//cm/XZ6ThCj8G5y0BYDCwJ7E4Yjd11IIReb5Z0hz6ETh3+CknrylMPBLon21UxTcdS1kQOHf4KQuABQGHiOab4je/k4xYsY5tjcMofAvNFIXAAoDjxl3l7UNP6KlNwyxuW0YhX+hkf5VpXoYGD/Mh1GzLobTiCYldjUMofAvdNIXAD0M3PwF7GRnGJg370p4YrxwGtEwxK7zFSj8C50j9itVPU1Yb/gx176GH9ESV90VP4PVKPwLnSMKgKphoP/myx3drlw0DMm98TJYicK/8DiiAKgYBoomG+KS3k43VhzCWNgwhMK/8DgmWlYtDMy5bpplF/owk/gZxGXGrUDhX/gcUwBUCgP1hh+3yb/sN1T5t1vTMITCv/A5Z3IZ6oSBo3iRkanhR7T0hiFfOw9mo/AvfI4qSbN9vwAADt1JREFUAKqEgfkOvupOfwruNHd5cBr/u1D4Fz5HFQA9DFy6HnYzMwzMmjpJyoYf0RI/U/YlE2EWGc7ZcFL4F+SoAiCULVnj6jBw3J3u2/oHmXWSEIV/kXNcAXBzGDhkstwNP6J1rGHIeBiNwr/IOa4ACG4NAwvumA23EzMCRqPwL3KOLABuDAPFCrZh554OtzO6YQiFf9FxZAFwYxiYr8DWP8jILIDCv+g4sgAIbgoDk8ZkO6rhR7SMahhC4V/0HFsA3BQGimafjDGowqiGIRT+Rc+xBUBwQ89AveHHVRdBNUY0DJEh/JPtar/hcnQBqFq/zfFh4NjbZjqy4Ue0om0YIkv4J9vVfsPl6ALg9DBQNMvIue5SqCr3hhkRNwyh8M8Yji4AgpPDwLxbrnB0w49oiZ89koYhFP4Zx/EFwKlhoGiS4ecFQHWRNAyh8M84ji8AghPDwJw5013R8CNakTQMofDPOK4oAJVrtqC1th52EmFg2rickO+fx8M/u3UebeX/2mC3vFtD/12knppre/jXKsI/h678680VBUDYv/x92C3n+tACPTEFlpg1BHYreWUVSl9dDbsljRjGp0JDO4TKnWt/aFq+zP7g2SiuKQBOCgNlaPgR6OhEyYsrULzobf19u4XSMITCP+O5pgA4JQzMnj5ZioYf5W9u0NdQiH8y7D2F0jCEwj/juaYACE4IA2U45VcLBFC0cPmJjwufe1O/zW6DnSRE4Z/xXFUAZF8ZOPScr0jR8OPge5v0PaYg8f6hVVtgt4EahtDKP3O4qgDIvjIw/w45Wn0XPbf8pNsKn10KGfR3WjSt/DOHqwqAIGsYqDf84HsAdqv8YAea9h046XZxW9VHn8Fumeed3DCEwj/zuK4AyBoGFsyXo+HHvuffGuBzyyGDcd+c0+NjCv/M47oCIMgWBoqGH9nT7G/4ceSzvTjy6Z5+P394227U7yyG3YZfOrlHwxAK/8zjygIgWxgojmtlaPgh0v7B7H36DdhNbxhyfEaAwj9zubIAyHI1YXGmm97wY+aFsFtj0X5Uf/jpoPerep9nBGWHYLeca6fqvzsK/8zlygIglEtQAEbxY9dx37pOioYfoWz9T9z36WWQQcFd11hyTcHBlL/hnqW/vbm2ABw9VKMHN3aKSUyQYgvWcqAKh1ZuCvn+B1dsRAv//dkt9/oZ+u/QTlUbP+2xZsJtXFsABBnWBMhg36J3EK7iF8J/jBu5ceqvO1cXABnCQLu1HWmI6Ow1cfUl8ViVuTn8C3J1AZBlZaCdil98B1pnF8IlHlOyeCVU5ubwL8jVBUCQYWWgXTpbWlH6z8jP9y95eaX+NVTk1pV/vbm+AIgAp3aLvSsD7VLyynvoiqLjj3hs6WtroCK3rvzrzfUFQChVoJL3pjf8eOldREuWhiFWc+vKv96UKAAqhoFlS9cZ8jPL0jDESiqEf0FKFADVwkDR3GPfP96GUWRpGGIVFcK/ICUKgKBSGHhw5SZDF6/I0jDECqqEf0HKFABVwkDxAu7e7ssosjQMMZsq4V+QMgVAUCEMrOqn4Ue0ZGkYYjZVwr8gpQqACmHg3r+bdzrvvoVyNAwxi0rhX5BSBUCEgeUuDgNrt+9Cw64SmOXwdjkahpilbOkGZcK/IKUKgFDq4jBw38K3YLa9T7szC9DDvzfU2v0XlCsAbg0D9YYfFhyjV/Fd5OayCriNauFfkHIFQHBjGFj4rHVNPNy4F6Ba+BekZAFwWxgomp8cWrUZVjn03ib9e7qFiuFfkJIFwG1hYOHCNy0Nr7SuAIoWGbfS0G4qhn9BShYAwS1hoGjasf9N69fqi56LbmgYomr4F6RsAXBLGLjvhcgafkTLLQ1DVA3/gpQtAEKZw7u9imYdZa9G3vAjWm5oGKJq+BekdAGoXLfV0WFgySsro2r4ES29YYiNBShaKod/QUoXACeHgccafti/Cy66Bzu1YYjK4V+Q0gVAcGoYWMaDKxn2XsRzKH9zA5xG9fAvSPkC4MQwMMADuEh6/ZtFnH7stIYhqod/QcoXAMFpYeDB9zZJdbWaYw1DrFuIZATVw78gKgBwVhgodl0LJVyKa+VS5GhR+PclKgBwVhhY+cEOtJRXQjZ6w5CNg199WAYU/n2JCsBxTgkDC01s+BGtIgc0DKHwrycqAMc5IQys3bbb1IYf0TqyY4/0DUMo/OuJCkA3soeBReKkH8ntlXgPRaDwrycqAN1UrN4s7Qku9btLUMO3XrITTUkbisoho7bD9ajcsA3kS1QAetm/TM5FLUX/ML/dl1GsaE0WCaef+2EGKgC9yBgGiuYbFQ66MIe4MIlsDUMo/OsbFYBeZAwDxaW5HDVtJS5O8g+5GoZQ+Nc3KgB9kGlXUW/44cCLc5YvlathCIV/faMC0AeZVgbuW/S2LQ0/oiWec7EBlyc3Aq386x8VgD7IcjXhjsZmlL22Bk4lnnvnUfsbhtDKv/5RAeiHDFcTLnl1la0NP6LV2dSC0ldWwU4U/g2MCkA/7A4Du1rbUbxoBZyu+MUVtjYMofBvYFQABmBnGCgOQcQW1OnsbhhC4d/AqAAMwK4wUG/48bx7rsRrV8MQCv8GRwVgAHadJnzg3Y/QVlMHtxCHUwdXfQyrUfg3OA//9Tg3ZbKAWBloNTdt/YOKnrX+RKayV+0NIGUnxr6H/++eTY0JxNar9DXrWl8fWLERzSWH4DaiYciBlR/BKmIGpa22HmQAfOx7GIOzr+xgAdGCy4oku6u1DbueXAy32vXES/rPaDbxtyp82jktyuyj1Xn4PCkVgEGILcnOJ1+C2cRlt9281RI/W6EFhwI7//AS2g/T1n8wjO/gevj/dAgQArGgRYRzZqlYv1Vf9ut2RTzfqPrQvN6B4m9U+k869g+Fxvf+vYnJvtlgbDzIoKo2bEeKfwRSx46CkWo2f4GtP36C77sqkFjzH/HQ6s3IOKMASaOyYKTK9duw44G/UPIfIqZhqzc+2XcWY+wikMHxF1bF6i2IG5IG34SxMIKYZfh0wf858oSfiPFCJ65twDc8vBDkg3min40Wi412PPBnGvxh4L+ppd7EJN9o/oeYAxKyar4L23KgGr7T8xGTlIBIHK06jC8eW4h9opOuw66qYwheBA5v3YmqjZ8hfbwfCZkZiETLoRp89tDfsE+y/gNOwPcAnma+Yf5p8DJaLxkBT1wM8uZdhbxbrkCcLzWkx9TvKtG3+vsdelFSswyfcS5O+fZcpOSMCOn+YuCXv7EORc/J3yhVWl3adObz+f2IZ3L3cnaAIZNPw4hLz0H6aXmI96Uhlh8maO0daNhTioa9ZTjyeSFqt+xER30TSP/STx+LzClnYOik05CQPQTxQ9P1QwSxJLujvhmNxftx4O0PUbPpc5DodAS0EXwmAB5fVt4RPhuQBkKIGjTU11UV+0T6EuAHA3TGBCEqYdoO8eZY/KphHQgh6jg+5o8VgAAVAEKUcnzMs2MfFcSnZ3fWMbDI5rQIIY4hzgKsrywWmV/78RUYhW28Elh/wjYhxHqato7/3y7e7b4ES+6rOhJCDMEYTjSbPFEAOptbX9A0dIAQ4lpijHe1tC8KfnyiADQ1VVQzaLSekhAXE2O8sfHgiQs39jgLIxCAe7tREEKE57p/wHp8Kjs72aclVfBbU0AIcRmtua6yxMffOdHequd5mJWVzfxOr4EQ4j4aXkW3wS+cdCJ2QOt8hAcF9l3KhRBiODGm+dh+uPftJxWAhur9e8FoL4AQV+Fjmo/twt43992KpSvwuGb3lTEJIYYQY5kFtMf6+lyfBaC+pmwrf7MShBDH40n/srrq0j7P+O23GZvWxR7khUOhRnWEuI8Yw1og8Kv+Pt9vAWioLd7M3/wdhBDHYgxPHd+j7/vzAz04NXXkME9S/L/5nTJBCHEUHuLV1Aea8lBd3W8fugH7MetLBjXtQRBCHIcHfz8eaPDr98HgPOnZ/o0MbAoIIY7At/6f1FcWnzPY/UK5IkOgqyNwF/+SLSCEOIDW0tUZuD2Ue3pDuVP70frq+GTfYcbYbBBC5BbAPQ01pSFdIDGUQ4AT0rP8S3gRuA6EEDlp2sK6qpL5od49rIuyeTo8d/LvUAJCiIS0krqqzu+E84iwCsCRI/vqOzsCszVotSCESEOMSTE2gf1Hw3lc2JdlbTpc9oXW2TWTf8NWEEJsJ8aiGJNibCJMEV2XuaG2fEsA7CZN0xS8rC0h8hBjUIxFMSYRgZBmAfrS3ly3Jz45vYaHgrNACLEF3/p/r7Gq5AVEKOICILQ1129JSPYxMDYNhBBradov66tKH0cUoioAQmtz3br4lIwD/MlczfcGwppWJISET5zhxzTcXVdd8gSiFHUBENqa67YlJPl28T2Bq3kFiAEhxBTisl6ahmvqq0tehQEM3WL7hvmn8VjxdV4IfCCEGEtDfScf/E3VxRtgEMN32dMyRxd4WOwS/pXPACHEINoXPPC/pr6qbB8MZNIxuz/Bl4U/8z2B+SCEREfDoroq793iIr4wmKmhnS/TfwcvAn/k3yUVhJDwaGgKIPDthqrSiKf5BmN6ak+HBIREwpxd/t4MmQUYSFtLw+HW5mHPxCdrDbzaTOGFIB6EkL5paOTTfAvqq2LubGsuroHJLJ23T8nOzvJqCQ/zb/tNxlhEy5AJcSN9WT1jz3ah5WdNlZVVsIgtC3eSs0efEYOY+3m1u4EKAVHZ8YH/WqALDzTWFO+GxWxduZc6LO9Ur0f7mQbM44XA9MMRQmShr+YDe7ErgEfsGPhBUizdTc/OzWMaW0CFgLgdf423Qwss5CPvN/WVpcWwmVRr9zMyxqZ3xWjfYEy7ixeCiSDEJfjA38w3+894OjyLRWMdSELak3d8mf6z+Js7NMZmM4YCEOIwmoZCpmnLO7sCf2s6XPZvSMgRZ+8lZ/qHx4BdwjyBi6Cxi3k1/SqFh0QmIszjg+kzHuh9oAW0DzqB9c3VJRWQnGNP300Zmnsai/EUeKHl8x8jn/8B8vlPM4QHK8n8z5GigaUwaPx9lghCIqYd5a+lZv5aElfYaeYbnyb+GuPz81pRIIAiPvKLNI0VNdaW7IID/T8AAAD//0Oli3YAAAAGSURBVAMAtyMGBSr8tv0AAAAASUVORK5CYII='

def put(path, text):
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(text,encoding="utf-8")

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file,"sha256").hexdigest()

def stage(src, dest, local):
    # Copy only application code and the intended dashboard from each M9 tree.
    for rel in ("app/local_policy.py","app/main.py","app/report_pdf.py"):
        require((src/rel).is_file(),f"Missing M9 file {src/rel}")
    html="app/frontend/index.html" if local else "dashboard.html"
    extra=[src/html] if local else [src/html,src/"run_central.py"]
    for file in [*(src/"app").rglob("*.py"),*extra]:
        rel=file.relative_to(src)
        if any(p.startswith(".") or p.lower() in ("data","reports","build","dist","tests","__pycache__","backup")
               for p in rel.parts):
            continue
        require(file.resolve().is_relative_to(src.resolve()) and file.is_file(),f"Invalid source {file}")
        if local and rel.as_posix()=="app/services/paths.py": continue
        put(dest/rel,file.read_text(encoding="utf-8-sig"))
    for sub in (["app","app/services","app/diagnostics"] if local else ["app","app/api"]):
        init=dest/sub/"__init__.py"
        if not init.exists(): put(init,"")
    main=dest/"app/main.py"
    code=main.read_text(encoding="utf-8")
    require("from app.local_policy import install" in code,"Expected M9 access policy in "+str(src))
    if local:
        put(dest/"app/services/paths.py",PATHS)
        require("from app.services.paths import REPORTS_DIR" in code,"Local report path code has changed")
        code=code.replace('REPORTS_DIR = BASE_DIR / "reports"','')
        require(not any(line.startswith("REPORTS_DIR =") for line in code.splitlines()),"Unexpected Local report folder override")
        code=code.replace('"0.1.0"',repr(VERSION))
        # Preserve the diagnostic routines. Give hidden subprocesses valid standard input.
        helper=dest/"app/services/process_utils.py"
        options=helper.read_text(encoding="utf-8")
        if '"stdin"' not in options:
            options=options.replace('"startupinfo": startup_info,','"startupinfo": startup_info,\n        "stdin": subprocess.DEVNULL,')
        put(helper,options)
        # Make the backend error available in the isolated test log.
        code=code.replace('    except Exception:\n        raise HTTPException(\n            status_code=500,\n            detail="Unified report generation failed.',
                          '    except Exception:\n        import traceback\n        traceback.print_exc()\n        raise HTTPException(\n            status_code=500,\n            detail="Unified report generation failed.')
    else:
        require("app.state.launch" in code,"Expected M9 Central launch session")
        cfg=dest/"app/config.py"
        put(cfg,cfg.read_text(encoding="utf-8").replace('VERSION = "0.5.0"',f'VERSION = "{VERSION}"'))
        code=code.replace("M9 • Local development server for WITDA Central.","WITDA Central • This PC")
    put(main,code)
    put(dest/"entry.py",COMMON+"\n"+(LOCAL if local else CENTRAL))
    for path in dest.rglob("*.py"):
        compile(path.read_bytes(),str(path),"exec")

def version_info(name):
    desc={"WITDA":"WITDA Local","WITDA-Central":"WITDA Central",SETUP:"WITDA Setup"}[name]
    fields={"FileDescription":desc,"FileVersion":VERSION,"InternalName":name,"OriginalFilename":name+".exe",
            "ProductName":"Workplace IT Diagnostic Assistant","ProductVersion":VERSION}
    entries=",".join(f"StringStruct({k!r},{v!r})" for k,v in fields.items())
    return ("VSVersionInfo(ffi=FixedFileInfo(filevers=(1,0,2,0),prodvers=(1,0,2,0),mask=63,flags=0,"
            "OS=0x40004,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040904B0',["
            +entries+"])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])")

def run(args, folder, env, log, *, timeout=1000, checklog=None):
    print("Running",Path(args[0]).name,"in",folder,file=log,flush=True)
    try:
        p=subprocess.run(args,cwd=folder,env=env,stdin=subprocess.DEVNULL,stdout=log,
                         stderr=subprocess.STDOUT,timeout=timeout)
    finally:
        if checklog and checklog.exists():
            text=checklog.read_text(encoding="utf-8",errors="replace")
            print(text,file=log,flush=True)
            for line in text.splitlines():
                if line.startswith(("PASS ","RUN ")):print("  "+line,flush=True)
    require(p.returncode==0,f"{Path(args[0]).name} exited with code {p.returncode}. See the build log.")
    if checklog and args[-1]!="--verify":
        require(checklog.exists() and ("VERIFIED "+str(args[-1])) in checklog.read_text(encoding="utf-8",errors="replace"),
                "Missing verification result for "+str(args[-1]))

def freeze(python, folder, name, env, log):
    put(folder/"version.txt",version_info(name))
    args=[python,"-m","PyInstaller","--noconfirm","--noupx","--name",name,
          "--icon",str(folder.parent/"logo.png"),"--version-file","version.txt",
          "--console" if name=="WITDA-Central" else "--windowed"]
    if name==SETUP:
        args+=["--onefile","--add-data","applications.bin:."]
    else:
        args+=["--onedir","--collect-submodules","uvicorn","--collect-all","reportlab",
               "--hidden-import","uvicorn.loops.asyncio","--hidden-import","uvicorn.protocols.http.h11_impl",
               "--hidden-import","uvicorn.lifespan.on","--exclude-module","pytest"]
        if name=="WITDA":
            args+=["--add-data","app/frontend/index.html:app/frontend",
                   "--hidden-import","webview.platforms.winforms","--hidden-import","webview.platforms.edgechromium",
                   "--collect-all","pythonnet","--collect-all","clr_loader",
                   "--collect-data","webview","--collect-binaries","webview"]
        else:
            args+=["--add-data","dashboard.html:."]
    run([*args,"entry.py"],folder,env,log)
    dist=folder/"dist"
    output=dist/(name+".exe") if name==SETUP else dist/name
    require(output.exists(),"PyInstaller output missing for "+name)
    return output

def package(folder, local, central):
    folder.mkdir()
    payload=folder/"applications.bin"
    with zipfile.ZipFile(payload,"w",compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("Guide.txt",GUIDE)
        for label,dist in (("Local",local),("Central",central)):
            for file in sorted(dist.rglob("*")):
                if not file.is_file():continue
                rel=file.relative_to(dist)
                require(not file.is_symlink() and not any(p.lower() in ("reports",".env",".git","local_device_id.txt") for p in rel.parts)
                        and file.suffix.lower() not in (".db",".sqlite",".sqlite3",".log"),
                        "Unexpected file in release: "+str(rel))
                archive.write(file,label+"/"+rel.as_posix())
    put(folder/"entry.py",INSTALLER.replace("@SHA256@",digest(payload)))

def build(root, out, log, python_override=None):
    local=root/"WITDA"
    central=root/"WITDA-Central/WITDA_Central_M8_Combined"
    if not (central/"app/sync.py").is_file():
        central=root/"WITDA-Central-M8"
    if (root/"local/app/main.py").is_file() and (root/"central/app/sync.py").is_file():
        local,central=root/"local",root/"central"
    python=Path(python_override).resolve() if python_override else local/".venv/Scripts/python.exe"
    require(python.exists(),"Missing "+str(python))
    print("Local:",local,"\nCentral:",central,flush=True)
    with tempfile.TemporaryDirectory(prefix="W10-",ignore_cleanup_errors=True) as tmp:
        work=Path(tmp)
        env=os.environ.copy()
        for key in list(env):
            if key.upper().startswith(("WITDA_","PYINSTALLER_","_PYI_")) or key.upper() in ("PYTHONPATH","PYTHONHOME","VIRTUAL_ENV"):
                env.pop(key)
        env.update(PYTHONUTF8="1",PYTHONNOUSERSITE="1",PYINSTALLER_CONFIG_DIR=str(work/"cache"))
        print("[1/6] Checking the build environment and staging M9 source",flush=True)
        run([python,"-c","import sys,struct,PyInstaller,fastapi,uvicorn,psutil,reportlab,PIL,webview,pythonnet,clr_loader;"
             "assert sys.version_info[:2]==(3,14) and struct.calcsize('P')==8, 'Use 64-bit Python 3.14';"
             "print(sys.version,PyInstaller.__version__)"],work,env,log)
        (work/"logo.png").write_bytes(base64.b64decode(LOGO))
        stage(local,work/"L",True)
        stage(central,work/"C",False)
        print("[2/6] Building WITDA Local",flush=True)
        ld=freeze(python,work/"L","WITDA",env,log)
        print("[3/6] Building WITDA Central",flush=True)
        cd=freeze(python,work/"C","WITDA-Central",env,log)
        print("[4/6] Building and checking Setup extraction",flush=True)
        package(work/"S",ld,cd)
        exe=freeze(python,work/"S",SETUP,env,log)
        dest=work/"Installation Test"
        checks=work/"verification"
        checks.mkdir()
        env.update(WITDA_VERIFY_DEST=str(dest),WITDA_VERIFY_LOG=str(checks/"setup.log"),WITDA_TEST_ROOT=str(checks))
        run([exe,"--verify"],work,env,log,timeout=300,checklog=checks/"setup.log")
        require((dest/"Guide.txt").is_file(),"Installer extraction failed")
        print("[5/6] Running four real scans and a restart. Let both windows close automatically.",flush=True)
        for mode,timeout in (("scan-test",760),("restart-test",150),("sync-test",150)):
            if mode=="sync-test":
                print("[6/6] Testing Central session, automatic sync and PDF downloads",flush=True)
                program=dest/"Central/WITDA-Central.exe"
            else:
                program=dest/"Local/WITDA.exe"
            run([program,"--"+mode],program.parent,env,log,timeout=timeout,checklog=checks/(mode+".log"))
        final=out/exe.name
        temp=final.with_suffix(".partial")
        shutil.copyfile(exe,temp)
        checksum=digest(exe)
        require(digest(temp)==checksum,"Setup copy verification failed")
        put(out/"SHA256.txt",checksum+"  "+final.name+"\n")
        temp.rename(final)
        return final

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument("--python",type=Path,help="Existing Python 3.14 x64 venv executable")
    args=parser.parse_args()
    if os.name!="nt":
        print("Run this release builder on Windows x64.")
        return 1
    root=args.root.resolve()
    out=root/"WITDA-Releases"/datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    logpath=out/"build.log"
    print("Log:",logpath,flush=True)
    try:
        with logpath.open("w",encoding="utf-8") as log:
            final=build(root,out,log,args.python)
    except Exception as exc:
        with logpath.open("a",encoding="utf-8") as log:
            traceback.print_exc(file=log)
        print("FAIL ",exc)
        lines=logpath.read_text(encoding="utf-8",errors="replace").splitlines()
        reasons=[s for s in lines if ("Error:" in s or "ERROR:" in s) and "exited with code" not in s]
        if reasons:print("Detail:",reasons[-1][:220])
        print("Log:",logpath)
        return 1
    print("PASS  Both packaged apps passed. Setup is ready.")
    print("Setup:",final)
    print("Double-click Setup to install for your Windows account.")
    return 0

if __name__=="__main__":
    sys.exit(main())
