# Do version numbers help Luna find earlier values?

The [follow-up trial](version-labels.md) compares numeric fields with a compact label such as `2 of 2 (latest)`.

Readers with the counters answered two more historical questions correctly in total. Overall accuracy was unchanged. I would treat the counters as a display aid. This trial gives little evidence that they reliably improve agent behavior.

| Measure | Without counts | With counts |
| --- | ---: | ---: |
| Historical answers, first order | 16/18 | 15/18 |
| Historical answers, shuffled order | 14/18 | 17/18 |
| All historical answers | 30/36 | 32/36 |
| Other answers | 36/36 | 34/36 |
| Total | 66/72 | 66/72 |
| Recall calls | 74 | 66 |
| Read calls | 132 | 124 |
| Reads with history | 77 | 66 |
| Compact tool payload tokens | 36,222 | 37,466 |

## What happened

The historical result depended heavily on one session. In the shuffled run on the agent-directed archive, the reader without counts missed four earlier values. Its counterpart with counts got all six historical answers right. On that same archive in the first run both readers chose a duplicate bike location with no prior state. The old parking location was on another ID.

The tool traces show a consistent failure. On all ten missed historical answers, the reader never opened all the relevant earlier values. On the other 62 it did. This checks evidence across the whole session, including calls for other questions. Both new mistakes on the other questions concerned the current taping schedule. One reader omitted the studios and another gave incorrect details.

The spare key shows why a hint alone can fail. One reader saw `version=2` and `versions=2` on memory 6, read only the current location and then gave the bike's old parking spot as the key's original location.

## Token cost

Removing just the two fields from the numbered responses saved 3,632 tokens on identical calls. The 330 recall matches accounted for 2,640 tokens and 124 reads for 992. That works out to 8 per item, 40 for five hits, and about 50 per question on these traces. With different tool use, the observed net difference was 1,244 tokens, or about 17 per question (+3.4%). Token counts use `o200k_base` for compact JSON calls and responses, excluding prompts, tool definitions, reasoning and answers.

## Method

Twelve fresh GPT-6-Luna readers each answered twelve questions against a separate copy of one of the three [episode archives](episode-results.md). Each archive had one reader per condition and order. Controls used commit `4c15fd5`. The variant added the one-based recording position and total writes known at the cutoff to each ordinary recall match and successful read. Tool descriptions, instructions, Qwen3 0.6B embeddings, ranking and history content were unchanged. No reader was told about the counters.

The [episode questions](../episode_trial.py) used zero-based IDs 1, 3, 4, 6, 7, 8, 9, 10, 11, 14, 17, 19 in the first round and 10, 11, 9, 14, 19, 7, 8, 1, 4, 3, 6, 17 in the second. The historical subset was 4, 6, 8, 10, 14, 19. Each reader saw the questions together and could batch up to eight calls at a time. I scored complete answers using the [episode criteria](episode-protocol.md).

| Missed question IDs | First, without | First, with | Shuffled, without | Shuffled, with |
| --- | --- | --- | --- | --- |
| Mandatory archive | None | None | None | 10 |
| Advisory archive | 4 | 6, 10 | None | 3 |
| Agent-directed archive | 6 | 6 | 6, 10, 14, 19 | 3 |

All 454 returned positions matched the stored revision order. All 149 archived writes across the three databases also passed exact and knowledge-cutoff checks. The 12 copies passed integrity checks and matched the source memory, revision, link and cue tables after the runs. The workload repeats a small set of questions. These scores cannot establish how much the fields help on unfamiliar data.
