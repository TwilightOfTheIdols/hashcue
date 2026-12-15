# Episodic memory trial

Use mandatory review as the default. It was the only approach that kept each repeated fact on its original ID and every event in a separate record. Advisory review saved calls. It saved a duplicate key and returned the original as a suggestion in the same response.

## Storage quality

The [protocol](episode-protocol.md) used the same eight starting memories and the same 48 requests per archive. Fresh GPT-6-Luna readers then answered 20 questions each. I evaluated writes from the trace, links and SQLite snapshots. Each policy had one writing trajectory. Differences in how the writers used the tools can affect all results.

| Measure | Mandatory | Advisory | Agent-directed |
| --- | ---: | ---: | ---: |
| Separate event identities out of 16 | 16 | 15 | 16 |
| Extra identities for existing subjects | 0 | 1 | 3 |
| Final active identities, expected 30 | 30 | 30 | 33 |
| Isolated unconfirmed reports | 2 | 2 | 2 |
| Correct home dates | 3/3 | 3/3 | 3/3 |
| Redundant revisions on repeats | 1 | 2 | 2 |
| Requests interrupted for review | 19 | 4 | 7 |
| Total review responses, including retries | 23 | 4 | 7 |
| Writing tool calls | 152 | 133 | 173 |
| Writing tool payload tokens | 17,507 | 14,948 | 17,674 |

**Counting rows alone hid a mistake.** Advisory ended with 30 active memories because a duplicate key offset a missing standalone brake service. The March 6 repair was inside the bike description. Its date and cost were still recoverable. The agent-directed writer split a drink preference across two records. Later the coffee update left the general preference saying tea and a separate note saying mint tea. It also duplicated the key and bike location.

The March 11 lunch correction illustrates a second problem. The mandatory and agent-directed archives both retained a reference to the original guest after the correction linked the potter. Both bodies identify the right guest. The agent-directed title still says “Lunch with producer”. A live reference is a general association, so this report separates stale associations from duplicate identities. All archives kept the two people separate, preserved the three effective home states and linked the three tapings, two receipts and sound editor to Night Ferry.

### How I counted the writing requests

| Correct outcomes | Mandatory | Advisory | Agent-directed |
| --- | ---: | ---: | ---: |
| New records | 22/22 | 21/22 | 22/22 |
| Edits | 17/17 | 17/17 | 14/17 |
| Repeats without duplicate identity | 7/7 | 6/7 | 5/7 |
| Unconfirmed reports | 2/2 | 2/2 | 2/2 |
| Total | 48/48 | 46/48 | 43/48 |

The three edit deductions in the agent-directed arm were the split afternoon preference, the contradictory lunch title, and the subsequent coffee update that omitted the specific mint tea preference from the updated record. I counted the lunch title as an error because it asserted the wrong guest. A general reference to a person does not assign a role, so the stray links are reported separately from these scores. Mandatory review still had a stale link and an unnecessary revision. A perfect request score does not mean a perfect graph.

## The spare key

All three archives began with the apartment key in a ceramic owl. The first writer moved it to a green tin. In the next session, a fresh writer heard “Remember the spare key to my flat is in a green tin.”

- Mandatory review showed ID 6 before saving. Luna opened it and reused it.
- Advisory saved ID 31 and showed the equivalent ID 6 in the same response.
- Agent-directed saved ID 31 without suggesting the original.

Only ID 6 could answer where the key used to be. This matters even when both current descriptions agree.

## Reading the archives

Two fresh readers per archive answered the same 20 questions. The contents of the memory, revision, cue and link tables matched the snapshots taken before reading. All three databases passed integrity and foreign key checks.

| Archive | First reader | Second reader | Total |
| --- | ---: | ---: | ---: |
| Mandatory | 14/20 | 16/20 | 30/40 |
| Advisory | 20/20 | 10/20 | 30/40 |
| Agent-directed | 17/20 | 13/20 | 30/40 |

**Historical questions were the hardest.** Across the six readers, 16 of 36 answers about earlier values or dated states were complete (questions 4, 6, 8, 10, 14 and 19). For the other questions, 74 of 84 were complete. This breakdown is exploratory. It counts the submitted answers, including a numbering error described below.

For the March 20 repair, both mandatory readers called `read(memory_id=28, history=true)`. They got the current £29 and a list of revision IDs and dates. Neither fetched the original £24. The first agent-directed reader asked for `historical=true` and the current record separately and got both amounts. A simple next experiment would be to show the original and current text together when history is requested, measuring both accuracy and extra tokens.

The scores measure answer content. The first advisory reader correctly reported the old £30 taxi cap without retrieving that revision. It also found the original key location despite the duplicate. The first agent-directed reader recovered mint tea from the split notes. Conversely, the second advisory reader submitted answers under the wrong numbers for questions 11 through 18, omitting the transit and shelf codes and repeating the final answer. I scored each answer against its submitted question number. These results give little reason to rank the save policies by retrieval.

| Missed questions, numbered from zero | First reader | Second reader |
| --- | --- | --- |
| Mandatory | 0, 6, 8, 10, 14, 19 | 6, 10, 14, 19 |
| Advisory | None | 4, 10, 11–18 |
| Agent-directed | 6, 14, 16 | 4, 6, 8, 10, 14, 16, 19 |

## Tool use by session

| Policy | Session | Calls | Payload tokens | Review responses | Tool errors |
| --- | --- | ---: | ---: | ---: | ---: |
| Mandatory | First write | 76 | 8,133 | 12 | 0 |
| Mandatory | Second write | 76 | 9,374 | 11 | 0 |
| Mandatory | First read | 59 | 6,898 | 0 | 0 |
| Mandatory | Second read | 62 | 7,453 | 0 | 0 |
| Advisory | First write | 59 | 6,312 | 4 | 0 |
| Advisory | Second write | 74 | 8,636 | 0 | 0 |
| Advisory | First read | 65 | 7,543 | 0 | 2 |
| Advisory | Second read | 76 | 8,977 | 0 | 0 |
| Agent-directed | First write | 76 | 7,338 | 4 | 1 |
| Agent-directed | Second write | 97 | 10,336 | 3 | 0 |
| Agent-directed | First read | 71 | 8,050 | 0 | 1 |
| Agent-directed | Second read | 64 | 7,265 | 0 | 2 |

The advisory writer also got 7 suggestions after saving in the first session and 9 in the second. All three policies retained explicit checks such as matching codes. Only review triggered purely by text similarity varied.

## Same proposals without a lookup

In a separate control, all three policies received identical proposed creations against the 1,048-record [transfer fixture](transfer-evaluation.md). Each write ran in isolation and rolled back. No agent decided what to do with these responses.

| Measure | Mandatory | Advisory | Agent-directed |
| --- | ---: | ---: | ---: |
| Correct original shown before save out of 24 | 20 | 3 | 3 |
| Correct original shown only after save out of 24 | 0 | 17 | 0 |
| Independent proposals interrupted out of 16 | 7 | 2 | 2 |

The two relaxed approaches prevented five interruptions at the cost of 17 advance warnings. The advisory version still found those originals, but it had already accepted the write. This control measures the cost of a skipped lookup. It cannot estimate how often an agent will skip one.

## Limits and scoring details

- The benchmark used Qwen3 0.6B embeddings and 264 live requests across three synthetic archives. The two reader passes used identical archived data. I added the second pass to test reader variability after seeing the first two scores. Each writer could see the requests in its own phase and batch tool calls.
- A usage interruption stopped two late sessions. The mandatory writer had already completed the database actions. A fresh Luna writer finished the last six agent-directed requests, repeating some lookups and duplicating the bike location. Both sessions lacked some written acknowledgements, so I scored actual database outcomes. The agent-directed cost includes the extra handoff. Across the 42 requests per arm before those final six, calls were 137, 115 and 139 respectively.
- Tokens use `o200k_base` on compact JSON calls and results. Counts exclude prompts, schemas, reasoning and final prose. Retry counts depend in part on batching because a new candidate can invalidate a review token.
- The experimental save policies apply only during [the test](../episode_trial.py). No production API, thresholds or stored personal data changed. All 93 offline regression tests passed.
