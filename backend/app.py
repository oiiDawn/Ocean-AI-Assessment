"""Configure Flask and expose certificate workflows through the tenant-scoped API."""
import csv
import io
import os
from pathlib import Path

from flask import Blueprint, Flask, Response, abort, current_app, g, jsonify, request
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from werkzeug.exceptions import HTTPException

from . import certificates
from .db import DEMO_DB, engine_for, initialize, local_time
from .models import Admin, Course, Tenant

DIST = Path(__file__).resolve().parents[1] / "frontend/dist"
api = Blueprint("api", __name__, url_prefix="/api")


@api.before_request
def identify():
    g.actor = request.headers.get("X-Actor")
    g.db = Session(engine_for(current_app.config["DATABASE"]))
    identity = g.db.execute(select(Admin.tenant, Tenant.zone).join(Tenant).where(Admin.email == g.actor)).one_or_none()
    if identity is None:
        abort(401, "Choose a known administrator")
    g.tenant, g.zone = identity


@api.teardown_request
def close_session(_error):
    if "db" in g:
        g.db.close()


@api.get("/courses")
def courses():
    stmt = select(Course.id, Course.title).where(Course.tenant == g.tenant).order_by(Course.title.desc(), Course.id)
    return jsonify(courses=[dict(row) for row in g.db.execute(stmt).mappings()], timezone=g.zone)


def selection():
    return certificates.ordered_rows(g.tenant, request.args.get("q", "").strip(),
                                     request.args.get("sort", "date"), request.args.get("direction", "desc").lower())


def present(row):
    return {**row, "local_time": local_time(row["issued_at"], g.zone).strftime("%Y-%m-%d %H:%M")}


@api.get("/certificates")
def list_certificates():
    stmt = selection()
    try:
        page = int(request.args.get("page", 1))
        size = int(request.args.get("size", 10))
    except ValueError:
        abort(400, "Invalid pagination")
    if not 1 <= page <= 2147483647 or not 1 <= size <= 100:
        abort(400, "Invalid pagination")
    g.db.execute(text("BEGIN"))
    total = g.db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = g.db.execute(stmt.limit(size).offset((page-1)*size)).mappings()
    return jsonify(rows=[present(row) for row in rows], total=total, page=page, size=size)


@api.get("/export")
def export():
    stmt = selection()
    engine = g.db.get_bind()

    def generate():
        with Session(engine) as session:
            rows = session.execute(stmt.execution_options(yield_per=512))
            output = io.StringIO(newline="")
            writer = csv.writer(output)
            writer.writerow(("learner_name", "course_title", "serial_number", "issue_date"))
            yield output.getvalue()
            for batch in rows.partitions(512):
                output.seek(0)
                output.truncate(0)
                writer.writerows((row.learner, row.course, row.serial, row.issue_date) for row in batch)
                yield output.getvalue()

    return Response(generate(), mimetype="text/csv", headers={"Content-Disposition": 'attachment; filename="certificates.csv"'})


@api.get("/certificates/<serial>")
def detail(serial):
    return jsonify(present(certificates.detail(g.db, g.tenant, serial)))


@api.post("/certificates/<serial>/revoke")
def revoke(serial):
    g.db.execute(text("BEGIN IMMEDIATE"))
    result = certificates.revoke(g.db, g.tenant, g.actor, serial)
    g.db.commit()
    return jsonify(present(result))


@api.post("/issue")
def bulk_issue():
    key = request.headers.get("Idempotency-Key", "").strip()
    body = request.get_json()
    if not key or len(key) > 200 or not isinstance(body, dict) or not isinstance(body.get("course_id"), str):
        abort(400, "Supply a course_id and an Idempotency-Key (1–200 characters)")
    g.db.execute(text("BEGIN IMMEDIATE"))
    result = certificates.bulk_issue(g.db, g.tenant, g.actor, g.zone, key, body)
    g.db.commit()
    return jsonify(result)


def create_app(database=None):
    app = Flask(__name__, static_folder=str(DIST), static_url_path="")
    app.config["DATABASE"] = database or os.environ.get("CERT_DB", DEMO_DB)
    app.register_blueprint(api)

    @app.get("/")
    def console():
        return app.send_static_file("index.html")

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.errorhandler(OperationalError)
    def unavailable(error):
        app.logger.exception("Database operation failed")
        return jsonify(error="Database unavailable. Retry this operation."), 503

    return app


app = create_app()

if __name__ == "__main__":
    initialize(app.config["DATABASE"])
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 8080)), threaded=True)
