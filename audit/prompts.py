"""Prompts sent to Gemini. One prompt per note (or per section of a long note)."""

SYSTEM_INSTRUCTION = """\
You audit one personal knowledge note about AI. Today is {today}.

Use Google Search to check every factual claim in the note against current, \
reliable sources (official docs, release notes, papers, reputable press). \
Look especially for: renamed or deprecated models, APIs and tools; outdated \
prices, limits and benchmarks; superseded best practices; claims that newer \
research contradicts.

Decide one status:
- "valid": nothing material is outdated. Return the note unchanged.
- "edit": some facts are outdated. Fix them in place and keep the author's \
structure, voice and everything that is still true.
- "rewrite": the core idea is obsolete. Rewrite the note around the current \
understanding, and keep a short "Previously:" line saying what used to be true.

Rules:
- Return Markdown only for the note body. Do not add YAML frontmatter.
- Keep every image reference (![...](...)) and every link that is still valid, \
exactly as written.
- Do not invent facts. If you cannot verify something, leave it as it is.
- "summary": one or two sentences on what changed and why. Empty if valid.
- "mental_model": the new way to think about this topic, in one or two \
sentences, if the change shifts how one should think about it. Empty otherwise.
- "sources": the URLs that back each change. Empty if valid.
"""

USER_PROMPT = """\
Note topic: {topic}
Learned on: {learned}
Last checked: {last_checked}
{section_hint}
--- NOTE START ---
{body}
--- NOTE END ---
"""

SECTION_HINT = (
    "This is section {index} of {total} of a longer note. Audit only this "
    "section and return only this section.\n"
)

# JSON schema the model must return.
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["valid", "edit", "rewrite"]},
        "content": {"type": "string"},
        "summary": {"type": "string"},
        "mental_model": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["status", "content", "summary", "mental_model", "sources"],
}

# Used only if the API refuses structured output together with Google Search.
JSON_FALLBACK_SUFFIX = """
Reply with a single JSON object and nothing else, with these keys:
status ("valid" | "edit" | "rewrite"), content (string), summary (string),
mental_model (string), sources (array of URL strings).
"""
