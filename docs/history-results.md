# Reading earlier memory text

The universal `read` tool now returns each revision's title and body with `history=true`. Ordinary reads stay the same. The tool description explains how to compare versions in one call. There is no new tool, storage type or migration.

## Repeat of the episode trial

Six fresh GPT-6-Luna readers answered the same [20 questions](../episode_trial.py), twice per archived database. I compared their submissions with the [previous six readers](episode-results.md). Readers had independent copies of the original databases and Qwen3 0.6B embeddings. Only the read phase ran again.

| Measure | Previous readers | New readers |
| --- | ---: | ---: |
| Earlier values and dated states | 16/36 | 29/36 |
| Other questions | 74/84 | 71/84 |
| All answers | 90/120 | 100/120 |
| Calls | 397 | 366 |
| Responses with history | 7 | 50 |
| Tool payload tokens | 46,186 | 51,555 |
| Payload tokens per question | 385 | 430 |

The clearest gains came from the old taxi cap (1/6 to 6/6), the old bike location (2/6 to 5/6) and the original repair amount (3/6 to 6/6). The original taping details and dated home addresses both stayed at 4/6. On the repair question, a single history response now shows both £24 and £29.

The new readers asked for history more often. Removing only the new fields from the same 50 responses saves 2,792 tokens, about 56 per history call. The rest of the 5,369-token difference comes from how readers used the tools. The read-only tool definitions grew from 298 to 301 tokens. Counts use `o200k_base` on compact JSON as in the [protocol](episode-protocol.md). Schema costs are separate. These are payload estimates, excluding chat and reasoning.

## Smaller batches

One reader reported truncated output from a large batch. I retained all scores and ran a separate check. Six more fresh readers used the same three archives, one per version and archive. Both groups received the same instructions to limit batches to eight calls and allow 12,000 output tokens per shell invocation. The earlier code came from `debf53e`.

| Measure | Previous tool | Updated tool |
| --- | ---: | ---: |
| Earlier values and dated states | 10/18 | 6/18 |
| All answers | 48/60 | 39/60 |
| Calls | 165 | 201 |
| Responses with history | 3 | 3 |
| Tool payload tokens | 19,107 | 23,284 |

**The gain did not repeat.** The updated reader for the agent-directed archive mixed up case numbers while reading, repeated searches, never requested history and scored 6/20. I kept the run. Readers with the new tool used history just three times in this check. Even a complete response cannot help a reader that stops after looking at the current value.

| Archive | Main repeat, new readers | Smaller batches, previous tool | Smaller batches, updated tool |
| --- | ---: | ---: | ---: |
| Mandatory | 13 and 20 | 17 | 16 |
| Advisory | 15 and 19 | 13 | 17 |
| Agent-directed | 15 and 18 | 18 | 6 |

Each score is out of 20. Across both comparisons the historical scores were 26/54 before and 35/54 after. Overall scores were 138/180 and 139/180. The two comparisons used different batching instructions, so treat those sums as descriptive only.

## Same records, direct comparison

I checked the seven records needed for the six historical questions in each archive. The original and second tapings require separate records. All 46 revision titles and bodies matched exact reads. With the correct memory IDs known, the 21 history calls cost 7,120 payload tokens. Fetching all 46 revisions separately cost 6,197 tokens even assuming all revision IDs were known in advance. The benefit is getting all the evidence for a record in one call. The API still needs the agent to choose the right record and request its history.

## Cost of long histories

I updated a synthetic desk assignment, changing only the desk number. Each body was one short sentence. The table counts result tokens for one read.

| Versions | Normal read | History with metadata | History with text |
| ---: | ---: | ---: | ---: |
| 1 | 88 | 149 | 172 |
| 2 | 94 | 227 | 273 |
| 10 | 94 | 803 | 1,033 |
| 100 | 94 | 7,283 | 9,583 |

History grows with the entire record. Keep it opt-in. For long records, use `historical=true` for the original, `valid_at` for a date, or `revision_id` for one known version.

## Scoring and limits

I scored answers using the [original criteria](episode-protocol.md), including all requested details and explicit uncertainty on questions 17 and 18. I counted asserting the potter had moved as an error even if the reader gave no destination. The six historical question IDs were 4, 6, 8, 10, 14 and 19. Scores reflect submitted answers. A correct answer alone cannot prove a supporting record was read.

The original comparison includes a reader who misnumbered eight answers. Some new readers needed a reminder to finish or submit their answers. None received corrections or answer hints. The tool description and response changed together, so the effect of the wording alone is unknown. These small runs reuse the same questions. They cannot establish a general success rate.

All 12 fresh database copies passed integrity and foreign key checks. Their memory, cue, revision and link tables matched the saved snapshots after reading. All 95 offline tests passed.
