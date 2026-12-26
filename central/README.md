# WITDA Central • Combined M8.2–M8.4

Stop any running Central server with Ctrl+C. Extract this ZIP into a new folder, for example E:\WITDA-Central-M8. Double-click Start-Central.bat. Keep its terminal open while using Central. The launcher creates a private Python 3.14 environment, installs dependencies if needed, runs tests in temporary folders and opens http://127.0.0.1:8100/dashboard. First setup needs Internet access for pip. The dashboard itself works offline.

## What starts automatically

- On first use, Central copies the SQLite database and any saved installation ID from E:\WITDA-Central-M82\data, otherwise E:\WITDA-Central\data. If neither exists, a new database starts empty. Later launches use the combined folder's own data directory.
- This PC registers using a generated UUID, hostname and OS version. Keep data/local_device_id.txt with its database. Do not copy this ID to another machine.
- Every ten seconds Central checks E:\WITDA\reports\unified for saved WITDA JSON files. It assigns reports in this local folder to this installation. Use only this PC's reports there. The first scan imports previously saved reports. Future scans add new report IDs, including missed reports after a restart. Changes to an imported ID and deletions do not propagate. Files over 16 MiB or invalid files are skipped. No diagnostic is run by Central.
- The dashboard refreshes every five seconds. View a report, rename a device or disable registration and sync for its ID. Re-enable to resume. Last check-in is a timestamp, not proof of network availability.
- Ctrl+C stops Central. Closing only the browser leaves it running. WITDA Local stays independent.

## Privacy and troubleshooting

Local development only. Central stores full reports including diagnostic and network details in its SQLite database. No reports are sent over the internet. Local programs and users can access the unauthenticated loopback API. Do not expose it on a network. Protect the data directory and any backups.

If the dashboard is empty, check the folder displayed at the top. The optional WITDA_LOCAL_REPORTS environment variable selects a different unified folder. WITDA_CENTRAL_PORT changes the loopback port. WITDA_CENTRAL_DATA_DIR overrides the data directory and disables first-run import. Use defaults for automatic migration. Stop older Central instances if port 8100 is occupied.

For rollback, stop this launcher and run your previous Central folder. New Central records remain in this combined folder. Original reports and previous installations are left untouched.
