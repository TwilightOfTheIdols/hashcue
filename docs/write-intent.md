# When should a writer skip a similarity warning?

December 14, 2026 · Local Qwen3 0.6B embeddings · Synthetic archives

**Keep one optional exclusion in the Python importer. Leave the agent tools unchanged.** The importer knows which row is the heading. A general-purpose writer can mistake an existing memory for a new item.

## Linked journal replay

I replayed the [year simulation](year-simulation.md) from scratch using the 20 original recorded writer calls, eight headings and 365 daily entries. This comparison held the agent's decisions fixed by acknowledging reviews to preserve the original writes, including mistakes. It measures the number of review responses, not live agent success.

| Test | Baseline at `cb367b4` | Importer with `distinct_from` |
| --- | ---: | ---: |
| Daily entries needing review | 109/365 | 0/365 |
| Headings needing review | 5/8 | 5/8 |
| Recorded writer calls needing review | 5/20 | 5/20 |
| Checkpoint queries finding the target in the first two | 34/34 | 34/34 |
| First 120 daily entries, standard dates and codes | 35/120 | 0/120 |
| Same 120, month names in titles | 114/120 | 113/120 |
| Same 120, standard dates without dispatch codes | 117/120 | 113/120 |

Every baseline daily interruption in the full year suggested only the entry's own heading. The final run avoided 109 retries. The 393 memory rows and 379 links agreed on content and identities, excluding run-specific timestamps. SQLite integrity and foreign-key checks passed. Universal recall found the right journal first on 364/365 dates and in the first five on all 365.

The last three rows come from separate sequential imports with all eight headings and no other records. Month names use `%B %d, %Y`. The no-code variant strips the final dispatch sentence. The remaining interruptions come from similar entries under the heading. A heading exclusion cannot settle whether two similar entries are repeats or separate events.

## What if a writer makes the wrong assumption?

I used the 30 original records from `embedding_trials.write_fixture()` under a common heading. Each of 20 repeats and 20 edits from the test split was submitted as a fresh creation against the same initial state, rolling back each attempt. A hit requires the real original in the suggestions.

| Original's relationship to proposal | Default | Skip all similarity checks | Exclude only the linked parent |
| --- | ---: | ---: | ---: |
| Another entry under that parent | 40/40 | 7/40 | 40/40 |
| The parent itself | 40/40 | 7/40 | 7/40 |

The last row is deliberate misuse. Excluding the record that actually needed editing allowed 18 repeats and 15 edits to become new records. This is why the importer must know the two identities are different. A title collision, shared code or explicit dated parent can still prompt for review.

## Live writer trials

Six fresh GPT-6-Luna writers each received [the same 14 requests](../write_intent_trial.py) on an empty archive through the universal MCP bridge. They saw the normal tool descriptions for their version. They could batch calls, so ordering and interleaved retries varied. The baseline is the shipped agent interface. The remaining rows are experiments.

| Interface | Calls | Review responses | New option uses | Tool payload tokens |
| --- | ---: | ---: | ---: | ---: |
| Baseline A | 25 | 4 | — | 2,627 |
| Baseline B | 24 | 3 | — | 2,472 |
| Broad flag | 25 | 3 | 2 | 2,456 |
| One ID, tool description only | 28 | 4 | 0 | 2,947 |
| One ID, added guidance A | 30 | 4 | 1 | 2,828 |
| One ID, added guidance B | 36 | 3 | 1 | 3,252 |

Token estimates sum compact JSON for each tool name and arguments plus each response with `o200k_base`. They exclude tool schemas, instructions, reasoning and final answers. Both guided participants used the exclusion for the two people named Sam. Replaying their actual writes without that argument showed that it avoided one review between them. The guided condition also shortened the review text. These few observations cannot establish a causal effect or predict average cost.

All six archives contained the nine expected active identities, five required links and one isolated pending report. Both screening updates were correct. One baseline writer added a redundant Wednesday revision and one guided writer rephrased the bike entry as an edit. There were no duplicate identities. All six archives passed integrity and foreign-key checks.

To repeat the baseline, run `python write_intent_trial.py seed example` with a fresh name. Send `{"phase":"write","list":true}` on stdin to `python write_intent_trial.py agent example` and use the [JSON action format](universal-memory.md) for each request. Inspect `.stress/workflow/example/events.jsonl` and `trial.sqlite3`. The discarded experimental flags are absent from the live menu.
