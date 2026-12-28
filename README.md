# WITDA | Workplace IT Diagnostic Assistant

**Windows desktop diagnostics and structured troubleshooting evidence for IT support teams.**

![Version 1.0.2](https://img.shields.io/badge/release-v1.0.2-157d6b)
![Platform Windows x64](https://img.shields.io/badge/platform-Windows%20x64-2563eb)
![Python 3.14](https://img.shields.io/badge/Python-3.14-3776ab)
![Architecture Local first](https://img.shields.io/badge/architecture-local--first-334155)

[Download Windows Setup](https://github.com/vencuts123/WITDA/releases/tag/v1.0.2) · [Project documentation (PDF)](docs/WITDA-Project-Documentation.pdf) · [User guide](docs/USER-GUIDE.md) · [Architecture](docs/ARCHITECTURE.md) · [Example report (PDF)](docs/examples/sample-pc-health.pdf)

## About

Desktop support engineers often have to gather evidence from multiple Windows utilities before they can understand a complaint, decide their next step, or hand a ticket to another engineer. WITDA brings four common diagnostic areas into a single local workflow. It displays measured observations, rule-based findings, and suggested next steps; it also saves a repeatable diagnostic record.

The project is designed for IT desktop support, service desk triage, trainees, and technicians. It is **not** a replacement for enterprise endpoint management, remote monitoring, or an engineer's judgment.

![WITDA Local, PC health with example data](docs/screenshots/local-health.png)

*V1.0.2 UI preview using simulated diagnostic data. Values and timings are illustrative, not real endpoint measurements.*

## What WITDA does

| Module | Evidence collected | How it helps |
|---|---|---|
| PC health | CPU and memory sampling, uptime, drive capacity, system information | Initial triage for slow PCs and storage pressure |
| Network | Adapters, IP details, gateway/DNS/ping/HTTPS checks | Narrow down connectivity symptoms; ping failure alone is not proof of an outage |
| Windows & storage | OS information, available space and physical disk health where supported | Identify storage pressure and checks needing further investigation |
| Printer | Devices, status, default printer, print queues, spooler, drivers and ports | Distinguish common printing symptoms and gather context |
| History | Saved report IDs, timestamps, categories, severity, findings and exports | Review previous evidence or attach it to a support ticket |

A successful scan may report **normal**, **warning**, **critical**, or unavailable/unknown observations. Missing permissions or timed-out commands are not evidence of hardware failure. Recommendations are guidance; WITDA does not automatically repair, delete files, or modify Windows settings.

## Local and Central

| | WITDA Local | WITDA Central |
|---|---|---|
| Purpose | Run diagnostics and generate evidence | Organize and review collected evidence |
| Interface | Windows desktop window (pywebview / WebView2); local web dashboard | Browser dashboard launched by Central |
| Storage | UUID-named JSON and PDF snapshots | SQLite database of imported report snapshots |
| V1 scope | This Windows PC | This Windows PC; same-account local sync |
| Remote monitoring | Not supported | Not supported |

![Central report dashboard using sample data](docs/screenshots/central-overview.png)

### How it works

![WITDA Local-to-Central architecture](docs/architecture.png)

1. Select a diagnostic area and run its scan.
2. Local collects Windows and psutil evidence, evaluates diagnostic rules, and displays findings.
3. The backend saves a UUID-based JSON snapshot and attempts a PDF export. History retains saved results across restart.
4. In the Windows desktop UI, the native Save As bridge exports a saved report. The web dashboard uses a browser download.
5. Central imports supported JSON snapshots from the configured local folder approximately every 10 seconds, deduplicating by report ID.
6. Open Central to review report totals, device context, history, and PDF reports. A fresh launcher session is needed if its browser session expires.

## Screenshots

All images below are captures of the V1.0.2 web UI rendered against synthetic fixtures. No real company device data is shown.

| Network | Windows & storage |
|---|---|
| ![Network UI](docs/screenshots/local-network.png) | ![Storage UI](docs/screenshots/local-storage.png) |
| **Printer** | **History** |
| ![Printer UI](docs/screenshots/local-printer.png) | ![History UI](docs/screenshots/local-history.png) |
| **Central devices** | **Central report history** |
| ![Central devices](docs/screenshots/central-devices.png) | ![Central reports](docs/screenshots/central-reports.png) |

[Local overview](docs/screenshots/local-overview.png) · [Central system information](docs/screenshots/central-system.png)

## Install and use

**Requirements:** Windows x64, Microsoft Edge WebView2 Runtime, a trusted user account, and any permissions required by individual Windows checks. Python is not needed on target PCs.

1. Go to [Releases / v1.0.2](https://github.com/vencuts123/WITDA/releases/tag/v1.0.2).
2. Download `WITDA-Setup-1.0.2-x64.exe` and `SHA256.txt`. Compare the checksum before installing:
   ```powershell
   Get-FileHash .\WITDA-Setup-1.0.2-x64.exe -Algorithm SHA256
   Get-Content .\SHA256.txt
   ```
3. Run Setup, close older WITDA sessions, and open **WITDA Local 1.0.2**.
4. Run a diagnostic, examine observations and findings, then export PDF or JSON.
5. Open **WITDA Central 1.0.2** separately. Keep its console running while using the dashboard.

The installer is unsigned; Windows may show a trust warning. Do not bypass organizational controls. Private repository access is required to download its releases; you may distribute the verified installer separately where authorized.

## Technology and source structure

| Layer | Implementation |
|---|---|
| UI | HTML, CSS, JavaScript, compact responsive dashboard |
| Desktop shell | pywebview with Edge WebView2 |
| API | Python 3.14, FastAPI, Uvicorn, Pydantic |
| Diagnostics | psutil, Windows APIs/utilities and bounded PowerShell calls |
| Persistence | JSON, SQLite |
| Reports | ReportLab |
| Packaging and verification | PyInstaller, pytest, packaged smoke checks |

```text
WITDA/
├── local/                 # Diagnostic app, desktop launcher, tests
│   ├── app/diagnostics/   # Four diagnostic modules
│   ├── app/services/      # Report history, export bridge, helpers
│   └── app/frontend/      # Dashboard
├── central/               # Local report synchronization, database, browser UI
├── docs/                  # Documentation, screenshots and examples
├── build_release.py       # Windows packaging and end-to-end verification
├── CHANGELOG.md
├── SECURITY.md
└── README.md
```

### Developer quick start

Clone the repository. On Windows x64 with Python 3.14:

```powershell
py -3.14 -m venv local\.venv
.\local\.venv\Scripts\python.exe -m pip install -r local\requirements.txt -r central\requirements.txt pyinstaller
Push-Location local
.\.venv\Scripts\python.exe run_witda.py
Pop-Location
```

To run Central from source, point its report folder to the cloned Local project:

```powershell
$env:WITDA_LOCAL_REPORTS = (Join-Path (Get-Location) "local\reports\unified")
Push-Location central
..\local\.venv\Scripts\python.exe run_central.py
Pop-Location
```

For a tested Windows installer, run `py -3.14 build_release.py` from the repository root. See [architecture and APIs](docs/ARCHITECTURE.md) and [testing instructions](docs/TESTING.md).

## Verification and project status

The v1.0.2 development regression run recorded 78 Local and 15 Central tests passing. The release build log supplied by the developer confirms real scans of all four modules, export bridge PDF/JSON output using a test save destination, report history, restart persistence and Central synchronization/PDF endpoints. The actual Windows Save As interaction and multi-PC compatibility require manual validation; these results are not a claim of universal compatibility.

## Privacy and limits

- The V1 applications bind to IPv4 loopback; Central is not a network-wide management server.
- Diagnostic snapshots can contain hostnames, IP addresses, printer details and other sensitive information. Review before sharing.
- Reports and SQLite data are stored locally, not encrypted by WITDA. Access relies on the Windows account and filesystem permissions.
- Network checks can contact external test destinations. Use only where permitted.
- Do not commit real reports, logs, database files, device identities, credentials or customer data.

See [security and data handling](SECURITY.md).

## Roadmap

V1 is focused on compact UX, trustworthy observations, reliable exports, and testing on more Windows systems. Potential future work includes authenticated multi-device ingestion and centralized fleet views; neither is a V1 capability or a committed delivery date.

**Developer:** Venkat Raj S ([vencuts123](https://github.com/vencuts123))  
**Project:** Workplace IT Diagnostic Assistant · V1.0.2  
No open-source license is asserted by this documentation. Repository access and distribution remain subject to the owner's permission.
