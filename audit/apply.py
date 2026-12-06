"""Read and write notes, write the monthly report, and commit.

Git history is the undo: every run is one commit in the notes repo.
"""

import subprocess
from datetime import date
from pathlib import Path

import yaml

FRONTMATTER_DELIM = "---"


def read_note(path):
    """Return (meta dict, body str). Notes without frontmatter get empty meta."""
    text = Path(path).read_text(encoding="utf-8")
    if text.startswith(FRONTMATTER_DELIM + "\n"):
        end = text.find("\n" + FRONTMATTER_DELIM, len(FRONTMATTER_DELIM))
        if end != -1:
            meta = yaml.safe_load(text[len(FRONTMATTER_DELIM) + 1 : end]) or {}
            body = text[end + len(FRONTMATTER_DELIM) + 1 :].lstrip("\n")
            return meta, body
    return {}, text


def write_note(path, meta, body):
    front = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()
    Path(path).write_text(
        f"{FRONTMATTER_DELIM}\n{front}\n{FRONTMATTER_DELIM}\n\n{body.rstrip()}\n",
        encoding="utf-8",
    )


def update_note(path, meta, result, today):
    """Write the audited body back and refresh last_checked and sources."""
    meta = dict(meta)
    meta["last_checked"] = date.fromisoformat(today)
    if result["status"] != "valid":
        # Only URLs the model cited go into the note. Google Search grounding
        # links are short-lived redirects, so they only go in the digest.
        existing = meta.get("sources") or []
        if isinstance(existing, str):
            existing = [existing]
        new = [s["url"] for s in result["sources"]
               if s.get("cited") and s["url"] not in existing]
        meta["sources"] = list(existing) + new
    write_note(path, meta, result["content"])


def _source_links(sources):
    links = []
    for i, s in enumerate(sources, 1):
        label = s.get("title") or f"source {i}"
        links.append(f"[{label}]({s['url']})")
    return ", ".join(links)


def build_report(results, month, model):
    """results: list of dicts with path, topic, status, summary, mental_model, sources."""
    changed = [r for r in results if r["status"] in ("edit", "rewrite")]
    failed = [r for r in results if r["status"] == "error"]
    lines = [
        f"# Knowledge audit {month}",
        "",
        f"Model: `{model}`. Notes checked: {len(results)}. "
        f"Changed: {len(changed)}. Errors: {len(failed)}.",
        "",
    ]
    if changed:
        lines += ["## What changed", ""]
        for r in changed:
            lines.append(f"### {r['topic']} ({r['status']})")
            lines.append(f"`{r['path']}`")
            lines.append("")
            if r["summary"]:
                lines.append(f"**What changed:** {r['summary']}")
            if r["mental_model"]:
                lines.append(f"**New mental model:** {r['mental_model']}")
            if r["sources"]:
                lines.append(f"**Sources:** {_source_links(r['sources'])}")
            lines.append("")
    else:
        lines += ["Everything is still up to date.", ""]
    if failed:
        lines += ["## Errors", ""]
        lines += [f"- `{r['path']}`: {r['summary']}" for r in failed]
        lines.append("")
    return "\n".join(lines)


def write_report(root, month, report):
    path = Path(root) / "reports" / f"{month}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    return path


def commit(root, message):
    """Stage notes/ and reports/ only, and commit if anything changed."""
    def git(*args, check=True):
        return subprocess.run(["git", "-C", str(root), *args], check=check,
                              capture_output=True, text=True)

    git("add", "--", "notes", "reports")
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        print("Nothing to commit.")
        return False
    if not git("config", "user.email", check=False).stdout.strip():
        git("config", "user.name", "knowledge-audit[bot]")
        git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    git("commit", "-m", message)
    print(f"Committed: {message}")
    return True
