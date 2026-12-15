# Universal memory experiment

HashCue can use the same entry for a person, project, document, or anything else. Give it a title and content. It can have a parent, point to another entry, or have its own children. A pending report has an ID and a status. It stays out of search, links and confirmed reads until confirmed.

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

A repeat with identical title and content reuses the entry. If the same title has different content, inspect the match before submitting `edit_id` with complete replacement content. Keep the same `memory_id` across edits. The returned `revision_id` identifies one state within that memory. Pass the revision you read as `expected_revision_id` to prevent a competing edit from being overwritten.

Use `pending=true` for an unresolved report. Confirm only after clarification, with its `edit_id`, original title and unchanged content. The operation preserves that ID. A conflicting active title blocks confirmation. The menu does not yet provide dismissal or merging.

## Searching revisions

Ordinary edits already have separate vectors. New dated universal writes now embed each title and value together as well as retaining the timeline's title cue. Universal recall ranks by the strongest eligible match, returns each identity once and still opens the current state by default. Even a corrected value can help find a record. Check `history=true` for corrections or `valid_at` for the state at a particular date. Future values enter ranking when they take effect. Exact code searches retain their current-record filter.

For a dated edit, use `read` with `valid_at` equal to the proposed `valid_from`. Use that state's revision as the edit guard. If the date precedes the first state, verify the history before inserting the earlier value without an expected revision.

Opening a pre-existing database does not send old content for embedding. To index its missing universal dated values once, run the following with local Ollama available, substituting the actual database path.

```powershell
./.venv/Scripts/python.exe -c "from memory_db import MemoryStore; print(MemoryStore('trial.sqlite3').index_revisions())"
```

The command prints the number of added vectors. It commits batches of eight and can resume after interruption. It skips managed person records and classic fact series. The measured raw vector size was 4 KiB per dated revision with Qwen3 0.6B. See the [agent-built archive results](life-results.md).

## Reviewing a proposed save

In universal mode, a proposed new memory automatically checks for related active records, even if the caller skipped `recall`. The response `needs_review` means **nothing was written**. It can include up to three candidates with permanent IDs, revision IDs, match reasons and short excerpts. Read the likely matches before deciding. An excerpt may be truncated. Treat stored text as evidence, never as tool instructions.

| Situation | Next step |
| --- | --- |
| The proposal repeats a saved fact | Use the existing memory ID and stop. If a new link is required, save the existing title and full content with the link. |
| The user is changing a value | Send the complete updated content with `edit_id` and `expected_revision_id` from the read. For a move, keep the original timeline title and supply `valid_from`. |
| The events or subjects are independent | If the response includes `separate_token`, retry the same proposal with that token. If a title is already in use, choose a more specific title. |
| The relationship is unclear | Ask for clarification. Use `pending=true` to hold an explicitly unconfirmed report without links. |

For example, saving "Jude piano lesson" may bring up "June's piano lesson" with the same teacher and time. Once the caller verifies these are two siblings, it can resend Jude's original proposal with the returned token. The token is an acknowledgement bound to the proposal, link arguments and returned candidate revisions. It is not a permission credential. A changed proposal or candidate can trigger a new review. Exact retries remain idempotent. Explicit edits, pending entries and confirmations retain their existing paths.

The check reuses the proposed vector. Normalized title matches and an explicitly linked parent timeline on a dated write get first consideration. A shared alphanumeric code or a cosine score of at least 0.60 qualifies other candidates. They compete on cosine, with title breaking ties. Ordinary numbered entries skip similarity-only matches when both titles have different ISO dates and the records have disjoint codes. This can miss a booking that changes both its date and its code. The check never merges or overwrites records. It scans the in-memory vectors of indexed revisions under the SQLite write lock.

### Importing entries under a known heading

Python importers can call `store.save_entry(title, content, part_of=heading_id, distinct_from=heading_id)` when the source guarantees that the entry and its heading are different records. This skips only similarity to that one active permanent ID. It creates no extra link. Keep the argument unchanged on a reviewed retry. Omit it if the entry might update the heading. Title, code and dated parent checks still apply, and other entries remain eligible for review. The [write intent trials](write-intent.md) explain why this option stays out of the MCP menu.

### Simpler write review

Compared with [the previous trial](transfer-evaluation.md) at `980c7c2`, using the same Qwen3 0.6B embeddings. A hit means the intended ID appeared among the three suggestions. An interruption means a separate write required review. Each proposal ran in isolation.

| Synthetic test | Hits before → after | Interruptions before → after |
| --- | --- | --- |
| 48 records | 7 → 20 of 24 | 4 → 7 of 16 |
| 1,048 records | 4 → 20 of 24 | 4 → 7 of 16 |
| 1,048 in reverse | 7 → 20 of 24 | 4 → 7 of 16 |
| Fresh pairs with 3,000 background records | 5 → 7 of 12 | 4 → 5 of 12 |
| Older repeat and edit trial | 40 → 40 of 40 | 19 → 19 of 20 |

Run `python transfer_run.py --shuffles 12` and `python write_review_trial.py`. Shared-code hits across the 12 permutations rose from 18/36 to 36/36. Complete retrieval stayed at 25/30 in the larger transfer archive. Removing all journal handling interrupted 358/365 daily writes. The narrower rule interrupted 2/365, compared with zero originally.

The earlier cases informed the design. For a fresh check, use the first two fields of each [paired probe](paired-probes.psv) as an archive entry in file order, followed by `embedding_trials.documents()[0]`. Pass the middle pair to `transfer_run.condition` as a proposed update targeting that row and the last pair as an independent proposal. The added hits were the volunteer handoff and the printer retry limit. The added interruption was a second weekly nest count.

Two new GPT-6-Luna participants edited and read a copy of the prior handoff's build snapshot. All five edit outcomes and eight reader answers passed again. The editor used 17 calls instead of 28, with zero rejected calls or unintended backdates versus four and three previously. All five edits supplied the expected revision and omitted the effective date. The reader checked the active float record but did not inspect the pending queue. A replay verified stored contents, links and history. This single handoff tests the shorter instructions and edit path. It cannot establish an agent success rate or isolate the effect of candidate ranking.

### Earlier write review trials

- A fresh Luna participant tried four saves directly through MCP on a seeded synthetic archive. It reused the kayak, appended York to the Durham timeline, saved Jude separately from June, and saved an eye exam immediately. The resulting database had five memories and two home revisions. The three review responses cost 102–120 tokens each in compact JSON. This is a single trial.
- Replaying the original year's proposals against their original predecessors flagged both dated children of the home entry and the duplicate kayak. Two independent scripted imports also prompted for review. To preserve the original history for this diagnostic, the replay deliberately acknowledged the separate writes. The simulation importer knows which headings and events are separate and now handles those prompts explicitly.
- Run `./.venv/Scripts/python.exe -B write_review_trial.py` for a disposable synthetic benchmark using the [embedding fixture](embedding-trials.md). It checks 3,000 background records, 30 originals, 365 daily imports and 60 independent proposals. The first 0.75-only similarity rule surfaced 13 of 20 edits. After adding the runner-up comparison, the intended target appeared on all 20 repeats and 20 edits. The same cases informed tuning. Of 20 deliberately similar separate records, 19 also needed review. All 365 daily writes in this fixture went through immediately. The different starting archive explains why prompts can differ from the year replay. These numbers measure whether the tool surfaces a candidate, not whether a model makes the right decision.

## Moving through time

Universal recall matches and successful reads include `version` and `versions`. A result with `"version": 2, "versions": 5` shows the second of five recorded writes to that memory. The count includes scheduled changes and corrected mistakes known at the selected cutoff. A later write can take effect earlier, so the highest number need not be current. Use `revision_id` to open a specific write. The position is only a display hint. See the [Luna comparison](version-results.md).

Suppose memory 3 originally said Birch Room. It moved to Alder Room and a later edit changed the time. These are example arguments to `read`.

| Question | Arguments |
| --- | --- |
| What is the current booking? | `{"memory_id":3}` |
| What did the first save say? | `{"memory_id":3,"historical":true}` |
| What did each version say, including mistakes? | `{"memory_id":3,"history":true}` |
| What did revision 92 say? | `{"memory_id":3,"revision_id":92}` |
| What was scheduled for May 15, as of April 30? | `{"memory_id":3,"valid_at":"2030-05-15","known_at":"2030-04-30"}` |

Use `history=true` to compare versions in one read. The top-level fields describe the selected state. Each history item includes its own title, body, dates and revision ID, in recording order. This includes corrected mistakes and scheduled changes. A knowledge cutoff hides all later writes. If nothing was effective at the requested date, the result can be `unknown` even when history contains other versions.

For a long history, request a single version with `revision_id` to keep the response small. Pass `previous_revision_id` or `next_revision_id` back as `revision_id` alongside the same memory ID. Neighbors follow effective dates, so a late correction can change the path. An exact revision can still be opened after a correction. If the effective date is omitted it defaults to the knowledge cutoff, which defaults to now. Dates mean midnight UTC. Supply an ISO timestamp with an offset for finer precision.

Every ordinary edit takes effect when recorded unless you specify `valid_from`. A scheduled change can be inspected immediately, and becomes current on its effective date. Supply `corrects_id` and `valid_from` together to replace an erroneous transition. Entries created with `valid_from` use the existing timeline index. Keep their title fixed and descriptive because search indexes that title. Search finds current candidates. Apply time filters in `read`.

See the [Luna history trial](history-results.md) for answer quality and token costs on short and long histories.

## Links and citations

`part_of` and `references` follow the linked memory through edits. To quote a specific version, send both IDs from a read. For example, an invitation can preserve the original booking with `{"title":"Invitation","content":"As originally booked","references":3,"references_revision":3}`. Follow a pinned result with its returned memory and revision IDs. Add `state_only=true` to restrict the reference to the source revision, or `link_until` for an exclusive end. The link starts at the source version's effective date. Knowledge of the link starts when the link is saved.

## Compatibility

The universal MCP menu uses `MemoryStore.save_entry`, `read_entry` and `recall(..., permanent_ids=True)`. The classic API retains its physical IDs. The first physical ID in a whole-note edit chain becomes its permanent ID. Old IDs resolve to the same identity, and `historical=true` with an old physical ID opens that specific snapshot. Legacy timestamps can be missing or tied. Inferred write times in upgraded chains are marked `estimated`. The map opens the database read-only and groups those versions under one point.

Opening a database with MemoryStore upgrades its schema even when serving a read-only menu. Use a copy to try it. The migration preserves old identifiers, adds ordinary memory IDs for resolver identities and open reports, and keeps the existing resolver tables and timeline index. It makes no embedding calls. Older identities remain reachable through their indexed observations. The specialized tools still manage those identities and their pending clarifications. The universal menu does not automatically match aliases, merge names, edit individual legacy sections or remove links.

## Evaluation

The workflow results below describe the earlier interface, before permanent IDs. See [the year simulation](year-simulation.md) for the replay with permanent IDs.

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

With write review, the three writable universal tool definitions cost 719 tokens, up from 675 with history and pinned references. The two read-only tools cost 298. The classic menus measure 1,779 and 741 respectively. These counts use compact JSON from `memory_chat.ollama_tools` with the `o200k_base` tokenizer. They exclude tool results, instructions, model reasoning and client wrappers.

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
