# User guide

## Typical support ticket
1. Confirm the user's consent and note the reported symptom.
2. Select the relevant diagnostic module. Wait for completion; do not interpret partial observations as confirmed faults.
3. Read the finding, supporting measurement and recommendation. If a check is unavailable, gather evidence separately.
4. Open History and export PDF for a human-readable ticket attachment or JSON for structured review. Review sensitive identifiers before sharing.
5. Perform approved troubleshooting using your organization's procedures; run a fresh scan if comparison is needed.

## Common troubleshooting
| Symptom | Action |
|---|---|
| Local does not launch | Check that WebView2 is installed; close stale instances; review the local desktop log. |
| Export dialog missing | Launch the versioned desktop shortcut (not the old EXE). Verify that a completed report exists; in a browser check Downloads. |
| Save fails | Select a writable folder outside the internal report store; confirm extension and available space. |
| Central shows no reports | Ensure Local has saved snapshots, both installed apps use the same account, and Central is running. Refresh after the sync cycle. |
| Central session expired | Close the old Central instance and launch again. |
| Checks unavailable | Check permissions, OS support or command timeout. Avoid treating unavailable as failure. |

The Setup preserves old installations and separates development and installed report paths. Do not move or overwrite real report files without backup. Follow local IT policies for software distribution and retention.
