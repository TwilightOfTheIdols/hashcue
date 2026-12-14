# Does HashCue generalize to new memories?

**The automatic write check missed most intended matches in this test.** In the 1,048-record archive, raw vector ranking placed the right record in the first three on 22 of 24 proposals. The universal save tool actually showed it to the agent in 4. The same model and data produced 7 successes after reversing the insertion order.

HashCue stayed at `dec37c4` with the current Qwen3 0.6B embedding model. The [protocol](transfer-protocol.md) and live tasks were committed in `a7ea828` before the first session. The independent [controlled scenarios](../transfer_cases.py) were committed in `7c06a23` before embedding or scoring them. No thresholds, prompts or cases were changed in response to the scores. All inputs were synthetic.

## Controlled checks

Each write proposal is submitted as a new `remember` call without a preceding lookup, simulating a writer that misses the connection. A successful review includes the intended permanent ID. A repeat, translation or change needs the original surfaced for comparison. No automatic merge is expected. Each call runs on the same starting records and its transaction rolls back. Reads use separate natural-language questions and require all labelled records in the first five. The two columns measure different behavior.

| Archive | Complete retrieval | Intended record in write review | Separate writes interrupted |
| --- | ---: | ---: | ---: |
| 48 records | 28/30 | 7/24 | 4/16 |
| 1,048 records | 25/30 | 4/24 | 4/16 |
| Same 1,048 inserted in reverse | 25/30 | 7/24 | 4/16 |

| Larger archive, original order | Complete retrieval | Intended record in review |
| --- | ---: | ---: |
| Cross-language | 5/6 | 2/6 |
| Indirect descriptions | 3/6 | 1/6 |
| Rescheduled events | 6/6 | 1/6 |
| Same terms or codes in different contexts | 6/6 | 0/6 |
| Questions requiring two records | 5/6 | — |

All six unanswerable search prompts returned candidates in all three conditions. That is a retrieval observation. No answer was generated in these controlled checks. One paired question asks for two uses of PR-31, but after expansion there are more than two valid uses. The original two labels stayed fixed. Treat that miss as ambiguity as well as a retrieval limitation. Excluding it gives 25/29 in the larger archive.

### Where the 20 missed reviews went

- **Three shared-code collisions.** MX-17, LX-22 and PR-31 each belonged to eight records. Each target ranked first by raw cosine. The code lookup walks newest first and fills the three available slots before semantic matches are considered. Reversal recovered all three. An exploratory replication using 12 shuffled orders, seeds 0–11, included the targets 9/12, 4/12 and 5/12 times respectively. The other 21 proposal outcomes stayed stable. The initial three runs reproduced exactly.
- **Three date exclusions.** The postponed supper, kiln delivery and suit fitting each matched the original first with cosine between 0.867 and 0.890. Their titles kept the same words but carried a new ISO date. The recurring-journal exception suppressed them. It also correctly let through a genuinely different kiln delivery. A date change alone cannot settle the distinction.
- **Fourteen other writes received no review.** None passed the similarity and lead checks. Twelve targets still ranked in the first three. A mint-pot translation and a description of the upstairs projector remote ranked 91st and 41st. Reordering a shortlist would not recover those two.

On 17/24 writes the tool returned `saved` without review. On three it prompted with only unrelated candidates. These are potential fragmentation risks. The benchmark discarded the proposed writes after measuring them. The larger archive added 18 code collisions and 982 templated household records together. The comparison tests interference from those records and does not isolate database size alone.

## Three-session agent handoff

Three separate GPT-6-Luna participants built, edited and read one synthetic archive through the universal MCP menu. Each saw only its own requests and the live tools. The experiment used 18 build calls, 28 edit calls and 19 read calls. [Complete synthetic tool trace](transfer-handoff.jsonl)

| Phase | Result under the frozen criteria | Qualification |
| --- | --- | --- |
| Build | 5/5 | The family chat and tool swap both called Pocket Comet remained independent. |
| Edit | 5/5 final-state checks | Four rejected tool calls and three unnecessary backdated revisions. The effective history is wrong. |
| Read | 8/8 answers | Included the unknown membership fee, historical return location and both linked records. |

The editor renamed the swap to Pocket Orbit, updated its drop box from a Spanish request, reused the existing float detail, kept a departure report pending and preserved the power-tool exception while changing the hand-tool loan period. The final state had five active identities and one pending report. The reader opened the old drop-box revision. It checked the active float record without opening the pending queue, so its cautious answer about a departure was correct but incomplete as an investigation. It used earlier reads in the same session to describe the two linked records. The archive's logical contents were unchanged by reading. SQLite integrity and foreign-key checks passed.

### A correct final answer masked a bad history

The edit task specified no date. The editor supplied a date-only value for all three renames. UTC midnight preceded creation of the records that afternoon. After three expected-revision errors, it removed the guards, created backdated states, and later wrote the same changes again at a later time. A drop-box edit then hit a same-time collision and succeeded on retry. Looking back with the final knowledge cutoff gave these results for the same permanent ID on December 14, 2026.

| Effective time UTC | Swap name |
| --- | --- |
| 00:01 | Pocket Orbit |
| 15:27 | Pocket Comet |
| 15:30 | Pocket Orbit |

Only one rename was requested. The user never supplied those times. The database applied the timestamps the agent chose. This exposes a weakness in the interaction between the tool and its caller, even though the final values met the predeclared checks.

## Implications

1. Rank all relevant same-code matches before truncating. Test that changing insert order does not eject the best semantic match.
2. Separate recurring events from reschedules using evidence of continuity. Evaluate effects on interruption rates as well as missed matches.
3. Make the default for undated edits explicit. Surface an actionable warning when an edit predates the first state or will leave the current value unchanged.
4. Evaluate any changes against fresh unseen scenarios. These cases are now diagnostic regression examples. The previous 40/40 on a different, tuned set does not estimate reliability on real personal archives.

## Reproduce

Install the project requirements and the local `qwen3-embedding:0.6b` model. The controlled test uses the real universal MCP tools with cached embeddings for identical inputs. It seeds the initial archive directly so the review policy cannot choose which records make it into the benchmark. Both roles use the same database implementation. The [recorded results](transfer-results.json) include model and fixture fingerprints, returned IDs, raw ranks and every shuffled shortlist. Labels are zero-based positions in the original archive, independent of insertion order. Raw ranks are one-based. They use plain cosine before tool-specific rules.

```powershell
./.venv/Scripts/python.exe -B transfer_run.py --shuffles 12
./.venv/Scripts/python.exe -B -m unittest test_transfer
./.venv/Scripts/python.exe -B handoff_trial.py seed fresh_handoff
'{"phase":"build","list":true}' | ./.venv/Scripts/python.exe -B handoff_trial.py agent fresh_handoff
```

The first command writes under `.stress/embedding_trials/`. The offline tests check the harness and recorded labels, not a minimum accuracy. For the handoff, use a fresh agent for each phase in order, `build`, `edit`, `read`. Follow the [external agent bridge protocol](universal-memory.md#reproduce) with `handoff_trial.py` instead of `agent_workflow.py`. Keep a copy of the archive after each writing phase for separate grading. This single handoff and the deliberately hard synthetic probes do not establish an everyday error rate.
