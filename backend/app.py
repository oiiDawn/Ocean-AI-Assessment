"""Serve the tenant-scoped certificate console, mutations and streamed CSV."""
import csv
import io
import json
import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from flask import Flask, Response, abort, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .db import DEMO_DB, connect, initialize, issue, local_time, now

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
app = Flask(__name__, static_folder=str(FRONTEND), static_url_path="/assets")
app.config["DATABASE"] = os.environ.get("CERT_DB", DEMO_DB)

SELECT_ROWS = """SELECT c.serial,c.issued_at,c.issue_date,c.status,l.name learner,k.title course
 FROM certificates c JOIN learners l ON (l.tenant,l.id)=(c.tenant,c.learner)
 JOIN courses k ON (k.tenant,k.id)=(c.tenant,c.course)"""
SORT = {"learner": "l.name COLLATE NOCASE", "serial": "c.serial", "date": "c.issue_date"}


@app.before_request
def identify():
    if request.path.startswith("/api/"):
        g.actor = request.headers.get("X-Actor")
        g.db = connect(app.config["DATABASE"])
        identity = g.db.execute("""SELECT a.tenant,t.zone FROM admins a
          JOIN tenants t ON t.id=a.tenant WHERE a.email=?""", (g.actor,)).fetchone()
        if identity is None:
            abort(401, "Choose a known administrator")
        g.tenant, g.zone = identity


@app.teardown_request
def close_request_db(error):
    if "db" in g:
        g.db.close()


@app.errorhandler(HTTPException)
def http_error(error):
    return jsonify(error=error.description), error.code


@app.errorhandler(sqlite3.OperationalError)
def unavailable(error):
    app.logger.exception("Database operation failed")
    return jsonify(error="Database unavailable. Retry this operation."), 503


@app.get("/")
def console():
    return send_from_directory(FRONTEND, "index.html")


@app.get("/api/courses")
def courses():
    rows = g.db.execute("SELECT id,title FROM courses WHERE tenant=? ORDER BY title DESC,id", (g.tenant,))
    return jsonify(courses=[dict(row) for row in rows], timezone=g.zone)


def selection():
    term = request.args.get("q", "").strip()
    sort = SORT.get(request.args.get("sort", "date"))
    direction = request.args.get("direction", "desc").lower()
    if not sort or direction not in ("asc", "desc"):
        abort(400, "Unsupported sort or direction")
    where = " WHERE c.tenant=?"
    params = [g.tenant]
    if term:
        where += " AND (instr(lower(l.name),lower(?))>0 OR instr(lower(c.serial),lower(?))>0)"
        params.extend([term, term])
    return where, params, f" ORDER BY {sort} {direction},c.serial ASC"


def present(row):
    return {**dict(row), "local_time": local_time(row["issued_at"], g.zone).strftime("%Y-%m-%d %H:%M")}


@app.get("/api/certificates")
def certificates():
    where, params, order = selection()
    try:
        page = int(request.args.get("page", 1))
        size = int(request.args.get("size", 10))
    except ValueError:
        abort(400, "Invalid pagination")
    if not 1 <= page <= 2147483647 or not 1 <= size <= 100:
        abort(400, "Invalid pagination")
    with g.db as db:
        db.execute("BEGIN")
        total = db.execute("SELECT count(*) FROM (" + SELECT_ROWS + where + ")", params).fetchone()[0]
        rows = db.execute(SELECT_ROWS + where + order + " LIMIT ? OFFSET ?", params + [size, (page-1)*size])
        return jsonify(rows=[present(row) for row in rows], total=total, page=page, size=size)


@app.get("/api/export")
def export():
    where, params, order = selection()
    path = app.config["DATABASE"]
    def generate():
        with closing(connect(path)) as db:
            rows = db.execute(SELECT_ROWS + where + order, params)
            output = io.StringIO(newline="")
            writer = csv.writer(output)
            writer.writerow(("learner_name", "course_title", "serial_number", "issue_date"))
            yield output.getvalue()
            while True:
                batch = rows.fetchmany(512)
                if not batch:
                    break
                output.seek(0)
                output.truncate(0)
                writer.writerows((r["learner"], r["course"], r["serial"], r["issue_date"]) for r in batch)
                yield output.getvalue()
    return Response(generate(), mimetype="text/csv", headers={
        "Content-Disposition": 'attachment; filename="certificates.csv"'})


def detail_row(db, serial):
    row = db.execute(SELECT_ROWS + " WHERE c.tenant=? AND c.serial=?", (g.tenant, serial)).fetchone()
    if row is None:
        abort(404)
    return present(row)


@app.get("/api/certificates/<serial>")
def detail(serial):
    return jsonify(detail_row(g.db, serial))


@app.post("/api/certificates/<serial>/revoke")
def revoke(serial):
    with g.db as db:
        db.execute("BEGIN IMMEDIATE")
        updated = db.execute("UPDATE certificates SET status='revoked' WHERE tenant=? AND serial=? AND status='valid'",
                             (g.tenant, serial)).rowcount
        if updated:
            db.execute("INSERT INTO audit VALUES(?,?,?,?)", (serial, "revoked", g.actor, now()))
        return jsonify(detail_row(db, serial))


def issue_learners(db, course):
    rows = db.execute("""SELECT e.learner,l.name,e.completed,c.status,c.serial FROM enrollments e
      JOIN learners l ON (l.tenant,l.id)=(e.tenant,e.learner)
      LEFT JOIN certificates c ON (c.tenant,c.course,c.learner)=(e.tenant,e.course,e.learner)
      WHERE e.tenant=? AND e.course=? ORDER BY e.learner""", (g.tenant, course)).fetchall()
    outcomes = []
    for row in rows:
        item = {"learner_id": row["learner"], "learner": row["name"]}
        if row["status"] or not row["completed"]:
            reason = {"revoked": "previously revoked", "valid": "already issued"}.get(row["status"], "incomplete")
            item.update(outcome="skipped", reason=reason)
        else:
            db.execute("SAVEPOINT learner")
            try:
                serial = g.tenant.upper() + "-" + uuid.uuid4().hex
                issue(db, g.tenant, course, row["learner"], serial, g.actor, now(), g.zone)
                item.update(outcome="issued", serial=serial)
            except sqlite3.IntegrityError:
                db.execute("ROLLBACK TO learner")
                item.update(outcome="failed", reason="Certificate or audit constraint failed")
            db.execute("RELEASE learner")
        outcomes.append(item)
    return outcomes


@app.post("/api/issue")
def bulk_issue():
    key = request.headers.get("Idempotency-Key", "").strip()
    body = request.get_json()
    if not key or len(key) > 200 or not isinstance(body, dict) or not isinstance(body.get("course_id"), str):
        abort(400, "Supply a course_id and an Idempotency-Key (1–200 characters)")
    course = body["course_id"]
    payload = json.dumps(body, sort_keys=True, separators=(",", ":"))
    identity = (g.tenant, g.actor, key)
    with g.db as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM courses WHERE tenant=? AND id=?", (g.tenant, course)).fetchone():
            abort(404)
        previous = db.execute("SELECT payload,result FROM operations WHERE tenant=? AND actor=? AND key=?", identity).fetchone()
        if previous:
            if previous["payload"] != payload:
                abort(409, "Key already belongs to a different request")
            return jsonify(json.loads(previous["result"]))
        if set(body) != {"course_id"}:
            abort(400, "Only course_id is supported")
        result = {"operation": uuid.uuid4().hex, "course_id": course, "outcomes": issue_learners(db, course)}
        db.execute("INSERT INTO operations VALUES(?,?,?,?,?)", (*identity, payload, json.dumps(result)))
        return jsonify(result)


if __name__ == "__main__":
    initialize(app.config["DATABASE"])
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 8080)), threaded=True)
