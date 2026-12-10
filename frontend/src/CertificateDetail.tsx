/** Display a certificate and require confirmation before persisting a revocation. */
import { useEffect, useRef, useState } from "react";
import { json, messageOf, useQuery, type Actor, type Certificate } from "./api";

type Props = { actor: Actor; serial: string; close: () => void; onRevoked: () => void };

export function CertificateDetail({ actor, serial, close, onRevoked }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const path = "certificates/" + encodeURIComponent(serial);
  const initial = useQuery<Certificate>(actor, path);
  const [revoked, setRevoked] = useState<Certificate>();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const data = revoked ?? (initial.status === "ready" ? initial.data : undefined);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);

  async function revoke() {
    setBusy(true);
    setError("");
    try {
      setRevoked(await json<Certificate>(actor, path + "/revoke", { method: "POST" }));
      setConfirming(false);
      onRevoked();
    } catch (cause) {
      setError(messageOf(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <dialog
      ref={dialog}
      aria-label="Certificate details"
      onCancel={(e) => (busy ? e.preventDefault() : close())}
    >
      <div className="heading">
        <h2>Certificate details</h2>
        <button disabled={busy} onClick={close}>
          Close
        </button>
      </div>
      {initial.status === "loading" && <p>Loading details…</p>}
      {initial.status === "error" && <p role="alert">{initial.error}</p>}
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <dl>
            {[
              ["Serial number", serial],
              ["Learner", data.learner],
              ["Course", data.course],
              ["Issued locally", data.local_time],
            ].map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
            <div>
              <dt>Status</dt>
              <dd>
                <span className={"badge " + data.status}>{data.status}</span>
              </dd>
            </div>
          </dl>
          {data.status === "valid" &&
            (confirming ? (
              <div>
                <p>Revoke this certificate for {data.learner}?</p>
                <button disabled={busy} onClick={() => setConfirming(false)}>
                  Cancel
                </button>{" "}
                <button disabled={busy} className="danger" onClick={revoke}>
                  {busy ? "Revoking…" : "Confirm revocation"}
                </button>
              </div>
            ) : (
              <button className="danger" onClick={() => setConfirming(true)}>
                Revoke certificate
              </button>
            ))}
        </>
      )}
    </dialog>
  );
}
