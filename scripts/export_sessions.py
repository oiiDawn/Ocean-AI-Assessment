"""Export the recorded assessment conversations and tool activity from local Codex JSONL."""
import argparse
import csv
import json
import re
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SESSION_DIR = ROOT / "ai/sessions"
LOCAL = ZoneInfo("Asia/Shanghai")
SESSIONS = {
    "01a25fe2-6dc1-7122-b449-640f8615bf32": ("Read brief and initialize workspace", "23a4bd3"),
    "01a25fe7-e79a-7b52-af12-2f2a53878726": (
        "Discuss design and write local acceptance specification", "a94ffcc c2c232b 2cabded c901665 3629241"),
    "01a25fe8-210a-7771-b967-a81ca0675af7": ("Read-only environment check for design discussion", "a94ffcc"),
    "01a25ff1-2a1a-75d0-86de-7b0b4f6bbce3": (
        "Implement, verify, document and archive the assessment", "a349b6f 04655df fdf085e 3ba207a aa6a268 107bef7 1193589 ee094d0 36f0116"),
}
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
SECRET = re.compile(r"(?i)\b(?:sk-[A-Za-z0-9_-]{18,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[\w]{22,}|AKIA[0-9A-Z]{16})\b")
BEARER = re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~-]{18,}")
URL_SECRET = re.compile(r"(https?://)[^ /:@]+:[^ /@]+@")
PUBLIC_EMAILS = {"alice@east.test", "bob@west.test", "git@github.com"}


def redact(value):
    if isinstance(value, str):
        value = EMAIL.sub(lambda m: m[0] if m[0] in PUBLIC_EMAILS else "[REDACTED: private email]", value)
        value = SECRET.sub("[REDACTED: credential]", value)
        value = BEARER.sub(r"\1[REDACTED: credential]", value)
        return URL_SECRET.sub(r"\1[REDACTED: credential]@", value)
    if isinstance(value, list):
        return [redact(item) for item in value
                if not isinstance(item, dict) or item.get("type") != "encrypted_content"]
    if isinstance(value, dict):
        return {k: redact(v) for k,v in value.items() if k not in {"encrypted_content", "_meta", "internal_chat_message_metadata_passthrough"}}
    return value


def pick(data, keys):
    return {key: data[key] for key in keys.split() if key in data}


def public_record(record):
    """Preserve original activity payloads and timestamps, excluding internal runtime fields."""
    kind, p = record["type"], record["payload"]
    if kind == "session_meta":
        data = pick(p, "id timestamp cwd cli_version originator model_provider")
    elif kind == "turn_context":
        data = pick(p, "turn_id model effort")
    elif kind == "event_msg" and p.get("type") in {"task_started","task_complete"}:
        data = pick(p, "type turn_id")
    elif kind == "event_msg" and p.get("type") == "item_completed":
        item = p.get("item", {})
        if item.get("type") not in {"UserMessage", "AgentMessage", "CommandExecution", "McpToolCall",
                                     "FileChange", "FunctionCallOutput", "SubAgentActivity", "ImageView"}:
            return
        data = {"type":"item_completed", "item":item}
    elif kind == "response_item":
        t = p["type"]
        if t == "message" and p.get("role") in {"user", "assistant"}:
            if p["role"] == "assistant" and p.get("phase") not in {"commentary","final_answer"}:
                return
            data = pick(p, "type id role phase content")
        elif t in {"custom_tool_call","function_call","custom_tool_call_output","function_call_output","agent_message"}:
            data = pick(p, "type id status call_id name namespace input arguments output author recipient content")
        else:
            return
    else:
        return
    return {"timestamp": record["timestamp"], "type":kind, "payload":redact(data)}


def local(utc):
    return datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(LOCAL).isoformat(timespec="seconds")


def export(source):
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    index = []
    for identity, (purpose, commits) in SESSIONS.items():
        matches = list(source.glob("*" + identity + ".jsonl"))
        if len(matches) != 1:
            raise ValueError(f"Expected one activity log for {identity}, found {len(matches)}")
        records = []
        for line in matches[0].read_text().splitlines():
            event = public_record(json.loads(line))
            if event:
                records.append(event)
        model = sorted({r["payload"]["model"] for r in records if r["type"] == "turn_context"})
        started = records[0]["timestamp"]
        end = ""
        for record in records:
            t = record["payload"].get("type")
            if record["type"] == "event_msg" and t in ("task_started","task_complete"):
                end = local(record["timestamp"]) if t == "task_complete" else ""
        filename = identity + ".jsonl"
        export_file = SESSION_DIR / filename
        tmp = export_file.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False)+"\n" for r in records))
        tmp.replace(export_file)
        index.append([identity, "Codex desktop", " ".join(model), local(started), end,
                      "sessions/"+filename, purpose, commits])
        print(identity, len(records), "records", end or "active at snapshot")
    path = ROOT / "ai/session-index.csv"
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow("session_id tool model started_at ended_at export_file purpose related_commits".split())
        writer.writerows(index)
    tmp.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path.home()/".codex/sessions/2026/12/10")
    parser.add_argument("--wait-for-end", action="store_true",
                        help="Wait up to three minutes for this implementation turn to finish before archiving")
    args = parser.parse_args()
    if args.wait_for_end:
        identity = "01a25ff1-2a1a-75d0-86de-7b0b4f6bbce3"
        source_file, = args.source.glob("*" + identity + ".jsonl")
        deadline = time.monotonic() + 180
        with source_file.open() as stream:
            complete = False
            while True:
                position = stream.tell()
                line = stream.readline()
                if line.endswith("\n"):
                    event = json.loads(line)
                    marker = event["payload"].get("type") if event["type"] == "event_msg" else None
                    if marker in {"task_started", "task_complete"}:
                        complete = marker == "task_complete"
                else:
                    if complete and not line:
                        break
                    if time.monotonic() >= deadline:
                        raise SystemExit("No turn completion observed. Refresh manually after the turn closes.")
                    stream.seek(position)
                    time.sleep(0.3)
    export(args.source)
