# Does “latest” help Luna find earlier values?

The [revision search trial](evidence-results.md) tests automatic previews and indexing the text of dated revisions.

Keep the numeric fields for now. The compact label cost about 2% less on identical calls, but it did not improve answer quality. One reader accounted for the entire accuracy difference.

| Measure | Numeric fields | Compact label |
| --- | ---: | ---: |
| Historical questions, first order | 18/18 | 14/18 |
| Historical questions, shuffled order | 18/18 | 18/18 |
| Other questions | 36/36 | 36/36 |
| All questions | 72/72 | 68/72 |
| Recall calls | 78 | 76 |
| Read calls | 140 | 132 |
| Reads with history | 91 | 91 |
| Tool payload tokens | 45,834 | 42,602 |

## What went wrong

The first compact reader on the agent-directed archive missed questions 4, 6, 10 and 14. It read the pilot and second episode twice with `2 of 2 (latest)` in the results, then answered with the revised time and room when asked for the originals. It also missed the old key location and taxi cap. For the bike, it opened a duplicate single-version record and requested its original. The earlier parking location belonged to another memory ID.

The reader never retrieved the required earlier values on those four questions. The other compact reader on the same archive retrieved all four in the shuffled run. Eleven of the twelve readers got every question right. The [previous numeric trial](version-results.md) scored 66/72 with the same numeric interface. These repeated sessions show substantial reader variation and leave little room for improvement on this question set.

## What the label costs

| Per occurrence on these traces | Numeric tokens | Compact tokens | Occurrences |
| --- | ---: | ---: | ---: |
| Only one write | 8 | 0 | 381 |
| Latest of multiple writes | 8 | 10 | 657 |
| Earlier write | 8 | 7 | 4 |

The explicit suffix costs two extra tokens compared with the numeric pair on a latest result. Omitting the fields for singletons more than offset that cost in these archives. Reformatting the numeric group's exact calls saved 892 of 45,834 tokens. Replaying the compact group's calls in both formats gave 42,602 compact versus 43,448 numeric. Both comparisons save about 2%. The observed 7.1% decrease between groups also includes differences in chosen calls.

Counts use `o200k_base` on compact JSON tool calls and results, excluding model reasoning, chat, instructions and tool schemas. I verified the displayed positions or omissions on all 1,042 recall matches and read results against the recorded revision order. The comparison includes only four earlier-version labels, since a history read usually shows the current state at the top and earlier values within the history array.

## What we compared

Twelve fresh GPT-6-Luna readers used the same [three episode archives](episode-results.md), two question orders and [scoring criteria](version-results.md) as the numeric counter experiment. Each reader saw 12 questions at once and could batch up to eight tool calls. Each archive had a fresh reader for each format in each order. The groups shared the same universal read-only MCP tools at `abc28a5`, Qwen3 0.6B embeddings and instructions. No reader was told about the comparison. A usage limit interrupted one compact session in the second round. The same reader resumed and all its calls count.

The [trial bridge](../version_trial.py) changed only what the agent saw after a tool call. It formatted the two numeric fields as `"version": "2 of 2 (latest)"` for the last recorded write, used `"version": "1 of 2"` for an earlier write and omitted the hint entirely for singletons. The intervention combines wording and omission. This experiment cannot isolate their individual effects on accuracy.

“Latest” refers to the last write recorded by the knowledge cutoff. The currently effective state can be different. I checked the separate Harbour example with four recorded home cities. Today's state showed `3 of 4` and a read for the future date showed `4 of 4 (latest)`. A cutoff before any writes produced an unknown result with no hint.

## Repeating the comparison

Start from the [episode protocol](episode-protocol.md), keeping the archived `late.sqlite3` and `config.json` in each episode folder. For each label in `GROUPS`, run `python version_trial.py seed LABEL` once in a clean trial directory. Give a fresh reader `python version_trial.py agent LABEL` with `{"phase":"read","list":true}` on stdin. Use that command with the standard [JSON actions](universal-memory.md) to log calls and answers. Map each zero-based case back to the episode question via `ORDERS`. Historical question IDs are 4, 6, 8, 10, 14 and 19.

The 96 offline regression tests passed. All twelve copies passed SQLite integrity and foreign key checks, and memory, revision, link and cue tables matched the pre-read snapshots.
