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

### Try automatic memory

Try the [fine-tuned MiniLM flag](docs/local-gate.md) with `--local-gate DIR`.
It runs on CPU and lets the chat model decide which facts to save.

The [experimental Jev-Style flag](docs/memory-gate.md) can prompt the answering
model to consider a save. Only the model can call the MCP tools. The flag is off by default.

The [optional chat harness](docs/automatic-memory.md) can recall context and save
user statements without a tool call from the answering model. Use a separate
trial database while evaluating what gets saved.

    ./.venv/Scripts/python.exe memory_chat.py --auto-memory --db auto-trial.sqlite3

Try “My sailboat is called Hazel. Suggest a one-word description.” Then enter
`/new` and ask “What is my sailboat called?” Use `/private TEXT` for an isolated
turn or `/memory TEXT` to use the universal MCP tools explicitly. Other MCP
clients continue to control their own memory calls.

### Try the manual tools

To try [universal memory](docs/universal-memory.md) with a separate database, run

    ./.venv/Scripts/python.exe memory_chat.py --universal --db trial.sqlite3

The experimental menu has three tools. Agents can save, link, revise and
retrieve entries without assigning categories. The benchmark checks saved
rows and links separately from search rankings and agent answers.

In the [Luna handoff trial](docs/life-results.md), agents built two empty
archives through four sessions each. New dated universal entries now index
their values for semantic search. See [indexing existing entries](docs/universal-memory.md#searching-revisions)
for older databases.

Before creating a new memory, universal `remember` checks for existing
subjects. A [review response](docs/universal-memory.md#reviewing-a-proposed-save)
returns up to three candidates and leaves the archive unchanged. The agent
can reuse an ID, edit the existing memory, or confirm a separate entry.

The [embedding experiments](docs/embedding-trials.md) compare Qwen3 0.6B and
4B on search, duplicate detection, and edits using synthetic data.
The [transfer evaluation](docs/transfer-evaluation.md) tests new languages,
rescheduled events, reused codes, insertion order and a three-agent handoff.

## Explore the memory map

Run the fictional example, then open [the local map](http://127.0.0.1:8770/).

    ./.venv/Scripts/python.exe -B memory_map.py --demo

Stop with Ctrl+C. To inspect an existing HashCue file, replace the example
path below with its location. The viewer opens SQLite read-only, with no
schema changes or model calls. Refresh the browser to pick up new writes.

    ./.venv/Scripts/python.exe -B memory_map.py --db memory.sqlite3

Drag the background to pan, scroll to zoom, and drag nodes to rearrange
them for this session. Press `/` to search and `F` to fit. Select a node for
its content, connections and history. **Focus on memory** isolates immediate
neighbors. Use **List** to browse disconnected records.

- A whole memory keeps one point through edits. Select a version in the
  inspector to read it. **Display** filters current, pending and scheduled entries.
- Open **Now** to choose an effective date and a knowledge cutoff independently.
  Dates start at midnight UTC. **Reset to now** restores the snapshot.
- `M-001` denotes memory ID 1. Older databases without universal IDs and
  the demo can still show legacy person and observation IDs.
- Live relationships follow corrections. A citation marked with an `R-` number
  opens the pinned revision. Revision numbers are local to a memory.
  Section links appear between their parent records with section numbers on hover.
  Proximity has no semantic meaning.
- Example coordinates are curated. The graph groups connected memories and
  draws up to 600 points at a time, prioritizing the selected neighborhood.
  Search includes the whole snapshot. List respects the active filters. Very
  large stores can be slow because all text and revisions load into memory.

For a standalone snapshot, append `--export my-map.html` with a new filename.
**Keep private exports private.** The HTML embeds the database text,
including prior revisions and unresolved reports. The local server only
listens on loopback. Other local processes can access it while it runs.

See [the simulated year](docs/year-simulation.md) for a longer test with
Luna agents and daily journal imports.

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
- The schema adds fact and identity tables when the database opens. Existing notes and
  their `historical=true` reads are unchanged. Ordinary notes have no inferred
  timeline. Use `remember` for those notes and `record_fact` for dated changes.

## Dated facts about people (experimental)

For a dedicated person-memory client, run

    ./.venv/Scripts/python.exe -B memory_chat.py --people-only --db people-demo.sqlite3

Try “Remember that my coworker Alex Reed moved to London on 2024-01-01.”
Then “Remember that Alex from work moved to Oslo on 2024-04-01.”
Type `/new` and ask “Where did Alex Reed live on 2024-03-01?”

The same `--people-only` flag on `memory_server.py` exposes four MCP tools.
With `--read-only` it exposes just `lookup_person`. Use `--people` for a
mixed menu alongside ordinary notes and generic facts. In the
[model benchmark](docs/identity-benchmark.md), a small model frequently
used generic keys for other people when both write paths were available.

- `record_observation` accepts a quoted subject, `property_name` (one of
  `home.city`, `employer`, `job.title`), value, `valid_from` (YYYY-MM-DD)
  and evidence. Include the name, relationship, value and date in one
  sentence. The chat client binds that sentence from the user message.
  Other clients must supply trustworthy evidence.
- A full name can create a person. A first name with a recognized role
  can match one existing person. A bare first name, multiple matches or
  conflicting roles leave the observation pending. The server assigns
  internal keys and keeps pending statements out of fact queries.
- `pending_observations` lists open requests. After the user clarifies,
  call `resolve_observation` with the returned `observation_id`, the
  intended known person's full name as `subject` and the quoted
  `clarification`. The original event date is preserved.
- `lookup_person` accepts a subject, property name and optional `valid_at`
  and `known_at` dates. The model can use a full name or a name and role.

The prototype assumes unique normalized full names and one stable role
per person. It uses a short English relationship vocabulary. Different
people with identical names, changing relationships, compound statements,
unseen aliases and misspellings can lead to missed or incorrect matches.
Existing free-form keys stay separate. Person observations currently
support new changes and retries only, with no correction or merge tool.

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
