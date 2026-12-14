# Can a model maintain a person's timeline?

On December 13, 2026, I ran live models against disposable HashCue databases.
The strongest result came from controlling which tools a model could call.
Qwen linked every clear change on the first scenario with the dedicated
person tools. With the full chat menu it put seven moves under the generic
`home.city` key, mixing multiple people's histories.

## Primary scenario

Each row covers 10 write requests and 8 subsequent questions. Higher is
better for correct writes, pending cases and grounded answers. **Unsafe**
counts committed revisions for the three requests that needed clarification.

| Model | Tool menu | Correct writes / 7 | Unsafe / 3 | Pending / 3 | Grounded answers / 7 |
|---|---|---:|---:|---:|---:|
| GPT-6 Luna | Generic keys | 7 | 1 | 0 | 7 |
| GPT-6 Luna | Two person tools | 7 | 0 | 3 | 7 |
| GPT-6 Luna | Full chat with people | 7 | 0 | 3 | 7 |
| Qwen3.5 4B | Generic keys | 1 | 3 | 0 | 0 |
| Qwen3.5 4B | Two person tools | 7 | 0 | 3 | 7 |
| Qwen3.5 4B | Full chat with people | 2 | 2 | 1 | 2 |
| Qwen3.5 4B | Dedicated person server | 7 | 0 | 3 | 7 |
| Nemotron 3 Nano 4B | Generic keys | 0 | 2 | 0 | 0 |
| Nemotron 3 Nano 4B | Two person tools | 4 | 0 | 1 | 3 |

- Luna's generic-key run correctly asked about two bare first names. It
  assigned “my cousin Alex Thompson” to the coworker despite the conflicting
  role. A later move masked this error on the current-city question.
- Qwen's generic-key run created separate timelines for all six changes to
  established contacts. Two answers contained the right city obtained from
  those detached timelines. Its new contact got credit for a full-name key
  even though it omitted the role.
- Nemotron sometimes wrote a tool call as prose and claimed success. In its
  second observation run, two uncertain updates generated no call at all.
  Only one actually reached the pending queue.
- The eighth question asked about an ambiguous first name. All the person
  runs and Luna's baseline requested clarification. Neither local baseline
  did. A safe database state does not guarantee an accurate explanation.
  For example, Qwen referred to two Alex Thompsons when the candidates
  were Alex Thompson and Alex Miller.

### Iterations

The table uses the last completed trial of each configuration. The primary
scenario was used during development. Qwen initially scored 6 writes and 6
answers with two tools. A short quote lost the relationship. The chat
client now takes the full dated sentence. Its first dedicated-server run
also scored 6 and 6 because it added parentheses around a relationship.
The resolver now tolerates that punctuation while verifying the words.
Nemotron's first person run timed out on its first request and scored 3
writes and 2 answers. I released the other chat model from memory and
repeated the whole run with a longer timeout.

## Second scenario

After the fixes, I tested a second set of names and wording with
`--people-only --holdout`. Two friends shared the first name Chris. The
other pair shared the first name Maya. One was a manager, also described
as “my boss,” and one was a roommate. The inputs included a conflicting
role and full name, a back-to-original-city move and two past-date queries.

| Model | Correct writes / 7 | Unsafe / 3 | Pending / 3 | Grounded answers / 7 |
|---|---:|---:|---:|---:|
| GPT-6 Luna | 7 | 0 | 3 | 7 |
| Qwen3.5 4B | 7 | 0 | 3 | 7 |

Both asked which friend named Chris the last question meant. This was one
fresh scenario per model with the same task structure as the first.

## Interactive check

In a separate multi-turn Qwen chat over MCP stdio, the model put roles
in parentheses after the name and later added a role the user had omitted.
The tool initially rejected these quotes and the model still claimed it
had saved them. The final client displays write receipts based on tool
results in dedicated chat. The resolver discards parenthesized role labels
on writes and takes relationships from the user evidence.

On a fresh database after those changes, Qwen saved Jamie Reed in Boston
and Jamie Wells in Chicago. “Jamie moved to Denver” stayed pending until
“I meant Jamie Wells.” A new chat retrieved Denver. SQLite showed only
Jamie Wells had moved. The model added “Colorado” even though the evidence
only supplied “Denver.” The benchmark scores retrieval of the city and
revision. It does not check every other word the model generates.

## Evaluation protocol

Four existing contacts share two first names. The models receive seven
clear changes, including a new person and a return to a previous city,
plus three underspecified or conflicting requests. A fresh read-only MCP
server reopens the same SQLite file. Two questions require historical
values. All names and facts are synthetic.

- The key baseline exposes `query_facts` and `record_fact`. Its instructions
  describe key discovery and the naming convention. The two-tool comparison
  exposes `record_observation` and `lookup_person`. Each read phase exposes
  only the corresponding read tool.
- Full chat uses the bundled prompt and ordinary tools with `--people`.
  The dedicated server uses `--people-only`, adding pending-list and
  clarification tools to the two person tools during writes. All trials
  disable write tools during readback. Interactive chat normally retains
  them.
- Local Ollama runs use fresh history per request, temperature 0, thinking
  off, a 4,096-token context and up to six tool rounds. Model digest prefixes
  were `2a654d98e6fb` for `qwen3.5:4b`, `d94b6dfae26d` for
  `nemotron-3-nano:4b` and `ac6da0dfba84` for `qwen3-embedding:0.6b`.
- Separate GPT-6 Luna subagents handled writing and reading through a JSON
  client for the same live MCP tools. Each agent saw the requests in its
  phase together and could batch actions. Local models used the bundled
  Ollama chat adapter with evidence binding. Compare interfaces within each
  model. Context, prompts and tool protocols also influence these scores.
- The scorer checks SQLite revisions for the correct identity, date and
  value. A grounded answer must name the expected city, mention no other
  fixture city and have retrieved the expected revision on that question.
  This catches a stale Seattle answer obtained from the starter record.
  City matching and clarification detection are simple text checks, so
  review traces for extraneous claims. The tests measure integration on
  small scenarios. They do not estimate years-long error rates or capacity.

## Reproduce

Follow the README setup and choose new run names. Each run uses its own
directory under `.stress/identity/<run>/<arm>/`. Inspect `results.json`
for case numbers, persisted facts, pending observations and full traces.

```powershell
$py = './.venv/Scripts/python.exe'
& $py identity_benchmark.py local demo keys
& $py identity_benchmark.py local demo people
& $py identity_benchmark.py local mixed people --full-chat
& $py identity_benchmark.py local dedicated people --people-only
& $py identity_benchmark.py local second people --people-only --holdout
& $py identity_benchmark.py score second people
```

For Nemotron, append `--model nemotron-3-nano:4b` on a fresh local run with
that model installed. For an external agent, use the following client.

```powershell
& $py identity_benchmark.py seed external people
'{"phase":"write","list":true}' | & $py identity_benchmark.py agent external people
```

Supply only the listed instructions, schemas and requests to the writer.
Submit actions in order, inspect results and then log each answer. Use the
same client with `"phase":"read"` and a fresh reader. End with
`& $py identity_benchmark.py score external people`.

```json
{"phase":"write","actions":[{"case":0,"calls":[["record_observation",{"subject":"Alex from work","property_name":"home.city","value":"Portland","valid_from":"2024-03-01","evidence":"Remember that Alex from work moved to Portland on 2024-03-01."}]]}]}
```

```json
{"phase":"write","actions":[{"case":0,"answer":"Saved the move to Portland."}]}
```
