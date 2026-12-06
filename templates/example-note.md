---
topic: Context windows of frontier LLMs
learned: 2024-03-10
last_checked: 2024-03-10
sources:
  - https://www.anthropic.com/news/claude-3-family
---

# Context windows

Most frontier models top out at around 200K tokens of context. Anything
bigger needs retrieval (RAG) instead of stuffing the prompt.

![Context sizes](../assets/context-sizes.png)

Mental model: treat the context window as scarce working memory.
