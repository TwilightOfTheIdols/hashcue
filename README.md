# HashCue

Local memory for AI assistants. HashCue saves notes in SQLite, finds them by meaning, and follows links between related memories. Corrections retain the original version.

## Try it

With Python 3.12+, uv, and Ollama installed, start Ollama and run these commands in PowerShell.

```powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
ollama pull qwen3-embedding:0.6b
ollama pull qwen3.5:4b
& ./.venv/Scripts/python.exe memory_chat.py
```

Say “Remember that my Eiffel Tower tickets are at 4 p.m.” Type `/new`, then ask “When are my tickets?”

## Connect an MCP client

Use stdio with the absolute path to the virtual environment’s Python executable as the command and the absolute path to `memory_server.py` as its first argument. Add `--db` and a database path to choose where memories are saved.

The server uses the embedding model. The chat model download is for the bundled chat demo.

## Changing facts over time

HashCue tracks **when a fact was true** and **when it was recorded** separately.
Try the example with local Ollama and a disposable SQLite database.

    ./.venv/Scripts/python.exe -B time_demo.py

In chat, try “Remember I moved to Chicago on 2019-01-01.” Then “Remember I
moved to Seattle on 2021-05-01.” Then “Remember I moved back to Chicago on
2024-08-01.” Start a new chat and ask “Where did I live on 2022-04-10?”
The bundled chat checks new dated values against quoted user text.

### MCP example

Use `record_fact` for a single changing property. Keep one stable key per
subject and property, such as `home.city` or `projects.atlas.status`.

```json
{
  "fact_key": "home.city",
  "value": "Seattle",
  "valid_from": "2021-05-01",
  "evidence": "I moved to Seattle on 2021-05-01."
}
```

Each save returns a stable `memory_id`, a distinct `revision_id`, and a
server-assigned UTC `recorded_at`. If the user later says the move was
actually June 1, call `record_fact` with the same key and value, the corrected
`valid_from`, new evidence, and `corrects_id` set to the mistaken revision ID.
A move back to Chicago is a new change. Omit `corrects_id` for that move.

| Question | Arguments to `query_facts` |
|---|---|
| Which keys exist? | `{}` |
| Where do I live now? | `{"fact_key":"home.city"}` |
| Where did I live on May 15, according to current evidence? | `{"fact_key":"home.city","valid_at":"2021-05-15"}` |
| What did you believe about May 15 before my correction? | Same query with `known_at` set to the earlier save's `recorded_at` |
| What were the periods of residence? | `{"fact_key":"home.city","view":"timeline"}` |
| What did I originally report, including mistakes? | `{"fact_key":"home.city","view":"history"}` |

- All views accept `known_at`. For point queries, `valid_at` defaults to
  `known_at`, which defaults to now. Lists take `limit` and `offset`. Reuse the
  returned `known_at` to keep pages consistent across writes.
- Use dates for midnight UTC, or timestamps with an explicit offset such as
  `2021-05-15T09:30:00-05:00`. Starts are inclusive. A value ends at the next
  change or its optional exclusive `valid_until`, whichever comes first.
  A gap returns `unknown`. An expired value never revives a previous one.
- A late report fits between known changes. Repeating the same start, value
  and end is idempotent. Different values at the same start require an
  explicit correction. A correction replaces the full assertion, including
  its optional end date, while retaining the original in history.
- Ordinary `recall` searches the stable subject and nicknames of currently
  active facts. Only the subject is embedded on first save. Use `query_facts`
  to discover historical or future keys and inspect their values. A dated
  `read_memory` also accepts `valid_at` and `known_at`. Links to subjects are
  live. Cite the specific `revision_id` when quoting a fact.
- The schema adds two tables when the database opens. Existing notes and
  their `historical=true` reads are unchanged. Ordinary notes have no inferred
  timeline. Use `remember` for those notes and `record_fact` for dated changes.

## Grounding and corrections

- Pass optional `required_anchors` to `recall` for exact IDs from the question.
  HashCue prioritizes literal compound IDs before checking up to ten candidates.
  For example, `RC-17` matches `RC-17.` at the end of a sentence and excludes
  `RC-17.3`, `RC-17-A` and `OLD-RC-17`. All anchors must occur in the same
  current record. A missing match only rules out the candidates checked.
  Use facets for paraphrased clues. Read the record before using it as a source.
  The bundled chat forwards a single explicit identifier such as RC-17 when
  it appears in both the user question and the model's recall query.
- For possible_duplicate, read the closest current record and correct it if
  the new fact replaces it. For distinct events, retry with save_if_similar=true,
  distinct_from_memory_id, and a factual distinction.
- For whole-memory corrections, pass the full updated body and a fresh description
  if you want a compact search summary. Omitting the description indexes the
  updated content directly. Omitting sections carries forward current sections.
  Each section label must remain unique within its parent, ignoring case.
- Old nicknames and live links follow a whole-memory replacement even when
  attached to intermediate section edits. Use `historical=true` with the old
  IDs to retrieve the exact earlier version. Corrections that would collapse
  a containment path into a cycle are rejected.

## Verification

Run the offline tests followed by the live stdio smoke test.

    ./.venv/Scripts/python.exe -B -m unittest discover -v
    ./.venv/Scripts/python.exe -B test_memory_safety.py --live

The live test uses local Ollama and a disposable database. To run the larger
synthetic benchmark, build the corpus with `holdout_data.py` once, then run
`retrieval_round.py --retrieval-only`. Omit the flag to test chat answers too.
The answer report lists candidate IDs, records actually read, historical
reads, and answer matches separately. A passing chat case requires both the
expected answer and reads of the required evidence.

The in-memory indexes assume append-only writes through HashCue. Restart the
server after replacing the SQLite file or making manual changes outside the API.

## Portfolio demo

[Run the synthetic recall demo and see the measured results](docs/portfolio-demo.md).
