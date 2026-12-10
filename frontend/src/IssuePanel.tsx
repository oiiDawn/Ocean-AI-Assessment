/** Issue a course batch and recover its original operation after a lost response. */
import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  json,
  messageOf,
  useQuery,
  type Actor,
  type Course,
  type Operation,
} from "./api";

export function IssuePanel({ actor, onIssued }: { actor: Actor; onIssued: () => void }) {
  const [attempt, retry] = useState(0);
  const courses = useQuery<{ courses: Course[] }>(actor, "courses", attempt);
  const [selected, setSelected] = useState("");
  const course = selected || (courses.status === "ready" ? courses.data.courses[0]?.id : "") || "";
  const [result, setResult] = useState<Operation>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const slot = `issue:${actor}:${course}`;

  async function submit() {
    if (!course || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    setResult(undefined);
    try {
      const key = sessionStorage.getItem(slot) || crypto.randomUUID();
      sessionStorage.setItem(slot, key);
      const operation = await json<Operation>(actor, "issue", {
        method: "POST",
        signal: AbortSignal.timeout(20000),
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
        body: JSON.stringify({ course_id: course }),
      });
      if (sessionStorage.getItem(slot) === key) sessionStorage.removeItem(slot);
      if (alive.current) {
        setResult(operation);
        onIssued();
      }
    } catch (cause) {
      if (cause instanceof ApiError && cause.status < 500) sessionStorage.removeItem(slot);
      if (alive.current) setError(messageOf(cause));
    } finally {
      submitting.current = false;
      if (alive.current) setBusy(false);
    }
  }

  return (
    <>
      <section className="issue">
        <div>
          <h2>Issue certificates</h2>
          <p>Issue to learners who have completed the selected course.</p>
        </div>
        <div className="issueControls">
          <label>
            <span>Course</span>
            <select
              value={course}
              disabled={busy}
              onChange={(e) => {
                setSelected(e.target.value);
                setError("");
                setResult(undefined);
              }}
            >
              {courses.status === "ready" &&
                courses.data.courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.title}
                  </option>
                ))}
            </select>
          </label>
          <button className="primary" disabled={busy || !course} onClick={submit}>
            {busy
              ? "Issuing…"
              : sessionStorage.getItem(slot)
                ? "Retry issuance"
                : "Issue certificates"}
          </button>
        </div>
      </section>
      {courses.status === "error" && (
        <p role="alert">
          {courses.error} <button onClick={() => retry((v) => v + 1)}>Retry courses</button>
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {result && (
        <section className="outcomes" aria-label="Issuance results">
          <h2>Issuance results</h2>
          <small>Operation {result.operation}</small>
          <ul>
            {result.outcomes.map((row) => (
              <li key={row.learner_id}>
                <strong>{row.learner}</strong>
                <span className={"badge " + row.outcome}>{row.outcome}</span>
                {row.outcome === "issued" ? row.serial : row.reason}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
