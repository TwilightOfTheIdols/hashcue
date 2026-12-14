# HashCue embedding experiments

December 14, 2026 | [Measured results](embedding-results.json) | [Synthetic cases](../embedding_cases.py)

## Finding existing information

| Model | Indexed text | Relevant first | Complete at 3 | Complete at 5 | Complete at 10 |
| --- | --- | ---: | ---: | ---: | ---: |
| 0.6B | Whole | 34 | 34 | 43 | 44 |
| 0.6B | Split | **38** | 34 | **43** | **45** |
| 4B | Whole | 33 | 33 | **43** | 44 |
| 4B | Split | 31 | 26 | 31 | 40 |

Counts are out of 45 answerable questions. Splitting the small model fixed seven first-place misses and introduced three new ones. Its two incomplete top-five answers each needed four records. The larger model's split configuration missed six update questions, six four-record questions and two two-record questions at five. Query breadth and model choice both affected the results.

The small model's whole-text baseline is the existing search configuration for these records. Keep it as the default while testing the split version on more diverse data. At the current five-result budget the two found complete evidence equally often. The extra cost of the second index may be justified for an agent that typically reads only its first result.

## Finding a write target

| Model | Index | Base first /40 | With lookalikes first /40 | With lookalikes top three /40 |
| --- | --- | ---: | ---: | ---: |
| 0.6B | Whole | 40 | **40** | 40 |
| 0.6B | Split | 39 | 33 | 39 |
| 4B | Whole | 40 | 39 | 40 |
| 4B | Split | 40 | 34 | 40 |

The small whole model put the intended original first even with near twins. The large whole model ranked a kayak inspection above the original kayak location for one paraphrase. The small split model ranked the updated Skyhook deployment branch outside the first 100. The title changed from "Web app deployment" to "Skyhook production" and the body mentioned only the new branch. Joining the two fields let the model use both clues at once.

## Can a similarity threshold decide that a write is redundant?

| Model | Index | Repeats caught /20 | Edits lost /20 | Separate records lost /20 | Journals lost /305 | Total false merges | False merges after ID veto |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | Whole | 11 | 6 | 12 | 305 | 323 | 16 |
| 0.6B | Split | 2 | 5 | 14 | 305 | 324 | 17 |
| 4B | Whole | 17 | 8 | 14 | 305 | 327 | 19 |
| 4B | Split | 1 | 6 | 16 | 305 | 327 | 20 |

All columns use a hypothetical 0.84 merge cutoff. The last column also checks conflicting identifiers. That check prevented every journal collision here, and retained the same repeat counts. Even after this check, the 0.6B whole model would lose five edits and eleven distinct memories. Calibrating the cutoffs to avoid every false merge on the calibration set caught **zero** of the 20 held-out repeats in all four configurations. Those cutoffs still lost between 5 and 56 other entries. The false merge counts are heavily influenced by the repeated journal template. They do not estimate error rates in a personal archive.

**Recommendation.** Keep whole vectors for finding write candidates. On a potentially redundant save, show the agent a short list of existing IDs with their current content. Preserve conflicting information until it can tell whether the proposal is an edit or a separate observation. Test this behavior on natural write sequences before changing the universal menu. Similarity alone is unsafe as an automatic merge decision.

## Cost on this machine

| Model | Index | Raw vector storage per entry | Ollama model VRAM | Query median | Write embedding median |
| --- | --- | ---: | ---: | ---: | ---: |
| 0.6B | Whole | 4 KiB | 2.13 GB | 180 ms | 181 ms |
| 0.6B | Split | 8 KiB | 2.13 GB | 180 ms | 193 ms |
| 4B | Whole | 10 KiB | 4.06 GB | 205 ms | 198 ms |
| 4B | Split | 20 KiB | 4.06 GB | 205 ms | 224 ms |

Float32 storage excludes SQLite, extra cues, indexes and history. VRAM is the per-model resident allocation reported by Ollama, measured in decimal GB. Both models were loaded. Each timing is the median of 24 warm local HTTP calls through the existing Python client, excluding nearest-neighbor search and database writes. Split writes send both fields in one request. Both search policies use the same query embedding. See [machine-readable results](embedding-results.json) for p95 latency, model digests, per-case lookalike ranks, calibrated cutoffs, and pairwise scores. The AUC fields measure how often a correctly matched repeat scored above each negative type, counting ties as half.

## Method

Both Ollama models ran locally on an RTX 2070 SUPER with 8 GiB of VRAM. Each used a 2,048-token context with truncation disabled. The cache keys include the model digest and a hash of the synthetic inputs. No personal records were used. All counts below are observations on this fixture. Nine sets of related questions share templates, so small score differences are weak evidence.

**Retrieval.** The test regenerates the 3,000 shuffled records from `holdout_data.py`. Their combined text matched the original database exactly. Of 54 queries, 45 have one or more gold records. The other nine have no supported answer and are excluded from accuracy. A search still returns candidates for those nine. A first-place hit means one relevant record came first. Completeness requires *every* required record within the first K results. The test uses the current query instruction, cosine scores and literal nickname priority. It scores the index directly without invoking an agent. The 0.6B whole index reproduced the same top-five sets as the previous universal run on all 54 queries. Only the order of fourth and fifth differed on one unanswerable query.

**Representations.** Whole embeds the title and body together. Split embeds the title and body separately, then averages the two cosines with equal weights. Search uses one query vector for both fields. Write comparisons use title against title and body against body. The subject proxy is the existing title. No model rewrote or normalized subjects. This is one scoring rule. It does not test every way of representing identity. New writes here are ordinary title/body pairs. Production entries created with a timeline currently index only their title.

**Writes.** Each of 30 manually authored groups has a saved original and three independent proposals. One repeats it, one updates it and one deserves its own record. The first 10 groups and first 60 of 365 templated journals are reserved for calibration. The scored cases comprise 20 of each proposal type and 305 journals. The bank includes the 30 originals, the 3,000 search records and 365 journals. A journal can see only earlier journal days plus the non-journal bank. A separate harder retrieval pass adds each group's distinct third proposal to the bank before testing the repeats and edits. For example, a system looking for a piano lesson for June must now distinguish another lesson for Jude. The first pass measures the base case. The harder pass is exploratory and was added after observing the small model's strong base ranking.

**Duplicate rule.** A false merge here means that a hypothetical rule would suppress a real edit or independent record, or attach a repeat to the wrong original. No actual merges were made. The fixed 0.84 cutoff is borrowed from the classic warning setting for comparison. The universal interface does not enforce it. The calibrated cutoff is just above the highest unsafe score on the calibration set, calculated separately per configuration. The identifier veto keeps the 0.84 cutoff but rejects a match if both texts contain compound identifiers and the sets differ. Dates and dispatch codes count. This exploratory check benefits from the journal template. A changed code can itself be an update.

## Blind agent review

Two fresh GPT-6-Luna participants saw the same shuffled inputs, each consisting of a proposal and three candidates from the original 0.6B whole index. No gold labels or scores were shown. The non-crowded bank supplied the correct target first on all 40 positive cases. This is an easier task than choosing among several plausible identities. The set includes all 60 scored proposals plus 20 randomly sampled held-out journal days. A correct decision requires both the action and target. This exercise classified proposals without writing through MCP.

| Trial | Repeat | Edit | Separate | Journal | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| One ordered response | 15/20 | 12/20 | 10/20 | 16/20 | 53/80 |
| Numbered batches of ten | 20/20 | 20/20 | 13/20 | 20/20 | 73/80 |

The second trial also had a more explicit instruction about dates and changed values. Position errors in the first trial are possible. The difference cannot be attributed to batching alone. Several intended distinctions are underdetermined from wording alone. In the second trial the model treated a July cabin booking as an edit to a June booking and a lesson for Jude as a change to June's lesson. If either could be correct, clarification protects both records.

[The two sets of decisions](embedding-review.jsonl) use zero-based indices. `index` addresses the rows returned by `write_fixture()`. Candidate indices address the concatenation of the 30 originals, 3,000 background documents and 365 journals, in that order. The result codes `repeat1` and `edit1` indicate the first candidate.

## Reproduction

Use the project environment and a local Ollama service. The command below builds only synthetic vectors and reports under `.stress/embedding_trials/`. Existing batches are reused by digest. Running the script again only recomputes missing vectors, scores and warm timings. External Luna decisions are recorded separately.

```powershell
ollama pull qwen3-embedding:0.6b
ollama pull qwen3-embedding:4b
./.venv/Scripts/python.exe -B embedding_trials.py
./.venv/Scripts/python.exe -B -m unittest test_embedding_trials
```
