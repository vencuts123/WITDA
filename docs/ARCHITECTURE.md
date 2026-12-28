# Architecture and technical reference

![Data flow](architecture.png)

## Components
- Local desktop launcher starts a loopback FastAPI/Uvicorn server and opens its UI in pywebview. The packaged launcher uses Edge WebView2. A native bridge is limited to saved report export.
- Local diagnostic functions collect system measurements and emit structured results. Findings and recommendations are rule-based, not AI-generated diagnoses.
- Report service wraps the result in a UUID-based unified schema; JSON is saved atomically and the PDF renderer uses the snapshot rather than rescanning the endpoint. PDF failures leave the saved JSON available.
- Central starts its own loopback service, opens a browser dashboard, and uses a launcher-issued session ticket for authenticated API requests. It imports valid supported JSON from its configured same-PC folder approximately every 10 seconds. SQLite uses report IDs as primary keys. Imported payloads are copies, not live observations.

## Local API reference

| Method | Route | Result |
|---|---|---|
| GET | / | Dashboard |
| GET | /api/health | App health |
| GET | /api/device | Device information |
| GET | /api/pc-health | PC diagnostic |
| GET | /api/network | Network diagnostic |
| GET | /api/windows-storage | Windows and storage diagnostic |
| GET | /api/printer | Printer diagnostic |
| POST | /api/reports/{module_key} | Execute and save a unified report (pc-health, network, windows-storage, printer) |
| GET | /api/reports | Search/filter history |
| GET | /api/reports/{report_id} | Saved report details |
| GET | /api/reports/{report_id}/pdf | PDF from saved snapshot |

Central exposes a health endpoint, device registration/detail/edit/heartbeat routes, and report dashboard/PDF functionality. Use the Central launcher, not a bookmarked session URL. The APIs are intended for this local application flow, not public deployment.

## Installed storage

`%LOCALAPPDATA%\WITDA\reports\unified` (JSON) and `%LOCALAPPDATA%\WITDA\reports\pdf` (PDF); Central database and local identity under `%LOCALAPPDATA%\WITDA\central`. Source launch uses a separate project report folder. Use configured environment variables for Central source paths. Back up data with the apps closed.

## Boundaries

One trusted Windows account on one PC. No remote agent, fleet polling, remote execution, centralized authorization, encrypted-at-rest report store, or cross-machine sync in this version. Never expose the loopback services to a LAN by changing bind addresses alone.
