# Automatic memory in the local chat client

HashCue still exposes an MCP server. The optional harness runs in the host that receives the user's messages. Enabling it in the bundled chat client has no effect on other clients connected to HashCue.

    ./.venv/Scripts/python.exe memory_chat.py --auto-memory --db auto-trial.sqlite3

This mode uses the universal database, local Ollama, the configured chat model and Qwen3 Embedding 0.6B. The default manual chat and MCP tool schemas are unchanged.

## One turn

1. The host runs the same semantic search and exact identifier checks as universal recall. It uses the first two candidates with cosine scores of at least 0.45 or exact nickname matches. It reads the current state, truncating each body to 320 characters. A historical match can lead to the current state.
2. The host appends untrusted JSON data to the current prompt only. The answer model has no tools on this path. The chat history keeps the original message and answer. The answer itself may repeat retrieved details.
3. After the answer the host schedules a local extraction call while waiting for the next input. The model sees only the latest user message and selects zero or one numbered sentence. The host derives the title from the first 80 characters and stores the original sentence as an ordinary note. It never saves model-written prose or gives the extractor authority to edit or merge.
4. The host finishes this work and displays any save or review receipt before processing the next input, including `/new` and `/quit`. A fast next turn can wait for the background work. Interrupted processes have no durable queue.

For a possible duplicate or change, the normal review guard can block the save. No override or pending record is created automatically. Use `/memory` followed by an explicit request to inspect or update an existing memory. A missed match can still produce a separate record. Earlier dates, complex histories, links and pending items are best handled explicitly. Direct save requests and recognized knowledge-cutoff questions also use the MCP path.

## Privacy and limits

- Use `/private TEXT` to send a message to the local answer model with no prior chat, tools, HashCue lookup, capture or addition to chat history. This does not control terminal history or the model server's own logging.
- `/new` clears conversation context only. Stored memories remain in the database. Restart without `--auto-memory` to turn off automatic behavior.
- The host skips questions-only messages, long inputs over 2,000 characters and some opt-outs, secrets, examples and speculative language. Sentence selection is limited to 500 characters. These filters are imperfect, especially outside English. A false positive can persist across chats. Use synthetic data or an isolated trial database first.
- The two-result limit and score threshold are initial choices. A weak match can still be irrelevant. Ordinary automatic turns cannot open more history. The CLI remains the only host wired to these hooks.

## Local experiment

The follow-up [year-long simulation](passive-year.md) covers corrections, repeated events and unrelated people sharing names. The six-fact result below did not hold up as the database grew.

Run `python automatic_trial.py manual`, `python automatic_trial.py auto` and `python automatic_trial.py holdout` separately. Each command uses a new temporary SQLite database. The [trial](../automatic_trial.py) prints synthetic traces and stored rows. The paired runs use fresh conversation histories for every message, a shared database per run, and local Qwen3.5 4B. No request asks the model to save the six target facts.

| Measure | Manual universal MCP | Automatic harness |
| --- | ---: | ---: |
| Intended facts saved | 0/6 | 6/6 |
| Control messages saved | 0/6 | 0/6 |
| Fresh answers containing the right detail | 0/6 | 6/6 |
| Answer-model prompt / generated tokens | 36,676 / 2,320 | 1,605 / 2,258 |
| Extraction prompt / generated tokens | 0 / 0 | 1,428 / 42 |

Counts come from Ollama's prompt and generation counters over 18 turns per mode. The manual client supplied schemas and sometimes made repeated calls. The automatic answer model had no tools. These counts exclude embeddings and do not predict costs for other hosts. The commute answer also mentioned an unrelated travel preference.

An initial version saved a hypothetical plan and a fictional vineyard. The final version skips some indirect wording, so the paired set is development data. A separate 16-message capture test saved all eight desired facts and one of eight controls, a temporary detail about having ten minutes before lunch. That follow-up tested selection only. The sample is too small to establish long-term precision or reliable handling of corrections.
