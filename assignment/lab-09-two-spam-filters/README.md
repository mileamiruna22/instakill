# Week 9 — Tool calling and two spam filters

This directory is the complete Week 9 package to post on Classroom.

## What must be delivered before the next lecture

1. **Lab (run-only)**: [`lab-09-two-spam-filters/`](./lab-09-two-spam-filters/): nothing to write, you run it. It shows a local LLM with structured output against a specialist spam model, measured on the same posts. You reuse its ideas (and may reuse its code) in InstaKill.
2. **InstaKill**: a *Make it funnier* feature backed by your local LLM, and spam flagging with **both** filters behind one interface (details below). Create a demonstrable commit/tag.

## Required resources

- [LM Studio: tool use](https://lmstudio.ai/docs/developer/openai-compat/tools) or [Ollama: tool calling](https://docs.ollama.com/capabilities/tool-calling)
- [OpenAI chat completions API reference](https://platform.openai.com/docs/api-reference/chat/create) (the format your local server imitates; you do not call OpenAI)
- [Pydantic: JSON schema](https://docs.pydantic.dev/latest/concepts/json_schema/)
- [FastAPI: handling errors](https://fastapi.tiangolo.com/tutorial/handling-errors/)

## Compute policy

Everything must work on a laptop without a GPU. No hosted or paid API. Do not commit model files. If a laptop cannot run any local model, the team uses a teammate's machine for the demo; the **tests never need a model**.

## InstaKill requirement

Work in the repository your team started in Week 1 and keep everything from Weeks 1–7.

### Configuration

Read from environment variables, never hardcoded, and document them in the README:

| Variable | Meaning |
|---|---|
| `LLM_URL` | full URL of the chat completions endpoint |
| `LLM_MODEL` | model name sent to the server |
| `LLM_TIMEOUT_SECONDS` | default `30` |
| `SPAM_FILTER` | `classifier`, `llm` or `off` |

### 1. `POST /funnyfy`

```text
request:   {"text": "<1..500 characters>"}
response:  {"original": "...", "rewritten": "...", "style": "pun|sarcasm|absurd", "model": "..."}
```

- The model must answer through a tool, `propose_rewrite(rewritten_text, style)`, whose parameters are generated from a Pydantic schema. `rewritten_text` is 1..500 characters.
- It returns a **suggestion**. It saves nothing: the user decides whether to post it.
- Errors: `422` for invalid input; `503` when the LLM server is unreachable or too slow; `502` when, after one retry, there is still no valid tool call. No stack traces in responses.

### 2. Spam flagging

- One interface, for example `SpamFilter.check(text) -> verdict`, with two implementations: `classifier` (`mshenoda/roberta-spam`) and `llm` (the structured-output request from the lab; `/funnyfy` is where you use **tool calling**). The API code must not know which one is active.
- `POST /posts` and a `PATCH /posts/{id}` that changes the content store a `spam_status`: `ok`, `spam` or `unchecked`. Return it with the post.
- A post is **flagged, never rejected**. Do not change `GET /feed` or `GET /search`: your Week 7 evaluation must stay reproducible.
- If the filter fails (server down, model missing, invalid answer) the post is still created, with `unchecked`.
- Seeded posts are `unchecked`; the seeder must not call a model.

### 3. `POST /moderation/check`

Runs **both** filters on a text, saves nothing, and returns each verdict with its latency in milliseconds (the LLM one also with category and reason). A filter that fails returns a `null` verdict; the other one still answers.

### 4. Tests

`pytest`, one command, with **fake** LLM and classifier objects injected. No network, no model download.

- `/funnyfy`: success, timeout (`503`), plain-text answer (`502`), invalid arguments (`502`), empty text (`422`).
- `POST /posts`: flagged post, normal post, failing filter gives `unchecked`.
- Prompt injection: a post that contains instructions to the model cannot change anything except its own verdict. State in one sentence why your design guarantees this.
- Your Week 1–7 tests must still pass.

### 5. `docs/moderation.md`

At most one page: which filter is your default and why, with your numbers (quality on the lab's posts, latency, memory); what happens when it fails; one attack you know it does not resist.

Update `docs/api-contract.md` with the new endpoints and the `spam_status` field.

### Optional, not graded for polish

- A *Make it funnier* button on a minimal page: disable it while waiting, replace the text with the suggestion, offer undo, show errors quietly. Treat the model's output as untrusted text (never insert it as HTML).
- **Bonus:** give `/funnyfy` a second tool, `get_recent_posts(limit)`, that **your application** executes (only for the current user) before sending the result back to the model, so the rewrite matches the author's style. This is the full tool-calling loop from the Week 8 lecture.

Do **not** add agent or LLM frameworks, delete or hide posts automatically, or let the model choose which user's data it reads.

## Structure

```text
assignment/
├── README.md
└── lab-09-two-spam-filters/
    ├── README.md
    └── week09.ipynb
```
