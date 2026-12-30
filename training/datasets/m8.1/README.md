# ZYRQUEN M8.1 — Primary-source research intake

- Baseline: M8.0, 4,500 cumulative verified tasks (unchanged).
- New primary-source facts checked against publisher pages: 13.
- Distinct authoritative documents: 5 (3 IETF RFCs, 1 NIST publication, 1 W3C Group Note).
- Origin accounting: `SOURCE_FACT=13`, `DERIVED_EXAMPLE=0`, `SYNTHETIC_TASK=0`.
- Exact source-ID overlap against the M8.0 registry: `0` (GitHub exact-ID search).
- Corpus admission: `PENDING_HISTORICAL_DEDUP`.
- Historical semantic dedup against all immutable baselines: `NOT RUN`; these 13 records are stored separately and are NOT added to the 4,500 cumulative count.
- Model training: `NOT RUN`.
- App/backend/security/tool registry: not modified.
- Baselines M5.2–M8.0: preserved.

## Why these records are separated

The primary publisher facts have been checked against the linked official pages. This confirms the facts and source metadata, but does not establish semantic uniqueness against the full historical task corpus. Therefore this intake is stored separately and is not yet admitted into the cumulative training corpus or any train/validation/unseen-test split.

## Sources

- RFC 9852 — https://www.rfc-editor.org/rfc/rfc9852.html
- RFC 10079 — https://www.rfc-editor.org/info/rfc10079/
- RFC 10027 — https://www.rfc-editor.org/rfc/rfc10027.html
- NIST SP 1800-41 — https://csrc.nist.gov/pubs/sp/1800/41/final
- W3C Web Platform Design Principles (21 December 2026) — https://www.w3.org/TR/2026/NOTE-design-principles-20261221/

## Verification scope

- Primary-source fact check: PASS (13/13 records).
- Required record fields and per-record content SHA-256: PASS (13/13 records).
- Unique task IDs within this intake: PASS.
- Exact source-ID overlap with M8.0 registry: PASS (0 matches).
- Historical semantic dedup: NOT RUN.
- Split assignment and replay selection: NOT RUN.
- Cumulative verified count: remains 4,500 until dedup and split audits pass.
