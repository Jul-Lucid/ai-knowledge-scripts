"""Monthly knowledge audit.

Run from the root of the notes repo:
    python path/to/audit/main.py [--dry-run] [--no-notify] [--only GLOB]

Every note under notes/**.md gets its own fresh Gemini call (long notes are
split by heading, one call per part). Changes are written in place, a report
goes to reports/YYYY-MM.md, everything is committed, and a digest is sent.
"""

import argparse
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import apply
import gemini
import notify

MAX_CHARS = 30_000  # bodies longer than this are split by heading


def split_by_heading(body, max_chars=MAX_CHARS):
    """Split a long Markdown body into parts at '#'/'##' headings, packing
    consecutive sections together up to max_chars."""
    if len(body) <= max_chars:
        return [body]
    sections = re.split(r"(?m)^(?=#{1,2} )", body)
    parts, current = [], ""
    for s in sections:
        if current and len(current) + len(s) > max_chars:
            parts.append(current)
            current = ""
        current += s
    if current:
        parts.append(current)
    return parts


def audit_note(path, meta, body, model, today):
    parts = split_by_heading(body)
    results = [
        gemini.audit_text(p, meta, section=(i, len(parts)) if len(parts) > 1 else None,
                          model=model, today=today)
        for i, p in enumerate(parts, 1)
    ]
    statuses = {r["status"] for r in results}
    status = "rewrite" if "rewrite" in statuses else "edit" if "edit" in statuses else "valid"
    sources, seen = [], set()
    for r in results:
        for s in r["sources"]:
            if s["url"] not in seen:
                seen.add(s["url"])
                sources.append(s)
    content = "".join(r["content"].rstrip() + "\n\n" for r in results).rstrip() + "\n"
    return {
        "status": status,
        "content": body if status == "valid" else content,
        "summary": " ".join(r["summary"] for r in results if r["summary"]),
        "mental_model": " ".join(r["mental_model"] for r in results if r["mental_model"]),
        "sources": sources,
    }


def report_url(month):
    server, repo = os.environ.get("GITHUB_SERVER_URL"), os.environ.get("GITHUB_REPOSITORY")
    branch = os.environ.get("GITHUB_REF_NAME") or "main"
    if server and repo:
        return f"{server}/{repo}/blob/{branch}/reports/{month}.md"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".", help="notes repo root (default: current dir)")
    ap.add_argument("--only", default="**/*.md", help="glob under notes/, e.g. 'llms/*.md'")
    ap.add_argument("--model", default=None, help=f"Gemini model (default: $GEMINI_MODEL or {gemini.DEFAULT_MODEL})")
    ap.add_argument("--dry-run", action="store_true", help="print results, write nothing, send nothing")
    ap.add_argument("--no-notify", action="store_true", help="skip the GitHub issue and Telegram")
    ap.add_argument("--no-commit", action="store_true", help="write files but do not commit")
    ap.add_argument("--push", action="store_true", help="git push after committing")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    model = args.model or os.environ.get("GEMINI_MODEL") or gemini.DEFAULT_MODEL
    today = date.today().isoformat()
    month = today[:7]

    notes = sorted((root / "notes").glob(args.only))
    if not notes:
        print(f"No notes found under {root / 'notes'} matching {args.only}.")
        return 0

    results = []
    for path in notes:
        rel = path.relative_to(root).as_posix()
        meta, body = apply.read_note(path)
        topic = meta.get("topic") or path.stem
        print(f"Auditing {rel} ...", flush=True)
        try:
            r = audit_note(path, meta, body, model, today)
        except Exception as e:
            print(f"  error: {e}")
            results.append({"path": rel, "topic": topic, "status": "error",
                            "summary": str(e)[:300], "mental_model": "", "sources": []})
            continue
        print(f"  {r['status']}" + (f": {r['summary']}" if r["summary"] else ""))
        if args.dry_run and r["status"] != "valid":
            print("  --- proposed content ---\n" + r["content"])
        if not args.dry_run:
            apply.update_note(path, meta, r, today)
        results.append({"path": rel, "topic": topic, **r})

    report = apply.build_report(results, month, model)
    if args.dry_run:
        print("\n" + report)
        return 0

    apply.write_report(root, month, report)
    if not args.no_commit:
        changed = sum(r["status"] in ("edit", "rewrite") for r in results)
        if apply.commit(root, f"Knowledge audit {month}: {changed} note(s) changed") and args.push:
            subprocess.run(["git", "-C", str(root), "push"], check=True)
    if not args.no_notify:
        notify.send_digest(results, month, report, report_url(month))

    if all(r["status"] == "error" for r in results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
