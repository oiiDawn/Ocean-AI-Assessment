"""Open SQLite sessions and initialize the small demo or independent growth fixture."""
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import URL, create_engine, event, insert, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from .models import Admin, Audit, Base, Certificate, Course, Enrollment, Learner, Tenant

ZONES = {"east": "Australia/Sydney", "west": "Australia/Perth"}
ACTORS = {"alice@east.test": "east", "bob@west.test": "west"}
DEMO_DB = Path(__file__).resolve().parents[1] / ".data/demo.sqlite"
FIXED_UTC = "2026-01-10T13:30:00Z"


@lru_cache(maxsize=8)
def engine_for(path):
    engine = create_engine(URL.create("sqlite", database=str(Path(path).resolve())),
                           connect_args={"timeout": 20}, poolclass=NullPool)

    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def local_time(utc, zone):
    return datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(ZoneInfo(zone))


def issue(session, tenant, course, learner, serial, actor, utc, zone):
    day = local_time(utc, zone).date().isoformat()
    session.add(Certificate(serial=serial, tenant=tenant, course=course, learner=learner,
                            issued_at=utc, issue_date=day))
    session.flush()
    session.add(Audit(serial=serial, event="issued", actor=actor, at=utc))
    session.flush()


def seed_demo(session, tenant, actor):
    safety = tenant + "-safety"
    first_aid = tenant + "-first-aid"
    session.execute(insert(Course), [
        dict(tenant=tenant, id=safety, title="Safety 101"), dict(tenant=tenant, id=first_aid, title="First aid")])
    learners = [("alex", "Alex Lee", 1), ("dana", "Dana Zhou", 1), ("jo", "Jo Park", 0),
                ("morgan", "Morgan Chen", 1), ("rui", 'Rui, "雪"', 1)]
    session.execute(insert(Learner), [dict(tenant=tenant, id=k, name=n) for k,n,_ in learners])
    session.execute(insert(Enrollment), [dict(tenant=tenant, course=safety, learner=k, completed=c)
                                        for k,_,c in learners] +
                    [dict(tenant=tenant, course=first_aid, learner="dana", completed=1)])
    issue(session, tenant, safety, "alex", tenant.upper()+"-0100", actor, FIXED_UTC, ZONES[tenant])
    issue(session, tenant, safety, "morgan", tenant.upper()+"-0002", actor, "2026-01-10T14:00:00Z", ZONES[tenant])


def seed_growth(session):
    course = "east-safety"
    day = local_time(FIXED_UTC, ZONES["east"]).date().isoformat()
    session.execute(insert(Course), [dict(tenant="east", id=course, title="Safety 101")])
    for start in range(0, 100000, 1000):
        numbers = range(start, start+1000)
        session.execute(insert(Learner), [dict(tenant="east", id=f"l{i:06d}",
                        name=f"Alex Group {i % 17:02d}" if i % 10 else 'Jo, "雪"') for i in numbers])
        session.execute(insert(Enrollment), [dict(tenant="east", course=course, learner=f"l{i:06d}",
                                                  completed=1) for i in numbers])
        session.execute(insert(Certificate), [dict(serial=f"E-{i:06d}", tenant="east", course=course,
                       learner=f"l{i:06d}", issued_at=FIXED_UTC, issue_date=day) for i in numbers])
        session.execute(insert(Audit), [dict(serial=f"E-{i:06d}", event="issued", actor="alice@east.test",
                                             at=FIXED_UTC) for i in numbers])


def initialize(path, large=False):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    engine = engine_for(path)
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        session.execute(text("BEGIN IMMEDIATE"))
        if session.scalar(select(Course.id).limit(1)):
            if large:
                raise ValueError("Choose an unused output file for the large dataset")
            return
        session.execute(insert(Tenant), [dict(id=k, zone=v) for k,v in ZONES.items()])
        session.execute(insert(Admin), [dict(email=k, tenant=v) for k,v in ACTORS.items()])
        seed_demo(session, "west", "bob@west.test")
        if large:
            seed_growth(session)
        else:
            seed_demo(session, "east", "alice@east.test")
