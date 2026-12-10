# AI decision log

## Planning session `01a25fe7-e79a-7b52-af12-2f2a53878726`

### Round 1

The candidate accepted both proposals. Planning commit `a94ffcc`.

| Decision | Rationale | Evidence |
| --- | --- | --- |
| Use Flask, SQLite and React. | Flask and SQLite are available locally. A single database transaction can keep the issuance result, certificates and audit events consistent on retry. | The environment check reported Flask 3.1.3 and Python's SQLite 3.54.0. Application startup and concurrent retries still require runtime verification. |
| Skip previously certified learners even after revocation. | Running course-wide issuance again should preserve an administrator's explicit revocation. | [Decision record](../docs/adr/0001-preserve-revocation-on-bulk-issue.md). Planned check: revoke, issue again with a fresh key, and confirm a skipped outcome, the original revoked certificate and unchanged audit counts. |

### Round 2

The candidate accepted both proposals. Planning commit `c2c232b`.

| Decision | Rationale | Planned verification |
| --- | --- | --- |
| Reuse the idempotency key after a timeout. Generate a fresh key for a new bulk issuance after the result is known. | A lost response can occur after commit. Retrying must recover the original per-learner outcomes even if eligibility has changed since then. | A2 and A3: retry after discarding the first response, submit concurrently with the same key, and reuse the key with a changed payload. Check response identity, conflict handling and certificate and audit counts. |
| For issue-date sorting, order by tenant-local calendar date in the selected direction, then by unique serial number ascending in either direction. Use the same order for the list and CSV. | This keeps same-day rows in a predictable order across pages and exports. | A5 and A6: check Sydney and Perth dates at the specified UTC instant, then compare expected same-day serial order across a page boundary and two exports of the generated dataset. |

### Round 3

The candidate accepted both proposals. Planning commit `2cabded`.

| Decision | Rationale | Planned verification |
| --- | --- | --- |
| Continue bulk issuance after a recoverable learner-specific failure. Undo that learner's certificate and audit changes together and return a failed outcome. If the whole operation cannot commit, report a retryable operation error. | One bad record should not block eligible peers. Only committed issuances can count as successes. | A2 and A4: in a test database, force one learner's audit insert to fail. Check that learner has neither a new certificate nor an issuance event, that later eligible learners receive both, and that replay returns the same outcomes. |
| Allow switching actors while a request is in flight. Clear the previous actor's visible data and operation feedback immediately. Apply responses only to the actor view that requested them. | A late response from Alice must not reveal East data in Bob's view. Work already submitted still belongs to its original actor. | A1 UI check: delay Alice's response, switch to Bob, release the response and verify only West data and feedback appear. Check actor scoping independently at the API. |

### Round 4

The candidate accepted both proposals. Planning commit `c901665`.

| Decision | Rationale | Planned verification |
| --- | --- | --- |
| Download all matching rows for the current actor, search and sort, across all pages. Stream CSV batches from a dedicated read connection. | A direct download keeps export in the list workflow and avoids building a job queue. | A6: generate 100,000 East certificates in a separate dataset. Time two exports, compare both against expected matching rows and order, and finish a list request on another connection during the first download. |
| Exercise the small issuance-to-export workflow first, then run the large export early. Reserve time for startup, README, AI evidence, independent writing and packaging. | Early measurement leaves time to fix slow exports or blocked list requests. Tenant isolation, duplicate issuance and audit correctness take priority when fixing defects. | Target 20:55 Asia/Shanghai for startup and evidence review, and about 21:01 for handoff. The first recorded assessment request was at 20:16:46. Record actual timings, results and unfinished work when known. |

### Specification review

The candidate kept this chat for specification work and selected a local repository document after the public issue tracker was identified. The [specification](../docs/certificate-admin-spec.md) records additional design risks and proposed checks for A1–A7. These checks have not been run. Specification commit subject `docs: specify certificate workflows and acceptance checks`.

## Implementation and verification

Implementation session `01a25ff1-2a1a-75d0-86de-7b0b4f6bbce3` implemented the decisions above. The design session was `01a25fe7-e79a-7b52-af12-2f2a53878726`. The [session index](session-index.csv) resolves each ID to its chronological activity.

| Decision | What happened | Verification and commit |
| --- | --- | --- |
| Accepted the Flask, SQLite and React design, with one transaction for certificates, audit and the stored response. | A write transaction checks the original payload under a tenant/actor/key constraint. A learner savepoint isolates a recoverable audit failure. | A2, A3 and A4 in the [HTTP log](../docs/verification/http.txt). Initial implementation `a349b6f`, browser `04655df`, regression checks `fdf085e`. |
| Corrected the implementation of seeded identity. | The initial backend used a Python dictionary for the runtime actor lookup. On review against the seeded-admin requirement, tenants, time zones and administrator bindings were persisted in SQLite. Requests now obtain their scope from that binding. | A1 in the [HTTP log](../docs/verification/http.txt), plus the alternate actor and delayed request in the [Chrome log](../docs/verification/chrome.txt). Correction `fdf085e`. |
| Preserved revocation and explicitly recovered an unknown issuance outcome. | A fresh course-wide operation skips revoked certificates. The browser retains the original key after response loss. The test let the server commit before discarding the first response. | A2/A7 in the [HTTP log](../docs/verification/http.txt) and [browser log](../docs/verification/chrome.txt). Decisions `a94ffcc`, `c2c232b`; verification `fdf085e`, `3ba207a`. |
| Selected a direct streamed CSV and stable local-day ordering. | One ordered read cursor yields 512-row batches. Equal values use serial ascending. This kept downloads in the existing list workflow and avoided a background job service. | A5 and A6 in the [HTTP log](../docs/verification/http.txt) and [export measurements](../docs/verification/growth.txt). Design `c2c232b`, `c901665`; implementation `a349b6f`; evidence `3ba207a`. |
| Kept the specification local after the user declined publication to the public issue tracker. | The accepted document was committed locally and the implementation continued in a separate session. | Design session's recorded destination selection, [specification](../docs/certificate-admin-spec.md), commit `3629241`. |

### Requested ORM and TypeScript refactor

The candidate requested a maintainability refactor in implementation session `01a25ff1-2a1a-75d0-86de-7b0b4f6bbce3`. Commit `ee094d0` maps the existing database tables with SQLAlchemy 2 and replaces the hand-assembled React element tree with typed TSX components, npm and Vite. The API retains the same actor and transaction boundaries. The independent SQLite assertions continue to inspect the stored effects directly. The startup tradeoff is a Node/npm build step and a Python virtual environment. The [HTTP](../docs/verification/http.txt), [Chrome](../docs/verification/chrome.txt) and [100,000-row export](../docs/verification/growth.txt) checks exercise the refactored application.
