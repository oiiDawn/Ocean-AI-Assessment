/** API contracts, actor headers and request lifecycle shared by the console. */
import { useEffect, useState } from "react";

export const actors = { "alice@east.test": "East", "bob@west.test": "West" } as const;
export type Actor = keyof typeof actors;
export type Course = { id: string; title: string };
export type Certificate = {
  serial: string;
  course: string;
  learner: string;
  local_time: string;
  issue_date: string;
  issued_at: string;
  status: "valid" | "revoked";
};
export type Page = { rows: Certificate[]; page: number; size: number; total: number };
export type Outcome = { learner_id: string; learner: string } & (
  { outcome: "issued"; serial: string } | { outcome: "skipped" | "failed"; reason: string }
);
export type Operation = { operation: string; course_id: string; outcomes: Outcome[] };

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : "Request failed";

export async function request(actor: Actor, path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  headers.set("X-Actor", actor);
  const response = await fetch("/api/" + path, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, body.error || `Request failed (${response.status})`);
  }
  return response;
}

export async function json<T>(actor: Actor, path: string, init: RequestInit = {}): Promise<T> {
  return (await request(actor, path, init)).json();
}

type Load<T> =
  { status: "loading" } | { status: "error"; error: string } | { status: "ready"; data: T };

export function useQuery<T>(actor: Actor, path: string, revision = 0, delay = 0): Load<T> {
  const key = JSON.stringify([actor, path, revision]);
  const [snapshot, setSnapshot] = useState<{ key: string; result: Load<T> }>();
  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const data = await json<T>(actor, path, { signal: controller.signal });
        if (!controller.signal.aborted) setSnapshot({ key, result: { status: "ready", data } });
      } catch (error) {
        if (!controller.signal.aborted)
          setSnapshot({ key, result: { status: "error", error: messageOf(error) } });
      }
    }, delay);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [actor, path, key, delay]);
  return snapshot?.key === key ? snapshot.result : { status: "loading" };
}
