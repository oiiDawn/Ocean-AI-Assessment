"""Tenant-scoped certificate queries and atomic issuance and revocation operations."""
import json
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import BadRequest, Conflict, NotFound

from .db import issue, now
from .models import Audit, Certificate, Course, Enrollment, Learner, Operation


def certificate_rows(tenant):
    return (select(Certificate.serial, Certificate.issued_at, Certificate.issue_date, Certificate.status,
                   Learner.name.label("learner"), Course.title.label("course"))
            .select_from(Certificate)
            .join(Learner, (Certificate.tenant == Learner.tenant) & (Certificate.learner == Learner.id))
            .join(Course, (Certificate.tenant == Course.tenant) & (Certificate.course == Course.id))
            .where(Certificate.tenant == tenant))


def ordered_rows(tenant, term, sort, direction):
    columns = {"learner": Learner.name.collate("NOCASE"), "serial": Certificate.serial, "date": Certificate.issue_date}
    if sort not in columns or direction not in {"asc", "desc"}:
        raise BadRequest("Unsupported sort or direction")
    stmt = certificate_rows(tenant)
    if term:
        stmt = stmt.where((func.instr(func.lower(Learner.name), func.lower(term)) > 0) |
                          (func.instr(func.lower(Certificate.serial), func.lower(term)) > 0))
    column = columns[sort]
    return stmt.order_by(column.asc() if direction == "asc" else column.desc(), Certificate.serial.asc())


def detail(session, tenant, serial):
    row = session.execute(certificate_rows(tenant).where(Certificate.serial == serial)).mappings().one_or_none()
    if row is None:
        raise NotFound()
    return row


def revoke(session, tenant, actor, serial):
    changed = session.execute(update(Certificate).where(Certificate.tenant == tenant,
                              Certificate.serial == serial, Certificate.status == "valid").values(status="revoked"))
    if changed.rowcount:
        session.add(Audit(serial=serial, event="revoked", actor=actor, at=now()))
    return detail(session, tenant, serial)


def issue_learners(session, tenant, actor, zone, course):
    stmt = (select(Enrollment.learner, Learner.name, Enrollment.completed, Certificate.status)
            .select_from(Enrollment).join(Learner).outerjoin(Certificate)
            .where(Enrollment.tenant == tenant, Enrollment.course == course).order_by(Enrollment.learner))
    outcomes = []
    for row in session.execute(stmt).all():
        item = {"learner_id": row.learner, "learner": row.name}
        if row.status or not row.completed:
            reason = {"revoked": "previously revoked", "valid": "already issued"}.get(row.status, "incomplete")
            item.update(outcome="skipped", reason=reason)
        else:
            serial = tenant.upper() + "-" + uuid.uuid4().hex
            try:
                with session.begin_nested():
                    issue(session, tenant, course, row.learner, serial, actor, now(), zone)
                item.update(outcome="issued", serial=serial)
            except IntegrityError:
                item.update(outcome="failed", reason="Certificate or audit constraint failed")
        outcomes.append(item)
    return outcomes


def bulk_issue(session, tenant, actor, zone, key, body):
    course = body["course_id"]
    if session.get(Course, (tenant, course)) is None:
        raise NotFound()
    payload = json.dumps(body, sort_keys=True, separators=(",", ":"))
    previous = session.get(Operation, (tenant, actor, key))
    if previous:
        if previous.payload != payload:
            raise Conflict("Key already belongs to a different request")
        return json.loads(previous.result)
    if set(body) != {"course_id"}:
        raise BadRequest("Only course_id is supported")
    result = {"operation": uuid.uuid4().hex, "course_id": course,
              "outcomes": issue_learners(session, tenant, actor, zone, course)}
    session.add(Operation(tenant=tenant, actor=actor, key=key, payload=payload, result=json.dumps(result)))
    return result
