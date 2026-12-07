# Moderation and local models

## Filter choice

`SPAM_FILTER=classifier` is the default. The specialist model is a focused,
CPU-only binary classifier, does not depend on a running chat server, and has
a small verdict surface; the alternative LLM can explain its result and adapt
to the lab's spam definition. Change the setting to `llm` to use the structured
local-model response for new and edited posts, or `off` to store them as
`unchecked`. `/moderation/check` always attempts both filters.

## Quality, latency, and memory

The Week 09 notebook was run locally in full CPU mode: all 76 fixed posts and
a seeded sample of 100 UCI SMS messages. The specialist model loaded from
cache in offline mode. For the LLM comparison, `LLM_MODEL` was overridden to
the local Ollama model `qwen2.5:1.5b`; this does not change the application's
configured model.

| Dataset | Filter | Precision | Recall | F1 | Unknown | Median latency |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Fixed posts (76) | Dummy baseline | 0.00 | 0.00 | 0.00 | 0 | 0 ms |
| Fixed posts (76) | Specialist | 1.00 | 0.83 | 0.91 | 0 | 89 ms |
| Fixed posts (76) | Local LLM | 1.00 | 0.44 | 0.61 | 0 | 4,009 ms |
| UCI SMS (100) | Dummy baseline | 0.00 | 0.00 | 0.00 | 0 | 0 ms |
| UCI SMS (100) | Specialist | 1.00 | 1.00 | 1.00 | 0 | 90 ms |
| UCI SMS (100) | Local LLM | 0.86 | 0.75 | 0.80 | 0 | 4,001 ms |

The fixed posts contained 36 spam and 40 ham examples. The specialist missed
6 spam posts; the LLM missed 20, including scams, engagement bait, and
prompt-injection examples. The SMS sample contained 8 spam and 92 ham messages;
the specialist classified all correctly, while the LLM had 2 false negatives
and 1 false positive. These results are specific to the notebook's datasets
and local models. The specialist model has 125M parameters. The lab's roughly
500 MB figure describes its initial download, not measured runtime memory.

The classifier is the default because it can operate without a running LLM
server and was more accurate and faster on both full notebook evaluations.
The test suite injects fakes and makes no network calls or model downloads.

## Failures and security boundary

If the selected filter cannot load or return a valid result, create/edit still
succeeds and stores `spam_status: "unchecked"`; filter errors are logged.
`/moderation/check` returns a `null` verdict for the failed filter and keeps
the other filter's verdict. `/funnyfy` is different: it is a requested
suggestion, so server failures return `503` and invalid tool calls return
`502` after one retry.

Post text is sent to the LLM as an untrusted user message, and the spam request
has a system instruction plus a Pydantic-generated structured-output schema.
There are no moderation tools or model-controlled application actions, so
prompt injection can at most influence that text's own moderation verdict;
it cannot read other posts, change stored content, or alter the feed/search
logic. This does not prevent an attacker from disguising spam with misspellings,
images, or other content the text-only filters cannot inspect.
