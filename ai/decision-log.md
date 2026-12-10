# AI decision log

## Planning session `01a25fe7-e79a-7b52-af12-2f2a53878726`

Both decisions were proposed in the first discussion round and accepted together by the candidate. The planning commit is identifiable by its subject `docs: record stack and revocation decisions`.

| Decision | Rationale | Evidence |
| --- | --- | --- |
| Use Flask, SQLite and React. | Flask and SQLite are available locally. A single database transaction can keep the issuance result, certificates and audit events consistent on retry. | The environment check reported Flask 3.1.3 and Python's SQLite 3.54.0. Application startup and concurrent retries still require runtime verification. |
| Skip previously certified learners even after revocation. | Running course-wide issuance again should preserve an administrator's explicit revocation. | [Decision record](../docs/adr/0001-preserve-revocation-on-bulk-issue.md). Planned check: revoke, issue again with a fresh key, and confirm a skipped outcome, the original revoked certificate and unchanged audit counts. |
