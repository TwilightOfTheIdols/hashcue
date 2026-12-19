# Classic tools

Run `memory_server.py` or the bundled chat without `--universal` for separate tools for notes and dated facts.

```powershell
& ./.venv/Scripts/python.exe memory_chat.py
```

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
- Opening a database adds the fact and identity tables. Use `remember` for
  ordinary notes and `record_fact` for dated changes.

## Dated facts about people (experimental)

For a dedicated person-memory client, run

    ./.venv/Scripts/python.exe -B memory_chat.py --people-only --db people-demo.sqlite3

Try “Remember that my coworker Alex Reed moved to London on 2024-01-01.”
Then “Remember that Alex from work moved to Oslo on 2024-04-01.”
Type `/new` and ask “Where did Alex Reed live on 2024-03-01?”

The same `--people-only` flag on `memory_server.py` exposes four MCP tools.
With `--read-only` it exposes just `lookup_person`. Use `--people` for a
mixed menu alongside ordinary notes and generic facts. In the
[model benchmark](identity-benchmark.md), a small model frequently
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
- For `possible_duplicate`, read the closest current record and correct it if
  the new fact replaces it. For distinct events, retry with `save_if_similar=true`,
  `distinct_from_memory_id`, and a factual distinction.
- For whole-memory corrections, pass the full updated body and a fresh description
  if you want a compact search summary. Omitting the description indexes the
  updated content directly. Omitting sections carries forward current sections.
  Each section label must remain unique within its parent, ignoring case.
- Old nicknames and live links follow a whole-memory replacement even when
  attached to intermediate section edits. Use `historical=true` with the old
  IDs to retrieve the exact earlier version. Corrections that would collapse
  a containment path into a cycle are rejected.
