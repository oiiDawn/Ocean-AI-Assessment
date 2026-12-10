/* React console for tenant-scoped certificate search, issuance, export and revocation. */
const {createElement: h, useState, useEffect, useRef} = React;
const actors = {"alice@east.test": "East", "bob@west.test": "West"};
const button = (label, onClick, props = {}) => h("button", {type: "button", onClick, ...props}, label);
const options = entries => entries.map(([value, label]) => h("option", {value, key: value}, label));
const badge = status => h("span", {className: "badge " + status}, status);
const field = (label, content) => h("label", null, h("span", null, label), content);

async function api(actor, path, config = {}) {
  const res = await fetch("/api/" + path, {...config, headers: {"X-Actor": actor, ...config.headers}});
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const error = new Error(body.error || "Request failed (" + res.status + ")");
    error.status = res.status;
    throw error;
  }
  return res;
}

function App() {
  const [actor, setActor] = useState(Object.keys(actors)[0]);
  return h(React.Fragment, null,
    h("header", {className: "mast"}, h("div", {className: "bar"},
      h("div", {className: "brand"}, h("span", {className: "mark", "aria-hidden": true}, "≈"), "Ocean AI Labs"),
      field("Administrator", h("select", {value: actor, onChange: e => setActor(e.target.value)},
        options(Object.keys(actors).map(a => [a, a])))))),
    h(Workspace, {actor, key: actor}));
}

function Workspace({actor}) {
  const [courses, setCourses] = useState([]);
  const [course, setCourse] = useState("");
  const [courseError, setCourseError] = useState("");
  const [courseAttempt, retryCourses] = useState(0);
  const [term, setTerm] = useState("");
  const [sort, setSort] = useState("date");
  const [direction, setDirection] = useState("desc");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [revision, refresh] = useState(0);
  const [list, setList] = useState({});
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [bulkError, setBulkError] = useState("");
  const [download, setDownload] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  const [serial, setSerial] = useState(null);
  const submitting = useRef(false);
  const mounted = useRef(true);
  const params = new URLSearchParams({q: term, sort, direction, page, size}).toString();
  const version = params + "#" + revision;
  const ready = list.version === version && !list.error;
  const loading = list.version !== version;
  useEffect(() => () => { mounted.current = false; }, []);
  useEffect(() => {
    const controller = new AbortController();
    setCourseError("");
    api(actor, "courses", {signal: controller.signal}).then(r => r.json()).then(data => {
      if (!controller.signal.aborted) {
        setCourses(data.courses);
        setCourse(data.courses[0]?.id || "");
      }
    }).catch(e => { if (!controller.signal.aborted) setCourseError(e.message); });
    return () => controller.abort();
  }, [actor, courseAttempt]);
  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await api(actor, "certificates?" + params, {signal: controller.signal});
        const data = await res.json();
        if (!controller.signal.aborted) setList({...data, version});
      } catch (e) {
        if (!controller.signal.aborted) setList({version, error: e.message});
      }
    }, 120);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [actor, version]);

  const slot = "issue:" + actor + ":" + course;
  async function issueCourse() {
    if (submitting.current || !course) return;
    submitting.current = true;
    setBusy(true); setBulkError(""); setResult(null);
    try {
      const key = sessionStorage.getItem(slot) || crypto.randomUUID();
      sessionStorage.setItem(slot, key);
      const res = await api(actor, "issue", {method: "POST", signal: AbortSignal.timeout(20000), headers: {
        "Content-Type": "application/json", "Idempotency-Key": key}, body: JSON.stringify({course_id: course})});
      const outcome = await res.json();
      if (sessionStorage.getItem(slot) === key) sessionStorage.removeItem(slot);
      if (mounted.current) { setResult(outcome); refresh(v => v + 1); }
    } catch (e) {
      if (e.status && e.status < 500) sessionStorage.removeItem(slot);
      if (mounted.current) setBulkError(e.message);
    } finally {
      submitting.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  async function exportRows() {
    setDownload(true); setDownloadError("");
    try {
      const blob = await (await api(actor, "export?" + params)).blob();
      if (!mounted.current) return;
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url; anchor.download = actors[actor] + "-certificates.csv";
      anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { if (mounted.current) setDownloadError(e.message); }
    finally { if (mounted.current) setDownload(false); }
  }

  function sortBy(value) {
    setPage(1);
    setDirection(sort === value && direction === "asc" ? "desc" : "asc"); setSort(value);
  }
  const sortable = (key, label) => h("th", {"aria-sort": sort === key ?
    (direction === "asc" ? "ascending" : "descending") : "none"},
    button(label + (sort === key ? direction === "asc" ? " ↑" : " ↓" : " ↕"), () => sortBy(key)));
  const pages = ready ? Math.max(1, Math.ceil(list.total / size)) : 1;
  return h("main", null,
    h("div", {className: "heading"}, h("div", null, h("p", {className: "eyebrow"}, actors[actor] + " tenant"),
      h("h1", null, "Certificate register")), button(download ? "Exporting…" : "Export CSV", exportRows,
      {disabled: !ready || download, className: "secondary"})),
    downloadError && h("p", {role: "alert"}, downloadError),
    h("section", {className: "issue"}, h("div", null, h("h2", null, "Issue certificates"),
      h("p", null, "Issue to learners who have completed the selected course.")),
      h("div", {className: "issueControls"}, field("Course", h("select", {value: course, disabled: busy,
        onChange: e => {setCourse(e.target.value); setResult(null); setBulkError("");}},
        options(courses.map(c => [c.id, c.title])))),
      button(busy ? "Issuing…" : course && sessionStorage.getItem(slot) ? "Retry issuance" : "Issue certificates",
        issueCourse, {disabled: !course || busy, className: "primary"}))),
    courseError && h("div", {role: "alert"}, courseError, button("Retry courses", () => retryCourses(v => v + 1))),
    bulkError && h("p", {role: "alert"}, bulkError),
    result && h("section", {className: "outcomes", "aria-label": "Issuance results"}, h("h2", null, "Issuance results"),
      h("small", null, "Operation " + result.operation), h("ul", null, result.outcomes.map(r =>
        h("li", {key: r.learner_id}, h("strong", null, r.learner), badge(r.outcome), r.reason || r.serial)))),
    h("section", {className: "register", "aria-label": "Certificates"},
      h("div", {className: "toolbar"}, h("h2", null, "Certificates"), field("Search certificates",
        h("input", {type: "search", placeholder: "Learner name or serial number", value: term,
          onChange: e => {setTerm(e.target.value); setPage(1);}}))),
      h("div", {className: "scroll"}, h("table", null, h("thead", null, h("tr", null, sortable("learner", "Learner"),
        h("th", null, "Course"), sortable("serial", "Serial number"), sortable("date", "Issued locally"), h("th", null, "Status"))),
      h("tbody", null, ready && list.rows.map(r => h("tr", {key: r.serial},
        h("td", null, r.learner), h("td", null, r.course),
        h("td", null, button(r.serial, () => setSerial(r.serial), {className: "serial"})),
        h("td", null, r.local_time), h("td", null, badge(r.status))))))),
      loading && h("p", {className: "notice", role: "status"}, "Loading certificates…"),
      !loading && list.error && h("p", {className: "notice", role: "alert"}, list.error, " ",
        button("Retry list", () => refresh(v => v + 1))),
      ready && !list.total && h("p", {className: "notice", role: "status"}, "No certificates match your search."),
      h("footer", null, h("span", null, ready ? list.total + " certificates" : "…"),
        field("Per page", h("select", {value: size, onChange: e => {setSize(+e.target.value); setPage(1);}},
          options([1,10,25,50].map(i => [i,i])))),
        button("Previous", () => setPage(page-1), {disabled: !ready || page <= 1}),
        h("span", null, ready ? page + " / " + pages : "…"), button("Next", () => setPage(page+1), {disabled: !ready || page >= pages}))),
    serial && h(Detail, {actor, serial, key: serial, close: () => setSerial(null), changed: () => refresh(v => v+1)}));
}

function Detail({actor, serial, close, changed}) {
  const dialog = useRef();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [confirming, confirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  const path = "certificates/" + encodeURIComponent(serial);
  useEffect(() => {
    dialog.current.showModal();
    api(actor, path).then(r => r.json()).then(d => {if (alive.current) setData(d);})
      .catch(e => {if (alive.current) setError(e.message);});
    return () => {alive.current = false;};
  }, []);
  async function revoke() {
    setBusy(true); setError("");
    try {
      const d = await (await api(actor, path + "/revoke", {method: "POST"})).json();
      if (alive.current) {setData(d); confirm(false); changed();}
    } catch(e) {if (alive.current) setError(e.message);}
    finally {if (alive.current) setBusy(false);}
  }
  return h("dialog", {ref: dialog, onCancel: e => { if (busy) e.preventDefault(); else close(); }, "aria-label": "Certificate details"},
    h("div", {className: "heading"}, h("h2", null, "Certificate details"), button("Close", close, {disabled: busy})),
    error && h("p", {role: "alert"}, error), !data && !error && h("p", null, "Loading details…"),
    data && h(React.Fragment, null, h("dl", null, [["Serial number",serial],["Learner",data.learner],
      ["Course",data.course],["Issued locally",data.local_time],["Status",badge(data.status)]].map(([k,v]) =>
      h("div", {key:k}, h("dt", null,k),h("dd", null,v)))),
    data.status === "valid" && (confirming ? h("div", null, h("p", null, "Revoke this certificate for " + data.learner + "?"),
      button("Cancel", () => confirm(false), {disabled: busy}), " ", button(busy ? "Revoking…" : "Confirm revocation", revoke,
      {disabled: busy, className: "danger"})) : button("Revoke certificate", () => confirm(true), {className: "danger"}))));
}
ReactDOM.createRoot(document.getElementById("root")).render(h(App));
