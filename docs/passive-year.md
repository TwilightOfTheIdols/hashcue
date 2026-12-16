# A simulated year of automatic memory

The current harness got 9 of 24 questions right at the end of the year with either selector. Giving Luna a second pass over blocked writes raised this to 20 of 24. That pass also merged independent memories and left historical questions unanswered or wrong. It is an experiment in the benchmark only.

## What we ran

We replayed [240 user messages](../passive_cases.py) in order from a fictional letterpress owner. The story mixes moves, two presses, changing invoice terms, recurring work, several people called Robin Shah, and creative writing that sounds autobiographical. Each month contains 12 individually written messages and eight variations on recurring tasks. We marked 169 turns as worth remembering and 71 as controls. Two turns contain two useful sentences. The selector can keep at most one per turn. Repeated facts can reuse an existing row.

Each arm started with an empty SQLite file. No agent saw the labels, seeded the database with answers or called a manual memory tool. The two baseline runs used the host's actual context, start and flush hooks, reopening the store each month. We omitted ordinary conversation replies during ingest because the extractor only reads the user message. All arms used local Qwen3 Embedding 0.6B.

* **Qwen** ran the default local Qwen3.5 4B selector.
* **Luna** used the same extraction instructions and numbered sentences. Four GPT-6-Luna subagents each selected sentence indices for a quarter. The harness applied its usual filters, sent 197 turns to selection and replayed the choices into the real save path.
* **Luna with review** replayed those same choices into a third store. At each month's end a separate Luna reviewer saw the original messages, selected quotes and up to three candidate IDs and excerpts for blocked writes. Four agents each covered three consecutive months. They could keep a separate entry, replace a candidate with the quote or skip. The driver checked the candidate IDs and used the store's separate-save token or expected revision. New decisions affected later matches.

At months 3, 6, 9 and 12, a fresh Luna reader per arm received the host's answer instructions and 24 questions, each paired with at most two current excerpts from that snapshot. All 12 readers answered without tools. This makes 20 Luna agents in total. Each batch was visible together, with instructions to use only the evidence for that row. Answerable items require the expected detail in both the answer and a supplied excerpt. The two deliberately unanswerable items per batch require an explicit unknown.

## Results

| Checkpoint | Qwen | Luna | Luna with review |
| --- | ---: | ---: | ---: |
| Month 3 | 19/24 | 16/24 | 18/24 |
| Month 6 | 9/24 | 11/24 | 20/24 |
| Month 9 | 8/24 | 9/24 | 20/24 |
| Month 12 | 9/24 | 9/24 | 20/24 |
| **Overall** | **45/96** | **45/96** | **78/96** |
| Stable facts | 20/24 | 20/24 | 22/24 |
| Changeable facts | 12/44 | 13/44 | 38/44 |
| Recent jobs and events | 1/12 | 0/12 | 10/12 |
| Historical questions | 4/8 | 4/8 | 0/8 |
| Correct abstentions | 8/8 | 8/8 | 8/8 |
| Wrong answers given | 33 | 30 | 5 |
| Abstentions on answerable questions | 18 | 21 | 13 |

| Write audit | Qwen | Luna | Luna with review |
| --- | ---: | ---: | ---: |
| Useful turns saved or reused | 51/169 | 49/169 | 151/169 |
| Useful turns blocked without resolution | 89 | 105 | 0 |
| Useful turns skipped, including review skips | 29 | 15 | 18 |
| Unwanted turns saved | 12/71 | 4/71 | 4/71 |
| Unique memory IDs at month 12 | 60 | 50 | 118 |
| Total versions at month 12 | 60 | 50 | 152 |

The write audit checks the original quote against the stored revision. It counts three exact reuses in each arm. A quote saved to the wrong identity still counts as stored. All 12 snapshots passed SQLite integrity and foreign key checks. Every previously observed revision body remained intact at later checkpoints.

## What went wrong

1. **The review guard stopped the database from learning.** Luna picked a useful sentence on 154 of 169 target turns. The ordinary harness returned `needs_review` for 105 of those and never reconsidered them. Blocked useful turns rose from 9 of 43 in the first quarter to 36 of 42 in the last. Neither baseline created a single revision. Both still answered 30 days for invoices after the terms changed to 21 and then 14.
2. **Review fixed many updates but sometimes erased distinctions.** As the third archive evolved it produced 108 reviews. Luna created 71 separate entries, made 34 edits and skipped three. It edited the main-bench Kestrel Junior into a second demonstration press, the Kestrel Major. It also revised one bike repair into another for the same amount. Both earlier quotes survived as historical versions, while the current view lost two independent facts.
3. **Current excerpts can hide usable history.** The reviewed archive correctly kept Friday closing times of five, six, four and seven under one ID. The reader only saw the current value. Both baselines happened to retain five as current and got the historical question right four times. The other historical question asked for the original home city. Luna skipped Lancaster at ingestion. A line from an acting exercise about moving to Berlin later became a false answer. History access alone cannot recover a skipped fact.
4. **Similarity also misses related entries.** The running club moved from Willow Gate to Stone Steps. The review run ended up with two current memories. The final reader saw both and abstained.

This was a single synthetic trajectory. The months describe message order and SQLite timestamps reflect the replay. Questions recur across snapshots. A value returning to an old state can earn credit for a stale row. Batch readers can see neighboring questions. These results measure retention and answer quality on this story, with no estimate of large-scale throughput or real-world accuracy. The review arm was added after examining the baselines. It needs a fresh holdout before adoption.

The next test should keep separate events by default, require clear replacement evidence for edits and offer historical evidence on demand. Count bad merges alongside answer accuracy. Review involved 108 decisions in 240 turns, so measuring the extra model work matters too.

## Reproduce or inspect

Use a fresh checkout with the project's Python dependencies and the two local Ollama models. Run from the repository root. Outputs under `.stress/passive` are per-run and the scripts refuse to overwrite existing submissions. Keep answer keys and other agents' outputs out of agent prompts.

1. For quarters 1 through 4, give a new selector the output of `python passive_trial.py select 1` with the appropriate quarter. Pipe its JSON object mapping printed IDs to integer sentence indices (zero for skip) into `python passive_trial.py submit 1`.
2. Run `python passive_trial.py build qwen` and `python passive_trial.py build luna`.
3. For months 1 through 12 in order, run `python passive_review.py show 1` with the corresponding month. Ask the reviewer to distinguish separate events from replacements. Pipe a JSON object mapping each printed ID to `"new"`, `"skip"` or an integer candidate ID into `python passive_review.py apply 1`. Use `{}` for an empty month.
4. Run `python passive_read.py prepare maple fennel cloud alder silver moon dune hill fir jade lime fern`. Give a fresh agent the output of `python passive_read.py ask LABEL` per label. Request independent short answers or `unknown` when unsupported or ambiguous. Pipe its JSON object of answer strings keyed by ID into `python passive_read.py submit LABEL`.
5. Run `python passive_report.py` to audit the snapshots and score the saved answers. Add `--detail` for missed questions with their retrieved evidence. The scoring step works offline with a completed run.
