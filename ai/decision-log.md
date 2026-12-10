# AI decision log

## Planning session `01a25fe7-e79a-7b52-af12-2f2a53878726`

### Round 1

The candidate accepted both proposals. Planning commit `a94ffcc`.

| Decision | Rationale | Evidence |
| --- | --- | --- |
| Use Flask, SQLite and React. | Flask and SQLite are available locally. A single database transaction can keep the issuance result, certificates and audit events consistent on retry. | The environment check reported Flask 3.1.3 and Python's SQLite 3.54.0. Application startup and concurrent retries still require runtime verification. |
| Skip previously certified learners even after revocation. | Running course-wide issuance again should preserve an administrator's explicit revocation. | [Decision record](../docs/adr/0001-preserve-revocation-on-bulk-issue.md). Planned check: revoke, issue again with a fresh key, and confirm a skipped outcome, the original revoked certificate and unchanged audit counts. |

### Round 2

The candidate accepted both proposals. Planning commit subject `docs: record retry and issue date ordering decisions`.

| Decision | Rationale | Planned verification |
| --- | --- | --- |
| Reuse the idempotency key after a timeout. Generate a fresh key for a new bulk issuance after the result is known. | A lost response can occur after commit. Retrying must recover the original per-learner outcomes even if eligibility has changed since then. | A2 and A3: retry after discarding the first response, submit concurrently with the same key, and reuse the key with a changed payload. Check response identity, conflict handling and certificate and audit counts. |
| For issue-date sorting, order by tenant-local calendar date in the selected direction, then by unique serial number ascending in either direction. Use the same order for the list and CSV. | This keeps same-day rows in a predictable order across pages and exports. | A5 and A6: check Sydney and Perth dates at the specified UTC instant, then compare expected same-day serial order across a page boundary and two exports of the generated dataset. |
