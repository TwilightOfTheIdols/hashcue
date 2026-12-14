# Universal memory experiment

HashCue can use the same entry for a person, project, document, or anything else. Give it a title and content. It can have a parent, point to another entry, or have its own children. The map calls a parent a collection based on its incoming links. A pending report has an ID and a status. It stays out of search, links and confirmed reads until confirmed.

## Try it locally

```powershell
./.venv/Scripts/python.exe memory_chat.py --universal --db trial.sqlite3
./.venv/Scripts/python.exe memory_server.py --universal --db trial.sqlite3
```

Run the first command for chat or the second as an MCP stdio server. Existing MCP clients keep the classic interface by default. The new menu has three tools.

| Tool | What to send |
| --- | --- |
| `remember` | Title and content. Optional `part_of` and `references` accept IDs. The entry and its links commit together. |
| `recall` | A query for candidates. With `pending=true` this lists held reports in ID order, ignoring query. Use `after_id` to continue. |
| `read` | A memory ID. Verify the body and links before answering or editing. |

A repeat with identical title and content reuses the entry. If the same title has different content, inspect the match before submitting `edit_id` with complete replacement content. Ordinary corrections get a new version ID. Earlier IDs still open the current version. For the original, follow an outgoing `supersedes` link and open its target with `historical=true`.

Use `pending=true` for an unresolved report. Confirm only after clarification, with its `edit_id`, original title and unchanged content. The operation preserves that ID. A conflicting active title blocks confirmation. The menu does not yet provide dismissal or merging.

After many corrections, an ordinary read shows the immediate predecessor and inherited relationships. To go back further, open that predecessor with `historical=true` and follow the next link. A regression test verifies that the original parent is still visible after 100 edits even with a two-link result limit.

For a value with a timeline, pass `valid_from` at creation and on changes. Later changes use the same `edit_id` and title. Supply `corrects_id` only for a mistake in a particular revision. Read with `valid_at` for effective time and `known_at` for the knowledge cutoff. Timeline search indexes the stable title, so put the subject in it.

Opening a database with MemoryStore upgrades its schema even when serving a read-only menu. Use a copy to try it. The migration preserves old identifiers, adds ordinary memory IDs for resolver identities and open reports, and keeps the existing resolver tables and timeline index. It makes no embedding calls. Older identities remain reachable through their indexed observations. The specialized tools still manage those identities and their pending clarifications. The universal menu does not automatically match aliases, merge names, edit individual legacy sections or remove links.

## Evaluation

The retrieval check uses the existing 3,000-record fixture. It opens the fixture read-only, checks its fingerprint on a disposable copy, and passes the same question and embedding to each public MCP menu. All 54 ranked ID lists matched. Of 45 answerable questions, a relevant record ranked first on 34. All required records were in the first three on 34 and in the first five on 43. Both interfaces offered candidates on all nine unanswerable queries. Search alone cannot establish that an answer exists.

An early version ranked sections alongside primary cues and got 38/45 at five. The final version uses the classic primary cue and nickname policy. This corpus was used during development. It does not independently estimate future performance on a personal archive.

### Agent workflow

Each trial starts empty. A writer saves a documentary, two bookings, a boat and an editor. An editor corrects a room, repeats a save, records an ambiguous change and corrects a berth. A read-only client reopens the database for seven questions covering current details, an original version, relationships and an unconfirmed claim. The natural variant gives the same requests without prescribing titles, link types or a pending flag.

The harness logs tool arguments, receipts, per-step SQLite snapshots during writes and question-specific evidence. The score checks actual rows, connections, old versions, unchanged state on a duplicate and isolation of pending data. It checks expected text against both the answer and the opened records. The last question requires checking both confirmed bookings. These checks are specific to the fixture. Inspect the trace for omissions, fabricated details and unsupported conclusions.

| Trial | Saved / 5 | Connected / 3 | Edits / 4 | Supported answers / 7 | Tool calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Luna classic, natural | 5 | 3 | 3 | 7 | 35 |
| Luna universal, explicit | 5 | 3 | 4 | 7 | 32 |
| Luna universal, natural | 5 | 3 | 4 | 7 | 36 |
| Qwen classic, explicit | 2 | 0 | 1 | 0 | 71 |
| Qwen universal, explicit | 5 | 3 | 4 | 6 | 37 |
| Qwen universal, natural | 3 | 1 | 4 | 3 | 50 |

Each Luna trial used a separate GPT-6-Luna agent for each phase with the live MCP tools through a JSON client. The natural universal run connected the editor to the documentary with `part_of`. The explicit run used the requested `references`. Both connected the intended records. The scorer reports both connectivity and exact relation matches.

#### What Luna actually did in the natural run

1. The writer saved Harbor Lights as entry 1. It linked two bookings and Rina Shah to it, and stored Juniper separately.
2. The editor replaced entry 2 with entry 6. It preserved 10 am, changed the room to Studio Ash and retained the original Studio Elm entry. When a paraphrased save for Juniper returned `needs_review`, the editor read the existing entry and retried without creating a duplicate.
3. It saved the uncertain Studio Oak report as entry 7 with pending status and no links. The confirmed bookings did not change. It corrected Juniper's berth from K-182 to K-219 in entry 8, preserving entry 4.
4. The reader first tried opening the latest ID with `historical=true`, which still returns that specific version. It followed the correction link back to entry 2 and opened that ID with `historical=true` to recover Studio Elm. To answer the Studio Oak question, it read both confirmed bookings.

On classic, Luna preserved the same uncertainty in the wording of a searchable note. This satisfied the request to keep the report, but failed the stricter database isolation check. A separate replay of “Is either interview confirmed for Studio Oak?” ranked that note first on classic. On universal, the first two hits were the confirmed North and South bookings. The uncertain report was available through the pending list.

Qwen3.5 4B used local Ollama at temperature zero, 4,096 context tokens and fresh history for each request. The local chat client supplies targeted hints and narrows the menu during loops. This tests a model and its client together. The classic baseline has more tools and lacks a generic pending state. These are single runs with different execution environments, not a controlled comparison of model intelligence. The prompts and client were revised during development.

Qwen's first universal run missed the pending save and claimed success. More instructions about pending then caused it to hold a confirmed booking. In a first natural run it added unsupported documentary details and saved only two records. The final natural run saved three. It repeatedly searched for the missing South interview and editor. Both corrections succeeded, but the South booking was never there to preserve. The local client renders receipts for writes and reports missing confirmation for recognized write requests. This is a heuristic and cannot guarantee correct intent recognition.

One Qwen run saved all five entries but mixed up revision IDs and entry IDs on both edits. The final run recovered from this error after the server explained which argument to retry. It still checked the pending report without opening the two bookings. Its answer to the last question was correct but did not count as verified.

### Tool context

The writable tool definitions shrank from nine tools and 1,779 tokens to three tools and 504 tokens. The read-only menu shrank from 741 to 241 tokens. These counts use the compact JSON representation from `memory_chat.ollama_tools` with the `o200k_base` tokenizer. They exclude tool results, instructions, model reasoning and client wrappers. They measure the definition cost when included in a prompt, not total billed usage.

In the two natural Luna trials, the number of calls was nearly unchanged. Summing tokens for each compact JSON `[name, arguments]` and each raw structured response separately gave 931 + 5,548 tokens on classic and 551 + 1,525 on universal. That is about 68% less tool traffic on this workload. The count excludes all repeated conversation history and the external test driver. It is an estimate, not a measurement of Luna's internal token use.

## Reproduce

Use a fresh run name each time. Logs and trial databases are under `.stress/workflow/` and are ignored by Git. Run the fixture builder only if the corpus is missing. Model runs require local Ollama with the models listed in the README.

```powershell
./.venv/Scripts/python.exe -B -m unittest discover
./.venv/Scripts/python.exe -B holdout_data.py
./.venv/Scripts/python.exe -B agent_workflow.py retrieval rankings
./.venv/Scripts/python.exe -B agent_workflow.py local baseline --interface classic
./.venv/Scripts/python.exe -B agent_workflow.py local explicit
./.venv/Scripts/python.exe -B agent_workflow.py local natural --natural
./.venv/Scripts/python.exe -B agent_workflow.py score natural
./.venv/Scripts/python.exe -B agent_workflow.py seed luna_baseline --model gpt-6-luna --natural --interface classic
./.venv/Scripts/python.exe -B agent_workflow.py seed luna_general --model gpt-6-luna --natural
```

For an external agent, initialize with `agent_workflow.py seed example`. Pipe `{"phase":"build","list":true}` to `agent_workflow.py agent example` to get the live tools and tasks. Send actions such as `{"phase":"build","actions":[{"case":0,"calls":[["remember",{"title":"Example","content":"Example text"}]]}]}`. Log an answer with `{"phase":"build","actions":[{"case":0,"answer":"Saved."}]}`. Repeat in order for build, edit and read with a fresh participant for each phase.
