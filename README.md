# Certificate Admin Console

A local React and TypeScript console for reviewing course certificates in East (Sydney) and West (Perth). A threaded Flask service handles issuance, revocation and CSV downloads through SQLAlchemy against a persistent SQLite database.

## Start

From the repository root on macOS or Linux with Python 3.9+, `venv`, pip, IANA time-zone data, npm and Node 20.19.x or 22.12+, run:

```sh
./start.sh
```

Open **http://127.0.0.1:8080**. The launcher installs pinned Python dependencies in `.venv`, runs `npm ci` with the frontend lockfile, checks strict TypeScript and builds the React application with Vite. Flask serves the resulting HTML shell, JavaScript and CSS from `frontend/dist/`. A first install needs the package registries or populated local caches.

The first launch creates `.data/demo.sqlite`. Each tenant starts with two valid Safety 101 certificates and five Safety 101 enrollments. Two learners are eligible for a new certificate, one is incomplete and two already hold certificates. Each tenant also has a First aid course. Restarting preserves operations, statuses and audits. Use `CERT_DB=/path/to/new.sqlite PORT=8081 ./start.sh` for an independent demo.

## Source layout

Flask's application factory and API blueprint are in [backend/app.py](backend/app.py). The [ORM models](backend/models.py) define keys and constraints, and the [certificate workflows](backend/certificates.py) own issuance, revocation and the shared list/export query. Requests use a short-lived SQLAlchemy session. CSV iteration owns a separate read session for the lifetime of the download.

The React entry point mounts a workspace keyed by actor. [Register](frontend/src/Register.tsx), [IssuePanel](frontend/src/IssuePanel.tsx) and [CertificateDetail](frontend/src/CertificateDetail.tsx) own their respective workflows. [api.ts](frontend/src/api.ts) defines response types, request headers, cancellation and query state. Run `npm --prefix frontend run build` to type-check and rebuild after editing TSX.

## Use the console and API

Choose the administrator in the header. Search by learner or serial, click a column heading to sort, and use **Per page** and **Next** to browse. Click a serial to open its details. **Issue certificates** reports each learner's outcome. **Revoke certificate** asks for confirmation. **Export CSV** downloads every matching row across pages in the current sort order.

API clients send **X-Actor** with `alice@east.test` or `bob@west.test`. The server looks up the actor's tenant in SQLite. Both tenants have a learner named Alex Lee and a course named Safety 101. The local API rejects missing or unknown actors with 401. These demo identities are selectable by anyone with access to the local server.

```sh
base=http://127.0.0.1:8080/api
alice='X-Actor: alice@east.test'
bob='X-Actor: bob@west.test'

curl -sS -H "$alice" "$base/courses"
curl -sS -H "$bob" "$base/certificates?q=Alex&sort=date&direction=desc&page=1&size=10"
curl -sS -H "$alice" "$base/certificates/EAST-0100"
curl -sS -H "$alice" -H 'Idempotency-Key: example-1' -H 'Content-Type: application/json' \
  -d '{"course_id":"east-safety"}' "$base/issue"
curl -sS -X POST -H "$alice" "$base/certificates/EAST-0100/revoke"
curl -sS -H "$alice" "$base/export?q=Alex&sort=learner&direction=asc"
```

The list and export accept a literal substring `q`, `sort=learner|serial|date` and `direction=asc|desc`. The list also accepts a 1-based `page` and `size` from 1 to 100. Issue date sorting compares the tenant-local calendar day. Ties use serial ascending in either direction. A retry with the same actor, key and payload returns the original operation ID and all original outcomes. A fresh key represents a new operation. A revoked certificate remains in the register and prevents reissuance.

## Reproduce A1–A7

The Python checks start their own real HTTP servers. The small-data suite creates temporary databases, fires independent requests, and checks committed records through separate SQLite connections. Use the virtual environment created by the startup command.

```sh
.venv/bin/python tests/acceptance.py
.venv/bin/python scripts/generate.py .data/growth.sqlite
.venv/bin/python tests/growth.py .data/growth.sqlite
```

The generator creates **100,000 East certificates plus two West controls**. It requires a new output filename and rejects the quick-start database path. An existing growth fixture can be reused for the read-only benchmark. To explore it in the console, run `CERT_DB=.data/growth.sqlite PORT=8081 ./start.sh`.

| Scenario | Reproduction and observed result |
| --- | --- |
| A1 · Tenant isolation | As Bob, search Alex, export an East serial, open East details and post to the East course. The list returned West Alex, the East CSV contained only the header, and the cross-tenant operations returned 404. Certificate, audit and operation counts stayed at 4, 4 and 0. Chrome also switched to Bob during a delayed Alice request. |
| A2 · Retry safety | The small-data suite races two first submissions of the same key, then replays it. Both eligible learners received one certificate and one issuance event each. All callers got the same operation and outcomes. Different keys competing on a fresh course produced two operations and only two issuances. A browser double-click sent one initial request. Losing its response and retrying reused the key. |
| A3 · Key misuse | Repeat the example issue request with the same key and change the course to `east-first-aid`, or add a JSON field. Both returned 409. The original response replayed unchanged. Simultaneous requests for different accessible courses under one fresh key had one winner. |
| A4 · Learner outcomes | On fresh East Safety 101, Dana and Rui were issued, Jo was skipped as incomplete, and Alex and Morgan were skipped as already issued. A test-only SQLite trigger rejected Dana's audit insert. Dana's certificate rolled back, Rui still received a certificate and one audit event, and replay preserved Dana's failed outcome. |
| A5 · Local dates | Open `EAST-0100` as Alice and `WEST-0100` as Bob. For the same UTC instant the UI and API showed **2026-01-11 00:30** and **2026-01-10 21:30**. CSV contained the corresponding dates. Both sort directions were checked across distinct days and across one-row pages with same-day ties. |
| A6 · Export growth | Run the generator and growth check above. Each CSV was parsed and compared, row by row and field by field, with an expected sequence derived from the generation rule. The first download in each pair overlapped a completed list request inside the server. Measurements are below. |
| A7 · Revocation audit | In details, cancel once, then confirm. The browser check observed zero revoke events after cancel and one after confirmation and reload. Repeated HTTP revocation and two concurrent revokes on another certificate preserved one issuance and one revocation event per certificate. Bulk issuing again skipped revoked learners. |

### Export measurements

Wall times cover request start through the last response byte. CSV parsing and comparison took place afterward. The first download in each pair includes the concurrent list request. The overlap check records the WSGI response iterator's lifetime at the server.

| East filter and sort | Rows per download | First download | Second download | First list completed / export iterator finished |
| --- | ---: | ---: | ---: | ---: |
| Name contains Alex, learner descending | 90,000 | 0.5445 s | 0.3903 s | 0.3173 s / 0.5436 s |
| Serial contains E-, local date descending | 100,000 | 0.5742 s | 0.4184 s | 0.3239 s / 0.5739 s |

The 100,000-row pair produced identical 4,600,052-byte files. Results were measured on macOS arm64, Python 3.9.6, SQLite 3.54.0 with Flask 3.1.3 and SQLAlchemy 2.0.45. Full hashes and timings are in the [growth log](docs/verification/growth.txt). See the [HTTP and database results](docs/verification/http.txt) and [Chrome activity log](docs/verification/chrome.txt).

### Browser verification

The optional suite starts a local server with fresh disk data, drives Chromium and checks downloaded CSV contents and SQLite audit counts. From the root, with Node and npm installed:

```sh
npm install --prefix tests --no-package-lock
(cd tests && npx playwright install chromium)
PYTHON=.venv/bin/python node tests/ui.cjs
```

Set `CHROME_BIN` to an existing Chrome executable to use it instead of installing Chromium. The measured run used Playwright 1.57.0 and Chrome 158.0.8127.108. It exercised loading, empty and error states, list retry, both tenant views, cross-page export, the issuance and revocation workflows, and a 390-pixel viewport.

## Verification limits and handoff

A clean local clone started with two East certificates, served all frontend assets, issued two certificates and reopened with four. Replaying the same key after restart returned the original operation. The one-command startup installs both Python and npm dependencies and builds the production bundle. The upgrade check runs the pre-refactor version first, issues and revokes, then starts the ORM version against that same SQLite file. The original issuance result, revoked status and single revocation event survived. See the [startup and upgrade log](docs/verification/startup.txt).

SQLite serializes writers. The benchmark covered concurrent reads and downloads on one machine. Peak memory, sustained write contention and other browsers were not measured. The server streams 512-row batches, and the browser holds the completed download as a Blob before saving. The data generator and the small-data checks use separate files from the quick-start demo.

The [assessment brief](docs/assessment-en.pdf), [accepted specification](docs/certificate-admin-spec.md), [session index](ai/session-index.csv), [decision log](ai/decision-log.md) and [AI evidence declaration](ai/completeness.md) accompany the application. The candidate owns the independent written component, declaration and final submission. Application and evidence commits are local.
