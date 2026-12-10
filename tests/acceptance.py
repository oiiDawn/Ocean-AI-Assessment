"""Check the small-data acceptance scenarios via independent HTTP clients and disk reads."""
import csv
import io
import json
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from werkzeug.serving import WSGIRequestHandler, make_server
from backend.app import app
from sqlite3 import connect
from backend.db import initialize

ALICE = "alice@east.test"
BOB = "bob@west.test"
EAST = "east-safety"
OTHER = "east-first-aid"


class QuietHandler(WSGIRequestHandler):
    def log_request(self, *args):
        pass


@contextmanager
def service(path):
    app.config["DATABASE"] = path
    initialize(path)
    server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=QuietHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    def call(route, actor=ALICE, body=None, key=None, expect=200, discard=False):
        headers = {"X-Actor": actor} if actor else {}
        if key:
            headers["Idempotency-Key"] = key
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        req = Request(f"http://127.0.0.1:{server.server_port}/api/" + route, data=data, headers=headers)
        try:
            response = urlopen(req, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            assert response.status in (expect if isinstance(expect, tuple) else (expect,)), (route, response.status, expect, response.read())
            if discard:
                return
            if response.headers.get_content_type() == "text/csv":
                return list(csv.reader(io.StringIO(response.read().decode(), newline="")))
            return json.load(response)
    try:
        yield call
    finally:
        server.shutdown()
        server.server_close()


def simultaneous(*actions):
    gate = threading.Barrier(len(actions))
    def launch(action):
        gate.wait(timeout=5)
        return action()
    with ThreadPoolExecutor(len(actions)) as pool:
        return list(pool.map(launch, actions))


def counts(path):
    with closing(connect(path)) as db:
        return tuple(db.execute("SELECT count(*) FROM " + t).fetchone()[0]
                     for t in ("certificates", "audit", "operations"))


def audit(path, serial):
    with closing(connect(path)) as db:
        return [tuple(row) for row in db.execute("SELECT event,actor FROM audit WHERE serial=? ORDER BY event", (serial,))]


def main(folder):
    path = folder / "small.sqlite"
    with service(path) as call:
        before = counts(path)
        for actor in (None, "unknown"):
            call("certificates", actor, expect=401)
        west = call("certificates?q=Alex", BOB)
        assert [r["serial"] for r in west["rows"]] == ["WEST-0100"]
        assert [r["id"] for r in call("courses", BOB)["courses"]] == ["west-safety","west-first-aid"]
        call("certificates/EAST-0100", BOB, expect=404)
        call("certificates/EAST-0100/revoke", BOB, {}, expect=404)
        call("issue", BOB, {"course_id":EAST}, "cross", expect=404)
        assert len(call("export?q=EAST", BOB)) == 1
        assert call("export?q=Alex", BOB)[1][2] == "WEST-0100"
        assert counts(path) == before
        print("A1 PASS  Bob scoped on courses, list, detail, revoke, bulk and CSV. Counts unchanged", before)

        for actor, prefix, local in ((ALICE,"EAST","2026-01-11 00:30"),(BOB,"WEST","2026-01-10 21:30")):
            assert call("certificates/"+prefix+"-0100", actor)["local_time"] == local
            assert call("certificates?q=0100",actor)["rows"][0]["local_time"] == local
            assert call("export?q=0100",actor)[1][3] == local[:10]
            for direction in ("asc","desc"):
                query = "?sort=date&direction=" + direction
                first = call("certificates" + query + "&page=1&size=1", actor)["rows"][0]["serial"]
                second = call("certificates" + query + "&page=2&size=1", actor)["rows"][0]["serial"]
                assert [first,second] == [prefix+"-0002",prefix+"-0100"]
                assert [r[2] for r in call("export"+query,actor)[1:]] == [first,second]
        print("A5 PASS  Sydney 2026-01-11 00:30, Perth 2026-01-10 21:30. CSV and both page directions agree")

        def issue(key, course=EAST, **kwargs):
            return call("issue", ALICE, {"course_id":course}, key, **kwargs)
        a,b = simultaneous(lambda: issue("same"), lambda: issue("same"))
        assert a == b == issue("same")
        assert counts(path) == (before[0]+2,before[1]+2,1)
        for row in a["outcomes"]:
            if row["outcome"] == "issued":
                assert audit(path,row["serial"]) == [("issued",ALICE)]
        issue("lost", OTHER, discard=True)
        recovered = issue("lost", OTHER)
        assert [r["outcome"] for r in recovered["outcomes"]] == ["issued"]
        assert recovered == issue("lost", OTHER)
        assert counts(path) == (before[0]+3,before[1]+3,2)
        with closing(connect(path)) as db:
            assert json.loads(db.execute("SELECT result FROM operations WHERE key='lost'").fetchone()[0]) == recovered
        print("A2 PASS  Two simultaneous first submissions and a sequential retry returned one unchanged operation;",
              "discarded response recovered from disk")

        snapshot = counts(path)
        issue("same", OTHER, expect=409)
        call("issue", ALICE, {"course_id": EAST, "extra":True}, "same", expect=409)
        assert issue("same") == a and counts(path) == snapshot
        def contender(course):
            return issue("conflict",course,expect=(200,409))
        raced = simultaneous(lambda: contender(EAST),lambda: contender(OTHER))
        winners = [r for r in raced if "operation" in r]
        assert len(winners) == 1 and issue("conflict",winners[0]["course_id"]) == winners[0]
        assert counts(path) == (snapshot[0],snapshot[1],snapshot[2]+1)
        print("A3 PASS  Changed course and payload returned 409, original replay preserved; racing different courses had one winner")

        results = {r["learner_id"]:r for r in a["outcomes"]}
        assert {k:v["outcome"] for k,v in results.items()} == {
            "alex":"skipped","dana":"issued","jo":"skipped","morgan":"skipped","rui":"issued"}
        assert results["alex"]["reason"] == "already issued" and results["jo"]["reason"] == "incomplete"
        assert call("export?q=Rui")[1][0] == 'Rui, "雪"'
        before = counts(path)
        revoke = lambda s: call("certificates/"+s+"/revoke",ALICE,{})
        assert revoke("EAST-0100") == revoke("EAST-0100")
        assert revoke("EAST-0100")["status"] == "revoked"
        x,y = simultaneous(lambda: revoke("EAST-0002"), lambda: revoke("EAST-0002"))
        assert x == y and x["status"] == "revoked"
        for serial in ("EAST-0100","EAST-0002"):
            assert audit(path,serial) == [("issued",ALICE),("revoked",ALICE)]
        assert counts(path) == (before[0],before[1]+2,before[2])
        again = issue("after-revocation")["outcomes"]
        assert all(r["outcome"]=="skipped" for r in again)
        assert [r["reason"] for r in again if r["learner_id"]=="alex"] == ["previously revoked"]
        print("A7 PASS  Sequential and simultaneous revokes left one revocation and original issuance audit per certificate")
    with service(path) as call:
        assert call("certificates/EAST-0100")["status"] == "revoked"
        assert call("issue",ALICE,{"course_id":EAST},"same") == a
        print("Persistence PASS  Reopened disk database preserved revocation and original bulk response")

    fresh = folder/"distinct.sqlite"
    with service(fresh) as call:
        with closing(connect(fresh)) as db, db:
            db.execute("""UPDATE certificates SET issued_at='2026-01-10T18:00:00Z',issue_date='2026-01-11'
                       WHERE serial='WEST-0002'""")
            db.execute("UPDATE audit SET at='2026-01-10T18:00:00Z' WHERE serial='WEST-0002'")
        for direction in ("asc","desc"):
            ordered = ["WEST-0100","WEST-0002"] if direction=="asc" else ["WEST-0002","WEST-0100"]
            query = "?sort=date&direction="+direction
            assert [r[2] for r in call("export"+query,BOB)[1:]] == ordered
            assert [r["serial"] for r in call("certificates"+query,BOB)["rows"]] == ordered
        print("A5 PASS  Different local dates sorted correctly in both directions on list and CSV")
        x,y = simultaneous(*(lambda key=key: call("issue", ALICE, {"course_id":EAST}, key) for key in ("one","two")))
        assert x["operation"] != y["operation"]
        assert sorted(sum(r["outcome"]=="issued" for r in op["outcomes"]) for op in (x,y)) == [0,2]
        assert counts(fresh) == (6,6,2)
        print("A2 PASS  Concurrent distinct keys produced two operations, two new certificates and two new issuance events")

    fault = folder/"failure.sqlite"
    with service(fault) as call:
        with closing(connect(fault)) as db, db:
            db.execute("""CREATE TRIGGER simulate_failure BEFORE INSERT ON audit
              WHEN (SELECT learner FROM certificates WHERE serial=NEW.serial)='dana'
              BEGIN SELECT RAISE(ABORT,'fixture audit constraint'); END""")
            db.execute("""UPDATE learners SET name=? WHERE tenant='east' AND id='rui'""", ('Rui, "雪"\nLin',))
        batch = call("issue",ALICE,{"course_id":EAST},"fault")
        assert batch == call("issue",ALICE,{"course_id":EAST},"fault")
        result = {r["learner_id"]:r for r in batch["outcomes"]}
        assert result["dana"]["outcome"] == "failed" and result["rui"]["outcome"] == "issued"
        assert counts(fault) == (5,5,1)
        assert call("certificates?q=Dana")["total"] == 0
        assert audit(fault,result["rui"]["serial"]) == [("issued",ALICE)]
        assert call("export?q=Rui")[1][0] == 'Rui, "雪"\nLin'
        print("A4 PASS  Mixed enrollment outcomes, isolated audit failure, later learner issued, replay identical;",
              "CSV round-tripped commas, quotes, newline and Unicode")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        main(Path(temp))
