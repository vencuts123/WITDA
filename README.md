# WITDA
Workplace IT Diagnostic Assistant for Windows. Local runs PC, network, Windows storage and printer diagnostics. Central monitors the same computer's saved reports using SQLite and a loopback dashboard.

## Local
From the local folder in PowerShell run

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe run_witda.py
```

Install the Microsoft Edge WebView2 runtime if unavailable. A completed dashboard scan writes a JSON snapshot to reports/unified and a PDF summary to reports/pdf with the same UUID. Download PDF in History also works for older unified reports. If the PDF cannot be written, the JSON stays available. The clipboard summary excludes raw data but can contain device names and network details. Review it before sharing. Storage, network and printer checks may be incomplete when Windows providers or devices are unavailable.

## Central
From the central folder in a second PowerShell terminal run

```powershell
$env:WITDA_LOCAL_REPORTS = Join-Path (Resolve-Path ..\local).Path 'reports\unified'
$env:WITDA_CENTRAL_DATA_DIR = Join-Path (Get-Location).Path 'data'
.\Start-Central.bat
```

Central checks for saved files every ten seconds and renders PDFs from stored snapshots. Keep the server local. The API is unauthenticated. Stop with Ctrl+C. Do not commit reports, SQLite data, device IDs or credentials.

## Scope
This source snapshot combines the audited diagnostics, updated dashboards and report tools. The clean-checkout device information helper, path configuration and Local launcher are replacements for files absent from the supplied source audit. Existing Windows installations retain their own versions. Windows UI verification, release hardening and EXE distribution remain pending.
