# Testing and release verification

## Recorded results
- Development regression run: 78 Local + 15 Central tests passed (93 total).
- Developer-supplied v1.0.2 Windows build log: four real diagnostic scans; PDF and JSON bridge export for each module and History with test destinations; report persistence after restart; Central launcher session, device/report IDs and all four PDF downloads passed.
- These are test-run results, not an uptime, accuracy or supported-hardware guarantee.

## Developer tests
Run each suite separately so both packages named `app` are resolved correctly.

```powershell
Push-Location local
.\.venv\Scripts\python.exe -m pytest -q
Pop-Location
Push-Location central
..\local\.venv\Scripts\python.exe -m pytest -q
Pop-Location
```

## Manual acceptance checklist
- [ ] Verify installer SHA-256 against release checksum.
- [ ] Test per-user installation on more than one approved Windows PC.
- [ ] Open the **1.0.2** shortcuts; test Local and Central.
- [ ] Run all four modules, including an unavailable-check scenario.
- [ ] Export PDF and JSON using the real native Save As dialog; cancel a dialog and try again.
- [ ] Validate destination permissions, report readability, history preservation and restart.
- [ ] Observe Central same-PC sync; check that reopening a report does not create a duplicate.
- [ ] Record Windows edition/build, hardware class, elapsed scan times and reproducible issues, without sensitive device data.
