"""One fresh, stateless Gemini call per note (or note section).

Each call builds its own request from scratch, so nothing carries over from
one document to the next.
"""

import json
import os
import re
import time
from datetime import date
from urllib.parse import urlparse

from google import genai
from google.genai import errors, types

import prompts

DEFAULT_MODEL = "gemini-3.8-flash"
MAX_RETRIES = 3

_client = None


def _get_client():
    # The client only holds the API key and HTTP connection; it keeps no
    # conversation state, so reusing it does not share context between notes.
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return _client


def _config(today, structured):
    kwargs = dict(
        system_instruction=prompts.SYSTEM_INSTRUCTION.format(today=today),
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.2,
    )
    if structured:
        kwargs["response_mime_type"] = "application/json"
        kwargs["response_json_schema"] = prompts.RESPONSE_SCHEMA
    return types.GenerateContentConfig(**kwargs)


def _parse_json(text):
    text = (text or "").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Fallback mode: pull the first {...} block out of the text.
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def _grounding_sources(response):
    """URLs Google Search actually returned for this call."""
    sources = []
    for cand in response.candidates or []:
        meta = cand.grounding_metadata
        for chunk in (meta.grounding_chunks or []) if meta else []:
            if chunk.web and chunk.web.uri:
                sources.append(
                    {"url": chunk.web.uri, "title": chunk.web.title or chunk.web.domain or "",
                     "cited": False}
                )
    return sources


def audit_text(body, meta, section=None, model=None, today=None):
    """Audit one block of Markdown. Returns a dict with status, content,
    summary, mental_model, sources (list of {url, title})."""
    model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
    today = today or date.today().isoformat()
    section_hint = (
        prompts.SECTION_HINT.format(index=section[0], total=section[1]) if section else ""
    )
    prompt = prompts.USER_PROMPT.format(
        topic=meta.get("topic", ""),
        learned=meta.get("learned", ""),
        last_checked=meta.get("last_checked", "never"),
        section_hint=section_hint,
        body=body,
    )

    structured = True
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            contents = prompt if structured else prompt + prompts.JSON_FALLBACK_SUFFIX
            response = _get_client().models.generate_content(
                model=model, contents=contents, config=_config(today, structured)
            )
            data = _parse_json(response.text)
            break
        except errors.ClientError as e:
            # Some models refuse JSON mode together with Google Search.
            # Retry once in plain-text mode and parse the JSON ourselves.
            if structured and e.code == 400:
                structured = False
                last_error = e
                continue
            if e.code != 429:
                raise
            last_error = e
        except (errors.ServerError, json.JSONDecodeError) as e:
            last_error = e
        time.sleep(10 * (attempt + 1))
    else:
        raise RuntimeError(f"Gemini call failed after {MAX_RETRIES} tries: {last_error}")

    status = data.get("status", "valid")
    if status not in ("valid", "edit", "rewrite"):
        status = "valid"
    content = data.get("content") or ""
    if status != "valid" and not content.strip():
        # Never replace a note with nothing.
        status, content = "valid", body

    # Model-cited URLs first, then the URLs Google Search actually returned.
    sources = [{"url": u, "title": urlparse(u).netloc, "cited": True} for u in data.get("sources") or [] if isinstance(u, str)]
    if status != "valid":
        sources += _grounding_sources(response)
    seen, unique = set(), []
    for s in sources:
        if s["url"] not in seen:
            seen.add(s["url"])
            unique.append(s)

    return {
        "status": status,
        "content": body if status == "valid" else content,
        "summary": (data.get("summary") or "").strip(),
        "mental_model": (data.get("mental_model") or "").strip(),
        "sources": unique,
    }
