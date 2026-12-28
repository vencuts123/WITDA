# Security and responsible data handling

Use WITDA only on authorized Windows systems. The V1 trust boundary is a single trusted user account on one PC, not a hardened enterprise service. Loopback binding, browser request constraints and Central's local session help reduce unintended access; they are not a guarantee against other processes running as the same user.

- Reports and the Central database may contain sensitive system identifiers; do not publish real snapshots or logs.
- Keep OS, Python dependencies and WebView2 patched. The Setup is unsigned; verify the release checksum and follow organizational policy.
- Do not expose the application ports to other machines.
- Back up reports and database files with applications stopped; follow the organization's retention and deletion procedures.
- Report potential vulnerabilities privately to the repository owner through an agreed secure channel. Do not post tokens, exploit details or customer information in public issues.

This project makes no compliance, audit certification or enterprise security claim.
