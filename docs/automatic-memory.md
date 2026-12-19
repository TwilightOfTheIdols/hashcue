# Automatic memory in the chat client

With `--auto-memory`, the bundled client looks up notes before answering and can save a sentence from your message afterward. Other MCP clients choose their own tool calls.

    ./.venv/Scripts/python.exe memory_chat.py --auto-memory --db auto-trial.sqlite3

Try “My sailboat is called Hazel. Suggest a one-word description.” Then enter `/new` and ask “What is my sailboat called?”

## What gets saved

The client searches with Qwen3 Embedding 0.6B and reads up to two current notes. A match needs a cosine score of at least 0.45 or an exact nickname. An earlier version can match the query even though the client opens the current one.

The answer model gets up to 320 characters per note as untrusted JSON for this turn. It has no tools on this path. The chat history keeps your message and the answer, which may repeat details from the notes.

After answering, the local chat model looks at your last message and picks at most one sentence. The client saves the original sentence as an ordinary note and uses its first 80 characters as the title. It finishes the save and prints a receipt before handling your next input, even `/new` or `/quit`. If you interrupt the process, it can lose that work.

If a save needs review, the client leaves the database alone. It can still miss a duplicate. Use `/memory TEXT` to inspect or edit notes through the universal tools. Direct save requests and recognized questions about what the assistant knew on a date also use those tools.

## Privacy and limits

- `/private TEXT` sends one isolated message to the local model. It skips tools, memory and chat history. Terminal and model server logs are separate.
- `/new` clears the chat. Saved notes stay in SQLite. Restart without `--auto-memory` to turn off capture.
- The client skips question-only messages, inputs over 2,000 characters and some opt-outs, secrets, examples and speculation. Selected sentences can be up to 500 characters. Filters can miss sensitive text, especially outside English. Start with a separate trial database.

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
