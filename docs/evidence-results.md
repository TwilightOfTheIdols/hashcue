# Searching the text of revisions

Indexing dated values made it much easier to find a memory from an old detail. Showing earlier text automatically had no clear benefit for answer quality. Keep the server defaults unchanged while testing revision ranking on larger archives.

## What Luna did

Six fresh GPT-6-Luna readers each handled [16 tasks](../evidence_cases.py) on separate copies of one synthetic archive with 27 identities and 42 revisions. Each arm had one reader in the original order and another in a shuffled order. They could see all their tasks at once, batch up to eight calls and reuse results. We checked the first submitted answers manually against the fixture, including the requested calculations and all parts of each answer.

| Approach | History | Current | Unknown | Total | Calls | Tool tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A. Existing universal tools | 14/16 | 12/12 | 4/4 | 30/32 | 110 | 19,219 |
| B. Previous text on ordinary reads | 15/16 | 12/12 | 4/4 | 31/32 | 101 | 18,763 |
| C. Revision ranking with previews | 14/16 | 12/12 | 4/4 | 30/32 | 80 | 18,064 |

| Reader | Approach | First answers | Recall | Read | Full history | Tool tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| elm | A | 16/16 | 32 | 24 | 16 | 9,138 |
| reed | A | 14/16 | 25 | 29 | 21 | 10,081 |
| fir | B | 16/16 | 27 | 24 | 16 | 8,628 |
| lake | B | 15/16 | 21 | 29 | 29 | 10,135 |
| oak | C | 15/16 | 20 | 16 | 10 | 7,652 |
| bank | C | 15/16 | 21 | 23 | 20 | 10,412 |

Reed spontaneously corrected both answers after submitting, bringing A to 32/32 if scored on final answers. B only added previous text twice across 53 reads because readers usually requested full history. Lake never saw the intervention. C returned 30 previews across 41 searches. Tool tokens count compact JSON function names, arguments and responses using o200k_base. They exclude schemas, reasoning, chat, embedding work and the benchmark wrapper. Call patterns varied, so the totals cannot isolate format costs.

**All five initial errors occurred when the relevant date was in another memory.** Four readers used today's address to recreate a shipping label for a 2023 field test. Reed also applied the earliest monthly dues to an induction that happened during the second rate period. All six readers fetched the dated events and the corresponding histories. None used valid_at for either task. Directly passing the recorded event dates to read returned the right address and rate in both cases. The next test should measure whether a simple instruction to use valid_at helps with new, unrelated event-based tasks.

## Can the agent find the memory in the first place?

The [26 fixed search probes](../evidence_report.py) used identical Qwen3 0.6B query vectors for both rankings. These are targeted diagnostics on the same small fixture. A hit means the right identity appeared, regardless of whether the reader would select the correct revision.

| Query type | A/B first | C first | A/B top five | C top five |
| --- | ---: | ---: | ---: | ---: |
| Detail in a dated value | 3/11 | 10/11 | 5/11 | 11/11 |
| Detail in an ordinary note | 5/7 | 5/7 | 7/7 | 7/7 |
| Subject title | 7/8 | 8/8 | 8/8 | 8/8 |

The baseline readers first encountered the locker timeline in unrelated searches about Juniper dues. To remove that advantage we ran an exploratory follow-up with four fresh Luna readers. Each saw only one locker task. We removed the previews from C so the response fields matched A.

| Task | Baseline | Revision ranking only |
| --- | --- | --- |
| Whimbrel Lodge tag | Unknown, 4 calls | Correct, 3 calls |
| Mayfly Mill and Badger Barn tags | Unknown, 10 calls | Both correct, 5 calls |

The two readers on each task tried an identical query at least once. For both shared queries the right timeline went from outside the top five to first. One baseline reader eventually saw the title in fifth place on a different query but did not open it. These tasks were selected after inspecting the initial results and share a single timeline. This is evidence of a specific retrieval failure, with too few independent cases to estimate a general gain.

## Implementation and limits

The [trial bridge](../evidence_trial.py) leaves the production server and databases unchanged. B attaches up to 240 characters from the previous effective revision only on plain ID reads. C ranks revision vectors by cosine similarity and groups by permanent ID. Ordinary notes reuse their vectors. Dated values get a vector for each title and body pair during setup. The highest ranked identity can show the current text and its best matching earlier text, each capped at 240 characters, with correction and time metadata where available. Explicit code queries stay on the existing path.

This is a read-only snapshot for the supplied universal fixture. It replaces semantic search inside the bridge and has no live updates, legacy records, alias handling or date ranking hints. It loads histories when selecting results. Production integration would need to preserve those features and measure indexing and query costs on long timelines. This experiment did not test write quality or automatic consolidation.

## Repeat

1. Start local Ollama with qwen3-embedding:0.6b. In a clean checkout run `python evidence_trial.py seed` and `python evidence_report.py probes`.
2. Give each fresh reader its own label from GROUPS or ISOLATED and the command `python evidence_trial.py agent LABEL`. Pipe `{"phase":"read","list":true}` to get tasks and instructions. Use the [standard JSON actions](universal-memory.md) for calls and submissions. Do not show the readers the fixture or other runs.
3. With tiktoken installed, run `python evidence_report.py traces` to audit each copy, count calls and tokens, and print answers by original case number. Review those answers against CASES. The ten trial databases passed SQLite integrity and foreign key checks and their SQL dumps matched the seeded archive.
4. Run `python -m unittest discover` for the offline suite. All 100 tests passed, including four new trial tests.
