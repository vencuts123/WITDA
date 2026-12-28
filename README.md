# WITDA V1 · 1.0.2
Workplace IT Diagnostic Assistant — Windows x64

## Editions
- **Local:** on-demand PC health, network, Windows/storage and printer diagnostics. Saves reports as JSON/PDF and lets you view/export History. Desktop export opens native Save As; the browser retains downloads.
- **Central:** single-PC browser dashboard, imports Local reports into SQLite and aggregates findings, device history and reports. No remote scanning, agent registration or fleet monitoring in V1.

## Build and test
Use Windows x64, Python 3.14, Microsoft Edge WebView2 Runtime. An existing WITDA venv with PyInstaller and the project dependencies can be reused.

```powershell
py -3.14 -m venv local\.venv
.\local\.venv\Scripts\python.exe -m pip install -r local\requirements.txt -r central\requirements.txt pyinstaller
py -3.14 build_release.py
```

Or use `--python E:\WITDA\.venv\Scripts\python.exe` to reuse the original environment. Build includes four live diagnostic scans, native bridge exports from all modules and History (test dialog supplies a destination), restart persistence and Central sync verification. It produces Setup and SHA256.txt only if checks pass. Real native dialog selection and cancellation still need a manual Windows test. The two versioned desktop shortcuts preserve the old installation; close old applications first. Installed history uses %LOCALAPPDATA%\WITDA and is preserved. Source history is separate.

## Other Windows PCs
Download the verified Setup and SHA256.txt from Releases, verify SHA-256, install using the current account and open the 1.0.2 shortcuts. No Python required on those PCs. WebView2 is required; company approval may be needed. The installer is not code-signed. Test fresh installation, four scans, PDF/JSON export to Downloads, cancelling Save As, restarting and Central sync. Never share sensitive report contents without review.

## Data and privacy
Both edition servers bind to 127.0.0.1. Central syncs this PC only. Diagnostics may perform network connectivity checks. Do not commit reports, logs, device IDs, SQLite databases, secrets or venvs. The source snapshot deliberately excludes them.
