# Universal memory trials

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

## Write review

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
