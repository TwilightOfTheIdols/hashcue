# Who should manage memory?

A dedicated Luna agent led when agents controlled retrieval. The highest score came from asking the primary agent to consider memory on every turn, then retrieving automatically. That combination got 80 of 96 answers right, just three more than the optional writer with the same retrieval. This was one exploratory run. No production behavior changed.

## Setup

We reused the [Copper Finch story](passive-year.md) and the same quarterly questions. The 240 source messages were grouped in order into 96 user turns, eight per month, with one to four messages per turn. Of these, 48 turns had at least two useful source messages. This tests mixed topics in short English prompts. It does not test long documents, a continuously running local model or years of throughput.

Each arm started with an empty SQLite file. A fresh GPT-6-Luna agent took over every quarter, handling one monthly batch at a time. Writers saw the user text with sentence IDs. A compact JSON bridge passed chosen quotes, searches, distinct-save acknowledgements and edits through the real universal MCP tools. Agents could select multiple sentences. No gold labels or prebuilt memories were provided. The protocol offered explicit choices on possible duplicates. It did not permit arbitrary rewriting or proactive edits to IDs outside the returned candidates.

* **Optional (oak)** answered the user with memory actions available. It still received memory instructions.
* **Required (elm)** also had to state save, find, both or none for each turn. The driver checked the response format. It did not force a lookup or reconcile those declarations with actual actions.
* **Dedicated (ash)** only managed memory. Its reader was split between an agent producing queries and a separate assistant receiving the evidence.

At each checkpoint a new reader saw 24 questions. It could send a query or null for each, with an optional history flag. The driver called recall and opened up to two results per query. A correct answer needed the target detail in both the answer and a retrieved record. Two deliberately unsupported questions per batch required an explicit unknown. The follow-up used fresh readers and the original automatic context function on the same snapshots. It passed up to two current excerpts per question from the raw question search. This changes the query, filtering and presentation together.

The scored run used 12 writers, 16 agents for the first reading and 12 for the follow-up. We discarded a pilot where agents copied literal example IDs and restarted all arms with the examples removed. Some agents needed format retries. One seven-element reply was split at a turn boundary for submission without changing the memory actions. The quality of ordinary replies was not scored. Some were incomplete. Readers saw a batch together and could see neighboring questions. This magnifies the impact of batch-level failures.

## Answer quality

| How evidence reached the reader | Month 3 | Month 6 | Month 9 | Month 12 | Total | Wrong | Abstained on answerable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Optional, model queries | 3 | 19 | 2 | 12 | 36/96 | 14 | 46 |
| Required, model queries | 2 | 22 | 16 | 17 | 57/96 | 9 | 30 |
| Dedicated, model queries | 18 | 17 | 17 | 13 | 65/96 | 20 | 11 |
| Optional, automatic | 21 | 22 | 19 | 15 | 77/96 | 9 | 10 |
| Required, automatic | 20 | 22 | 21 | 17 | 80/96 | 9 | 7 |
| Dedicated, automatic | 20 | 20 | 17 | 14 | 71/96 | 16 | 9 |

The optional reader reused one query for all questions in month 3 and skipped all lookups in month 9. The required reader skipped all lookups in month 3. The dedicated agent always searched. A decision can be a refusal to look. No reader invoked the history flag, including for the 24 historical probes across the three arms.

Of 88 answerable questions per arm, the expected detail appeared in model-selected evidence 34, 56 and 68 times respectively. Automatic retrieval surfaced it 74, 77 and 69 times. Text presence is a loose upper bound. It can include stale, conflicting or fictional evidence. The required writer with automatic lookup answered only 3/8 historical questions correctly and declined from 22/24 overall in month 6 to 17/24 in month 12. All three automatic readers still placed the user in Kendal at year end, after the move to Preston.

## Storage quality

| Measure | Optional | Required | Dedicated |
| --- | ---: | ---: | ---: |
| Useful source messages saved or reused at least once | 145/169 | 163/169 | 155/169 |
| Useful sources missed | 24 | 6 | 14 |
| Multi-topic turns covering every useful source | 37/48 | 44/48 | 40/48 |
| Unwanted sentences saved | 11 | 10 | 18 |
| Private details saved despite explicit opt-out | 3/6 | 2/6 | 4/6 |
| Identities / revisions at year end | 151 / 153 | 139 / 170 | 154 / 171 |
| Edits flagged as replacing independent information | 1/2 | 10/31 | 7/17 |

The audit checks each successful quote against the database. A source counts if at least one intended sentence was stored at the time. Two sources contain two useful sentences. The three arms saved 145, 163 and 155 of the 171 target sentences. An edit can count for coverage while damaging an old record. All 12 snapshots passed integrity and foreign key checks and retained earlier revisions.

The merge audit uses hand-labeled groups of mutually replaceable statements in [policy_report.py](../policy_report.py). It flags independent events and complementary facts lost from the current view. Some boundaries are judgment calls. Both required and dedicated writers replaced the main press with the second press. The required agent also edited the violin teacher into a cousin with the same name. Conversely, the optional agent gave four Friday closing times four independent IDs. A low count of bad merges can coexist with many stale records.

The simulation deliberately tested model judgment without the automatic client's opt-out filter. Every arm saved private details. The dedicated writer also saved the sentence “Do not save this.” alone, counted as unwanted text only. Keep opt-outs enforced in the host. Nothing in these runs constitutes permission to store real private data.

## Extra work

| Measure | Optional | Required | Dedicated |
| --- | ---: | ---: | ---: |
| Ingest remember / recall calls | 257 / 17 | 294 / 56 | 285 / 37 |
| Accepted ingest action batches | 30 | 31 | 31 |
| Probe recall / read calls | 72 / 144 | 71 / 142 | 96 / 192 |
| Estimated extra visible tokens during ingest | 9,767 | 14,647 | 15,224 |
| Estimated extra visible tokens per grouped turn | 102 | 153 | 159 |
| Estimated extra visible tokens across model-directed probes | 2,846 | 2,893 | 4,781 |

These are counts of compact protocol text using o200k_base. They include instructions per quarterly agent, sentence labels, submitted memory actions and visible results. Ordinary user text and replies are excluded for the primary agent. A dedicated agent must also receive the user text. Probes include the dedicated handoff when used. The follow-up retrieval experiment is excluded. Tool invocations are measured. Actual model inference counts, billing, cache reuse, local latency and hardware feasibility are unknown. The estimate excludes hidden reasoning, transport, embeddings, repeated context, failed submissions and wrapper prompts. Monthly batching amortizes overhead. The largest required-writer cost was 9,816 tokens of returned tool results. The gap to the dedicated writer is too small to establish a cost advantage in a real client.

## Reproduction

Use a clean checkout with the local embedding model. Data goes into `.stress/policy_year`. Keep writers and readers separate and show agents only the stated outputs.

1. For each arm oak, elm and ash, run `python policy_trial.py show ARM MONTH` sequentially for months 1 through 12. Use a new writer every three months. Pipe JSON actions to `python policy_trial.py send ARM MONTH` until done.
2. For each checkpoint 3, 6, 9 and 12, show a fresh agent `python policy_read.py show ARM MONTH`. Pipe the query array into `python policy_read.py search ARM MONTH`. For ash give a separate agent `python policy_read.py evidence ash MONTH`. Pipe answers into `python policy_read.py answer ARM MONTH`.
3. Run `python policy_report.py --baseline` to collect automatic evidence. For each snapshot give a new reader `python policy_read.py auto ARM MONTH` and pipe answers into `python policy_read.py submit ARM MONTH`.
4. Run `python policy_report.py --baseline --tokens` with tiktoken installed. Add `--detail` to inspect merges and misses. Once the automatic evidence is cached the comparisons need no model calls.
