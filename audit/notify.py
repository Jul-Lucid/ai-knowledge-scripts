"""Send the monthly digest by email (SMTP) and Telegram. Each channel is
skipped if its settings are missing."""

import json
import os
import smtplib
import ssl
import urllib.request
from email.message import EmailMessage
from html import escape

TELEGRAM_LIMIT = 4000  # Telegram allows 4096 chars per message.


def _changed(results):
    return [r for r in results if r["status"] in ("edit", "rewrite")]


def _html_digest(results, month, report_url=None):
    changed = _changed(results)
    errors = [r for r in results if r["status"] == "error"]
    parts = [
        f"<h2>Knowledge audit {escape(month)}</h2>",
        f"<p>{len(results)} notes checked, {len(changed)} changed, {len(errors)} errors.</p>",
    ]
    if not changed:
        parts.append("<p>Everything is still up to date.</p>")
    for r in changed:
        parts.append(f"<h3>{escape(r['topic'])} ({r['status']})</h3>")
        parts.append(f"<p><code>{escape(r['path'])}</code></p>")
        if r["summary"]:
            parts.append(f"<p><b>What changed:</b> {escape(r['summary'])}</p>")
        if r["mental_model"]:
            parts.append(f"<p><b>New mental model:</b> {escape(r['mental_model'])}</p>")
        if r["sources"]:
            links = ", ".join(
                f'<a href="{escape(s["url"], quote=True)}">{escape(s["title"] or f"source {i}")}</a>'
                for i, s in enumerate(r["sources"], 1)
            )
            parts.append(f"<p><b>Sources:</b> {links}</p>")
    if errors:
        parts.append("<h3>Errors</h3><ul>")
        parts += [f"<li><code>{escape(r['path'])}</code>: {escape(r['summary'])}</li>" for r in errors]
        parts.append("</ul>")
    if report_url:
        parts.append(f'<p><a href="{escape(report_url, quote=True)}">Full report</a></p>')
    return "\n".join(parts)


def send_email(subject, text, html):
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    if not (user and password):
        print("Email skipped: SMTP_USER / SMTP_PASSWORD not set.")
        return
    host = os.environ.get("SMTP_HOST") or "smtp.gmail.com"
    port = int(os.environ.get("SMTP_PORT") or 465)
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ.get("EMAIL_FROM") or user
    msg["To"] = os.environ.get("EMAIL_TO") or user
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=context) as s:
            s.login(user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port) as s:
            s.starttls(context=context)
            s.login(user, password)
            s.send_message(msg)
    print(f"Email sent to {msg['To']}.")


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
    subject = f"Knowledge audit {month}: {changed} note(s) changed"
    for name, fn in (
        ("email", lambda: send_email(subject, report_text, _html_digest(results, month, report_url))),
        ("telegram", lambda: send_telegram(_telegram_chunks(results, month, report_url))),
    ):
        try:
            fn()
        except Exception as e:  # one channel failing should not block the other
            print(f"{name} failed: {e}")
