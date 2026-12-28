# WITDA • Windows operations guide

## Start and stop
Run Local with the existing desktop shortcut, or from E:\WITDA run `.\.venv\Scripts\python.exe run_witda.py`. For Central use `Start-Central.bat` in E:\WITDA-Central\WITDA_Central_M8_Combined. Wait for the tests to finish. Keep the Central terminal open. Close Local normally and use Ctrl+C to stop Central.

## Reports
Use a Run button once. Each successful dashboard run saves a JSON snapshot in reports\unified and attempts a matching PDF in reports\pdf. A warning or critical result can be a successful scan. Download PDF from History to regenerate a missing PDF. Review names, addresses and operational details before sharing a PDF, JSON or clipboard summary. Local filters cover the newest 200 reports. Counts cover all readable unified reports.

## Access
Use the Central tab opened by the launcher. A single-use ticket is exchanged for a per-process access key. Reloading that tab keeps access. Opening an ordinary dashboard bookmark does not grant access. Restart Central if the tab is lost. Avoid sharing the startup URL, browser session or developer console. Central health remains available at http://127.0.0.1:8100/api/health. API clients need a valid bearer key for report and device routes. The old M8 UI verifier cannot test the new session flow.

Both servers are for use by one trusted Windows user on this PC. Keep them on IPv4 loopback. Browser origin and host checks do not prevent a local process from using the Local API. Central registration IDs are identifiers. This release provides no Windows account separation, remote access or encryption at rest. Keep Windows access to these folders restricted to trusted users. No data is published by the M9 updater.

## Synchronization and performance
While Central runs, it checks reports\unified every 10 seconds and refreshes the active tab every 5 seconds. Only this PC's own reports belong in the folder. JSON is authoritative. Central retains the first copy of each report ID. Removal or editing of the local file does not remove or change its Central copy. Fresh summaries are cached in memory using file metadata. Restart Local to force a full refresh.

If a report is missing, compare the folder shown in Central System info with the Local folder. Check whether the PC is enabled under Devices. A valid report is a regular UTF-8 JSON file up to 16 MiB with a matching UUID filename, timestamp, supported category and diagnostic data. Keep damaged files for investigation. Skipped counts are shown when files are unusable.

## Backup and restore
Stop both services first. Back up Local's reports folder and Central's complete data folder, including the SQLite file and local_device_id.txt, together in private storage. Restore them to the same locations on the same PC while stopped. Reopen the dashboard and confirm the previous counts. The updater's source backup does not back up these records.

## Update recovery
Close both apps. Run `py -3.14 E:\WITDA_M9.py --restore` to restore files changed by this update. Keep .witda-m9-backup in both project folders. If there is a version mismatch, preserve your edits and record the exact message. Source rollback leaves user reports and data intact. M9 creates only a non-destructive SQLite index when Central starts. Do not publish data, reports, session keys, .venv or backup directories to GitHub.
