# Luna builds a personal archive across four handoffs

Eight fresh GPT-6-Luna writers built two databases from empty SQLite files. Each writer received one batch of 24 [synthetic user messages](../life_cases.py) and the universal tools. No records, memory IDs or edits were supplied by a script. Each successor had to search the previous writer's archive. Eight new readers then worked on independent copies. Two more writers retried a small set of difficult edits on separate copies.

## Write outcomes

| Measure | Brook | Ridge |
| --- | ---: | ---: |
| Requests | 96 | 96 |
| Confirmed identities | 52 | 50 |
| Stored revisions | 89 | 89 |
| Pending entries | 4 | 4 |
| Dated revision vectors | 44 | 33 |
| Correct date-specific lookups | 22/23 | 23/23 |
| Review responses | 32 | 27 |
| Tool errors including recovered retries | 8 | 7 |
| Total writer calls | 290 | 307 |
| Tool tokens | 47,540 | 52,238 |

Both archives preserved the separate bikes, the two Morgan Lees, multiple similar service visits and both nearly identical taxi receipts. The writers reused the three repeated reports. All successful save receipts were checked against persisted text. Pending entries remained unlinked. One old rumor about Morgan moving remained pending in both archives after the correct Morgan's move was recorded, a remaining issue for long-term cleanup.

The 23 lookups per archive check addresses, sample delivery locations, darkroom rates, lockers and travel policies at specific dates. Brook's last writer retried a pre-2022 address with the wrong guard, then saved Cardiff under a new ID. A point-in-time read on the original timeline missed it. Ridge kept the address on the original ID. The other difference in identity counts came from one writer keeping the second bike's insurance separately and the other including it in the bike entry.

The old conflict error directed writers to read the current revision. For dated edits the expected revision is the one effective on the requested date. After updating the error, two fresh writers each retried the Cardiff backfill, a past dues correction and a temporary depot insertion on copies of the third checkpoint. Both received three guard errors and recovered on all three requests. All six edits were on the correct timelines and later values survived. These focused retries had fewer tasks and different readers than the main run.

## Retrieval and answers

| Measure across both archives | Title-only dated ranking | Include dated values |
| --- | ---: | ---: |
| Value queries, first result | 2/28 | 28/28 |
| Value queries, top five | 9/28 | 28/28 |
| Subject queries, first result | 10/10 | 10/10 |
| Errands answers | 22/24 | 23/24 |
| Studio answers | 24/24 | 22/24 |
| Total complete, relevant answers | 46/48 | 45/48 |
| Reader calls | 210 | 178 |
| Reader tool tokens | 41,420 | 35,710 |

The probes use the same 14 details and five subjects in both archives, with fixed query embeddings. The target is the ID that actually holds the requested detail, even when the writer split the home history. The separate timeline checks penalize that split. These are diagnostic queries drawn from this fixture.

We scored first submissions manually, requiring all requested fields, correct calculations and no unrelated events. The baseline missed one brake service and one locker. With revision ranking one reader treated a corrected move as an overlapping address. Both studio readers included Kim's reprint lunch in an answer about lunches with the producer, while correctly identifying the two requested meetings. Allowing that extra detail would give revision ranking 47/48. A one-answer difference is weak evidence. The clearest benefit is finding a subject from a remembered detail.

The baseline suppresses only the extra dated vectors. Both arms see the same tools and fields, with ordinary note history searchable in both. Tokens use o200k_base on compact tool names, arguments and responses, excluding model reasoning, instructions, embeddings and tool schemas. Reader sessions each saw 12 tasks and could batch calls or reuse evidence. Calls and token totals reflect those decisions. This experiment used one scripted life story and two independent writing trajectories. It does not measure performance at millions of records.

## Repeat

1. In a clean checkout with local Qwen3 0.6B embeddings, run `python life_trial.py seed brook move`. Repeat for ridge. Use the same labels throughout.
2. In order, run move, tour, handoff and return. For each phase use a fresh Luna writer. Send `{"phase":"move","list":true}` to `python life_trial.py agent brook move`, replacing phase and label as appropriate. Use the [standard JSON actions](universal-memory.md) with actual tool calls and case indices, up to eight calls per batch. After the writer stops run `python life_trial.py checkpoint brook move` with the same label and phase.
3. The original run introduced value indexing between handoff and return using `python life_trial.py index brook handoff`. The current code indexes dated writes immediately and suppresses those vectors during the first three writer phases. The backfill is idempotent. New runs also have the clarified guard errors.
4. Run `python life_trial.py readers brook return`. Give each of ash, pine, bay and sea to a fresh reader via `python life_trial.py agent brook ash` with JSON phase `read`. Submit one answer per case. Ash and pine get errands, sea and bay get studio tasks. Pine and bay use dated vectors.
5. For the focused follow-up use `python life_trial.py retry brook retry`, then a fresh writer with `python life_trial.py agent brook retry` and JSON phase `retry`. The copy starts from the handoff checkpoint.
6. With tiktoken installed, run `python life_report.py probes` and `python life_report.py reads`. Check answers against READS in life_cases.py. The [audit](../life_report.py) checks integrity, foreign keys, persisted bodies, pending isolation and unchanged reader copies. All eight reader SQL dumps matched their source snapshot.
