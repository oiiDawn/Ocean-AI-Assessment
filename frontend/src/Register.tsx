/** Keep the list, pagination and download synchronized with the active actor and query. */
import { useEffect, useRef, useState } from "react";
import { actors, messageOf, request, useQuery, type Actor, type Page } from "./api";
import { CertificateDetail } from "./CertificateDetail";
import { IssuePanel } from "./IssuePanel";

type Sort = "learner" | "serial" | "date";

export function Register({ actor }: { actor: Actor }) {
  const [term, setTerm] = useState("");
  const [sort, setSort] = useState<Sort>("date");
  const [direction, setDirection] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [revision, setRevision] = useState(0);
  const [serial, setSerial] = useState<string>();
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  const downloadController = useRef<AbortController | null>(null);
  useEffect(() => () => downloadController.current?.abort(), []);
  const params = new URLSearchParams({
    q: term,
    sort,
    direction,
    page: String(page),
    size: String(size),
  });
  const list = useQuery<Page>(actor, "certificates?" + params, revision, 120);
  const data = list.status === "ready" ? list.data : undefined;
  const pages = data ? Math.max(1, Math.ceil(data.total / size)) : 1;
  const refresh = () => setRevision((value) => value + 1);

  async function download() {
    const controller = new AbortController();
    downloadController.current = controller;
    setDownloading(true);
    setDownloadError("");
    try {
      const blob = await (
        await request(actor, "export?" + params, { signal: controller.signal })
      ).blob();
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = actors[actor] + "-certificates.csv";
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) {
      if (!controller.signal.aborted) setDownloadError(messageOf(cause));
    } finally {
      if (!controller.signal.aborted) setDownloading(false);
    }
  }

  function sortHeader(key: Sort, label: string) {
    const active = sort === key;
    return (
      <th aria-sort={active ? (direction === "asc" ? "ascending" : "descending") : "none"}>
        <button
          onClick={() => {
            setPage(1);
            setSort(key);
            setDirection(active && direction === "asc" ? "desc" : "asc");
          }}
        >
          {label} {active ? (direction === "asc" ? "↑" : "↓") : "↕"}
        </button>
      </th>
    );
  }

  return (
    <main>
      <div className="heading">
        <div>
          <p className="eyebrow">{actors[actor]} tenant</p>
          <h1>Certificate register</h1>
        </div>
        <button className="secondary" onClick={download} disabled={!data || downloading}>
          {downloading ? "Exporting…" : "Export CSV"}
        </button>
      </div>
      {downloadError && <p role="alert">{downloadError}</p>}
      <IssuePanel actor={actor} onIssued={refresh} />
      <section className="register" aria-label="Certificates">
        <div className="toolbar">
          <h2>Certificates</h2>
          <label>
            <span>Search certificates</span>
            <input
              type="search"
              placeholder="Learner name or serial number"
              value={term}
              onChange={(e) => {
                setTerm(e.target.value);
                setPage(1);
              }}
            />
          </label>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {sortHeader("learner", "Learner")}
                <th>Course</th>
                {sortHeader("serial", "Serial number")}
                {sortHeader("date", "Issued locally")}
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {data?.rows.map((row) => (
                <tr key={row.serial}>
                  <td>{row.learner}</td>
                  <td>{row.course}</td>
                  <td>
                    <button className="serial" onClick={() => setSerial(row.serial)}>
                      {row.serial}
                    </button>
                  </td>
                  <td>{row.local_time}</td>
                  <td>
                    <span className={"badge " + row.status}>{row.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {list.status === "loading" && (
          <p className="notice" role="status">
            Loading certificates…
          </p>
        )}
        {list.status === "error" && (
          <p className="notice" role="alert">
            {list.error} <button onClick={refresh}>Retry list</button>
          </p>
        )}
        {data?.total === 0 && (
          <p className="notice" role="status">
            No certificates match your search.
          </p>
        )}
        <footer>
          <span>{data ? data.total + " certificates" : "…"}</span>
          <label>
            <span>Per page</span>
            <select
              value={size}
              onChange={(e) => {
                setSize(Number(e.target.value));
                setPage(1);
              }}
            >
              {[1, 10, 25, 50].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
          <button disabled={!data || page <= 1} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          <span>{data ? page + " / " + pages : "…"}</span>
          <button disabled={!data || page >= pages} onClick={() => setPage(page + 1)}>
            Next
          </button>
        </footer>
      </section>
      {serial && (
        <CertificateDetail
          key={serial}
          actor={actor}
          serial={serial}
          close={() => setSerial(undefined)}
          onRevoked={refresh}
        />
      )}
    </main>
  );
}
