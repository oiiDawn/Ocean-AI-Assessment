"""Own the on-disk certificate schema and reproducible demo datasets."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ZONES = {"east": "Australia/Sydney", "west": "Australia/Perth"}
ACTORS = {"alice@east.test": "east", "bob@west.test": "west"}
DEMO_DB = Path(__file__).resolve().parents[1] / ".data/demo.sqlite"
FIXED_UTC = "2026-01-10T13:30:00Z"


def connect(path):
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def local_time(utc, zone):
    return datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(ZoneInfo(zone))


SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants(id TEXT PRIMARY KEY, zone TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS admins(
 email TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES tenants(id), UNIQUE(tenant,email));
CREATE TABLE IF NOT EXISTS courses(
 tenant TEXT REFERENCES tenants(id), id TEXT, title TEXT NOT NULL, PRIMARY KEY(tenant,id));
CREATE TABLE IF NOT EXISTS learners(
 tenant TEXT REFERENCES tenants(id), id TEXT, name TEXT NOT NULL, PRIMARY KEY(tenant,id));
CREATE TABLE IF NOT EXISTS enrollments(
 tenant TEXT, course TEXT, learner TEXT, completed INTEGER NOT NULL,
 PRIMARY KEY(tenant,course,learner),
 FOREIGN KEY(tenant,course) REFERENCES courses(tenant,id),
 FOREIGN KEY(tenant,learner) REFERENCES learners(tenant,id));
CREATE TABLE IF NOT EXISTS certificates(
 serial TEXT PRIMARY KEY, tenant TEXT NOT NULL, course TEXT NOT NULL, learner TEXT NOT NULL,
 issued_at TEXT NOT NULL, issue_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'valid'
 CHECK(status IN ('valid','revoked')), UNIQUE(tenant,course,learner),
 FOREIGN KEY(tenant,course,learner) REFERENCES enrollments(tenant,course,learner));
CREATE INDEX IF NOT EXISTS issue_order ON certificates(tenant,issue_date,serial);
CREATE TABLE IF NOT EXISTS audit(
 serial TEXT REFERENCES certificates(serial), event TEXT CHECK(event IN ('issued','revoked')),
 actor TEXT NOT NULL REFERENCES admins(email), at TEXT NOT NULL, PRIMARY KEY(serial,event));
CREATE TABLE IF NOT EXISTS operations(
 tenant TEXT, actor TEXT, key TEXT, payload TEXT NOT NULL, result TEXT NOT NULL,
 PRIMARY KEY(tenant,actor,key), FOREIGN KEY(tenant,actor) REFERENCES admins(tenant,email));
"""


def issue(db, tenant, course, learner, serial, actor, utc, zone):
    day = local_time(utc, zone).date().isoformat()
    db.execute("INSERT INTO certificates(serial,tenant,course,learner,issued_at,issue_date) VALUES(?,?,?,?,?,?)",
               (serial, tenant, course, learner, utc, day))
    db.execute("INSERT INTO audit VALUES(?,?,?,?)", (serial, "issued", actor, utc))


def seed_demo(db, tenant, actor):
    course = tenant + "-safety"
    db.executemany("INSERT INTO courses VALUES(?,?,?)", [
        (tenant, course, "Safety 101"), (tenant, tenant + "-first-aid", "First aid")])
    for learner, name, complete in [
        ("alex", "Alex Lee", 1), ("dana", "Dana Zhou", 1), ("jo", "Jo Park", 0),
        ("morgan", "Morgan Chen", 1), ("rui", 'Rui, "雪"', 1)]:
        db.execute("INSERT INTO learners VALUES(?,?,?)", (tenant, learner, name))
        db.execute("INSERT INTO enrollments VALUES(?,?,?,?)", (tenant, course, learner, complete))
    db.execute("INSERT INTO enrollments VALUES(?,?,?,1)", (tenant, tenant + "-first-aid", "dana"))
    issue(db, tenant, course, "alex", tenant.upper() + "-0100", actor, FIXED_UTC, ZONES[tenant])
    issue(db, tenant, course, "morgan", tenant.upper() + "-0002", actor, "2026-01-10T14:00:00Z", ZONES[tenant])


def initialize(path, large=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        db.executemany("INSERT OR IGNORE INTO tenants VALUES(?,?)", ZONES.items())
        db.executemany("INSERT OR IGNORE INTO admins VALUES(?,?)", ACTORS.items())
        if db.execute("SELECT 1 FROM courses LIMIT 1").fetchone():
            if large:
                raise ValueError("Choose an unused output file for the large dataset")
            db.commit()
            return
        seed_demo(db, "west", "bob@west.test")
        if large:
            db.execute("INSERT INTO courses VALUES('east','east-safety','Safety 101')")
            for i in range(100000):
                learner = f"l{i:06d}"
                name = f"Alex Group {i % 17:02d}" if i % 10 else 'Jo, "雪"'
                db.execute("INSERT INTO learners VALUES('east',?,?)", (learner, name))
                db.execute("INSERT INTO enrollments VALUES('east','east-safety',?,1)", (learner,))
                issue(db, "east", "east-safety", learner, f"E-{i:06d}", "alice@east.test", FIXED_UTC, ZONES["east"])
        else:
            seed_demo(db, "east", "alice@east.test")
        db.commit()
    finally:
        db.close()
