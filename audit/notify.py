"""Send the monthly digest as a GitHub issue in the notes repo (GitHub then
emails you) and by Telegram. Each channel is skipped if its settings are
missing. No email password is ever needed."""

import json
import os
import urllib.error
import urllib.request
from html import escape

TELEGRAM_LIMIT = 4000  # Telegram allows 4096 chars per message.


def _changed(results):
    return [r for r in results if r["status"] in ("edit", "rewrite")]


def create_issue(title, body):
    """Open an issue in the notes repo. GitHub then emails the repo owner,
    who is assigned to it. Uses the workflow's own GITHUB_TOKEN."""
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not (token and repo):
        print("GitHub issue skipped: GITHUB_TOKEN / GITHUB_REPOSITORY not set.")
        return
    api = os.environ.get("GITHUB_API_URL") or "https://api.github.com"
    payload = {"title": title, "body": body[:65000], "labels": ["knowledge-audit"]}
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER")
    if owner:
        # Being assigned makes GitHub notify the owner even if they only
        # watch "Participating and @mentions".
        payload["assignees"] = [owner]
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
    }

    def post(data):
        req = urllib.request.Request(f"{api}/repos/{repo}/issues",
                                     data=json.dumps(data).encode(), headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())["html_url"]

    try:
        url = post(payload)
    except urllib.error.HTTPError as e:
        if e.code != 422:
            raise
        # Label or assignee refused: open the issue without them.
        url = post({"title": title, "body": payload["body"]})
    print(f"GitHub issue opened: {url}")


def _telegram_chunks(results, month, report_url=None):
    changed = _changed(results)
    errors = [r for r in results if r["status"] == "error"]
    blocks = [
        f"<b>Knowledge audit {escape(month)}</b>\n"
        f"{len(results)} notes checked, {len(changed)} changed, {len(errors)} errors."
    ]
    if not changed:
        blocks.append("Everything is still up to date.")
    for r in changed:
        b = f"<b>{escape(r['topic'])}</b> ({r['status']})"
        if r["summary"]:
            b += f"\n{escape(r['summary'])}"
        if r["mental_model"]:
            b += f"\n<i>New mental model:</i> {escape(r['mental_model'])}"
        if r["sources"]:
            b += "\n" + " · ".join(
                f'<a href="{escape(s["url"], quote=True)}">{escape(s["title"] or f"source {i}")}</a>'
                for i, s in enumerate(r["sources"][:5], 1)
            )
        blocks.append(b)
    if report_url:
        blocks.append(f'<a href="{escape(report_url, quote=True)}">Full report</a>')

    chunks, current = [], ""
    for b in blocks:
        b = b[:TELEGRAM_LIMIT]
        if current and len(current) + len(b) + 2 > TELEGRAM_LIMIT:
            chunks.append(current)
            current = ""
        current = f"{current}\n\n{b}" if current else b
    if current:
        chunks.append(current)
    return chunks


def send_telegram(chunks):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat_id):
        print("Telegram skipped: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set.")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    for text in chunks:
        payload = json.dumps({
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }).encode()
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Telegram error {resp.status}: {resp.read()[:200]}")
    print(f"Telegram: sent {len(chunks)} message(s).")


def send_digest(results, month, report_text, report_url=None):
    changed = len(_changed(results))
    title = f"Knowledge audit {month}: {changed} note(s) changed"
    body = report_text + (f"\n\n[Report file]({report_url})" if report_url else "")
    for name, fn in (
        ("github issue", lambda: create_issue(title, body)),
        ("telegram", lambda: send_telegram(_telegram_chunks(results, month, report_url))),
    ):
        try:
            fn()
        except Exception as e:  # one channel failing should not block the other
            print(f"{name} failed: {e}")
