"""Verify both exports over HTTP and measure overlap at the WSGI iterable boundary."""
import csv
import hashlib
import io
import json
import sys
import threading
import time
import urllib.request
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from werkzeug.serving import make_server
from backend.app import app
from backend.db import connect


def run(path):
    with closing(connect(path)) as db:
        count = db.execute("SELECT count(*) FROM certificates WHERE tenant='east'").fetchone()[0]
        assert count == 100000, count
    app.config["DATABASE"] = path
    events = {}
    def timed_app(env, respond):
        name = env["PATH_INFO"]
        events[name + "_start"] = time.perf_counter()
        response = app(env, respond)
        try:
            yield from response
        finally:
            response.close()
            events[name + "_end"] = time.perf_counter()

    server = make_server("127.0.0.1", 0, timed_app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}/api/"
    def fetch(route):
        req = urllib.request.Request(origin + route, headers={"X-Actor": "alice@east.test"})
        return urllib.request.urlopen(req, timeout=60)
    header = ["learner_name", "course_title", "serial_number", "issue_date"]
    filtered = [header]
    for group in reversed(range(17)):
        filtered.extend([[f"Alex Group {group:02d}", "Safety 101", f"E-{i:06d}", "2026-01-11"]
                         for i in range(group, 100000, 17) if i % 10])
    full = [header] + [[f"Alex Group {i % 17:02d}" if i % 10 else 'Jo, "雪"', "Safety 101",
                       f"E-{i:06d}", "2026-01-11"] for i in range(100000)]
    try:
        for params, expected in [("?q=Alex&sort=learner&direction=desc", filtered),
                                 ("?q=E-&sort=date&direction=desc", full)]:
            runs = []
            for attempt in range(2):
                start = time.perf_counter()
                with fetch("export" + params) as export:
                    if attempt == 0:
                        with fetch("certificates" + params + "&size=3") as page:
                            data = json.load(page)
                            assert data["total"] == len(expected)-1
                            assert [r["serial"] for r in data["rows"]] == [r[2] for r in expected[1:4]]
                    raw = export.read()
                elapsed = time.perf_counter() - start
                assert elapsed < 60, elapsed
                assert list(csv.reader(io.StringIO(raw.decode(), newline=""))) == expected
                if attempt == 0:
                    times = dict(events)
                    assert times["/api/export_start"] < times["/api/certificates_start"] < times["/api/certificates_end"] < times["/api/export_end"], times
                    overlap = {k: round(v-start, 4) for k,v in times.items()}
                runs.append({"seconds": round(elapsed,4), "bytes": len(raw), "rows": len(expected)-1,
                             "sha256": hashlib.sha256(raw).hexdigest()})
            assert runs[0]["sha256"] == runs[1]["sha256"]
            print(json.dumps({"east_seeded": count, "query": params, "exports":runs,
                              "first_request_timeline_seconds":overlap}, indent=2))
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    run(sys.argv[1])
