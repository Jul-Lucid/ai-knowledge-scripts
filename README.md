# ai-knowledge-scripts

Monthly AI audit of a personal knowledge base. Once a month, every note is
checked against the web by Gemini (with Grounding with Google Search). Obsolete
notes are fixed in place or rewritten, a report is committed, and a digest of
what changed, and the new mental models, is posted as a GitHub issue in the
notes repo (GitHub emails it to you) and sent by Telegram. No email password
is needed anywhere.

This repo is **public and holds only code**. Notes live in a separate
**private** repo (`Jul-Lucid/ai-knowledge-notes`). The audit runs inside the
private repo's own GitHub Actions, so notes never come here.

## How it works

```
ai-knowledge-notes (private)                ai-knowledge-scripts (public)
.github/workflows/monthly-audit.yml  ──▶    .github/workflows/audit.yml (reusable)
  cron, 1st of the month                      checks out the notes repo + these scripts
                                              runs audit/main.py
```

For each note under `notes/**/*.md`:

1. `main.py` reads it. Notes over 30,000 characters are split by `#`/`##` heading.
2. `gemini.py` makes **one fresh, stateless call per note (or part)**, with
   Google Search grounding and a JSON response: `status` (`valid` / `edit` /
   `rewrite`), `content`, `summary`, `mental_model`, `sources`.
3. `apply.py` writes the new content, sets `last_checked`, adds cited sources to
   the frontmatter, writes `reports/YYYY-MM.md`, and commits. **Git history is
   the undo**: revert the audit commit to roll back.
4. `notify.py` opens a GitHub issue in the notes repo with the digest, assigned
   to the repo owner so GitHub emails it, and sends it by the Telegram Bot API,
   with sources linked.

Images under `assets/` are not sent to the model. Image references in notes are
kept as they are.

## Notes repo layout

```
ai-knowledge-notes/
  notes/            # Markdown notes, any sub-folders
    llms/context-windows.md
  assets/           # images referenced from notes
  reports/          # written by the audit (2026-12.md, ...)
  .github/workflows/monthly-audit.yml
```

Each note starts with YAML frontmatter:

```yaml
---
topic: Context windows of frontier LLMs
learned: 2024-03-10
last_checked: 2024-03-10
sources:
  - https://example.com/article
---
```

See [templates/example-note.md](templates/example-note.md).

## Setup

### 1. Add the caller workflow to the notes repo

Copy [templates/monthly-audit.yml](templates/monthly-audit.yml) to
`.github/workflows/monthly-audit.yml` in `ai-knowledge-notes`. It runs at
06:00 UTC on the 1st of each month and can be started by hand from the
Actions tab (with an optional dry run).

In the notes repo, under **Settings → Actions → General → Workflow
permissions**, choose **Read and write permissions** so the audit can commit
and open the digest issue with the repo's own `GITHUB_TOKEN`. No personal
access token or password is needed.

To get the digest by email, make sure GitHub emails you about the notes repo:
- In [notification settings](https://github.com/settings/notifications), under
  **Participating, @mentions and custom**, tick **Email**. The digest issue is
  assigned to you, which counts as participating.
- Optional: on the notes repo, click **Watch → All Activity** to be notified of
  every audit issue even if you are not assigned.

### 2. Add secrets to the notes repo

**Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Required | What it is |
| --- | --- | --- |
| `GEMINI_API_KEY` | yes | From [Google AI Studio](https://aistudio.google.com/apikey). Grounding with Google Search is billed per query beyond the free tier. |
| `TELEGRAM_BOT_TOKEN` | for Telegram | Create a bot with [@BotFather](https://t.me/BotFather). |
| `TELEGRAM_CHAT_ID` | for Telegram | Send your bot a message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`. |

If the Telegram secrets are missing, Telegram is skipped. The GitHub issue
needs no secret.

### 3. Try it

Run the workflow by hand with **dry_run** ticked: it prints the proposed
changes in the log and writes nothing. Then run it without dry run.

## Run locally

```bash
git clone https://github.com/Jul-Lucid/ai-knowledge-scripts
pip install -r ai-knowledge-scripts/requirements.txt
cd ai-knowledge-notes
export GEMINI_API_KEY=...

# preview one folder, change nothing
python ../ai-knowledge-scripts/audit/main.py --only "llms/*.md" --dry-run

# full run: edit notes, write report, commit, no digest
python ../ai-knowledge-scripts/audit/main.py --no-notify
```

Options: `--model` (default `gemini-4-argon`, or `$GEMINI_MODEL`),
`--only GLOB`, `--dry-run`, `--no-notify`, `--no-commit`, `--push`.

## Choosing a model

The default is `gemini-4-argon`, Google's flagship reasoning model, because
judging whether knowledge is obsolete needs strong reasoning, and a monthly run
over a few notes costs little. For a cheaper run use `gemini-3.8-flash` or
`gemini-3.5-flash-lite`. Change it with the `model:` input in the caller
workflow, or `--model` / `$GEMINI_MODEL` locally. Current names are listed at
<https://ai.google.dev/gemini-api/docs/models>.
