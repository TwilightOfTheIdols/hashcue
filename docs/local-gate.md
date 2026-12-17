# Local memory flag trial

Use the mixed model for experiments. Leave the feature off by default. It improved recovery in two short Luna chats, but the always-remind policy came close and needed fewer MCP calls. Nothing here measures years of use or private user traffic.

## Try the mixed model

Extract the supplied `hashcue-minilm.zip` under `.stress/minilm` or use the training instructions below. From a HashCue checkout with the usual dependencies and Ollama models installed, run

```powershell
uv pip install --python .venv/Scripts/python.exe onnxruntime==1.32.0 tokenizers==0.23.2
.venv/Scripts/python.exe memory_chat.py --local-gate .stress/minilm/mixed --db .stress/experiment.sqlite3
```

The flag scores only the current user message. A positive result adds a one-turn system reminder. The answering model chooses whether to call the universal MCP tools, including on unflagged turns. There is no automatic database write or search. A score is not permission to retain information. Use `/private TEXT` for an isolated turn and `/memory TEXT` to bypass classification for manual work. The existing pattern for opt-outs recognizes only certain phrasings. The two automatic modes and Jev mode are mutually exclusive. Existing MCP clients are unchanged.

Each folder includes a quantized CPU model, tokenizer and validation threshold. `--gate-threshold` can override it. Inputs over 254 content tokens are scored in overlapping windows with a 32-token overlap. The maximum score controls the hint. More windows can increase false alarms, and a fact can depend on a qualification outside its window. A 2,000-word repeated-text stress case reached all 11 windows but the mixed model still missed the work-hours change at the end. The chat model's own context limit remains separate.

## Did Luna build useful databases?

Eight fresh GPT-6 Luna subagents worked through two scripted twelve-turn chats under four policies. The scenarios covered a magazine and a new observatory job. Each included an explicit save, indirect disclosures, a changed value, two facts in one turn and decoys. Agents received one user message at a time through a command adapter with live universal MCP tools and separate SQLite stores. Classifier hints were precomputed on the exact messages with the same code used by the CLI. Only the agent could issue a write.

| Policy | Hints / 24 | MCP calls | Saves or edits | Correct revisions / 2 | Current details recovered / 10 |
|---|---:|---:|---:|---:|---:|
| Manual tools | 0 | 5 | 2 | 0 | 2 |
| Always remind | 24 | 11 | 7 | 1 | 7 |
| Base MiniLM | 8 | 14 | 6 | 1 | 6 |
| Mixed MiniLM | 13 | 16 | 9 | 2 | 8 |

The mixed gate flagged nine of ten useful turns and four of fourteen negatives. No policy wrote on a decoy turn. Both mixed agents edited the existing record when the printer and monthly schedule changed. The magazine's name appeared in other notes without being identified as a magazine. Luna also skipped the proof reviewer despite receiving a hint.

For scoring, [probe.py](../experiments/gate/probe.py) replayed the writes from turns 0–11 into clean stores and verified status and revision IDs. A new MCP client issued five fixed queries per store and read the top three results. Credit required the specified words in a single current record. All credited hits ranked first. The job title and employer can come from the same record. In two early runs the same agent saw extra questions after turn 11 and one made a late write. Those turns are excluded, including that write. This measures retrievable evidence, not fresh agents' answer quality. One run per condition gives weak evidence about small differences.

## Classification

The [public dataset](https://huggingface.co/datasets/chris0809/memory-write-gate-20k) is synthetic with labels inherited from human-authored scenario families. We used the English subset and verified that no text or seed family crossed its train, validation and test boundaries. It provides 4,846 training, 1,147 validation and 895 test examples. Labels are not independently verified human judgments on each variation.

Both models fine-tuned the full [MiniLM-L6-v2 encoder](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) with a mean-pooled binary head. The mixed run included 146 additional hand-written messages independently labeled by Luna plus quotations and unrelated requests blended into both classes, totaling 7,115 training rows. Augmented rows inherit labels. Both runs balanced class weights within word-count bands, tried three epochs and selected the checkpoint minimizing false positives plus three times false negatives on validation. Thresholds were selected again after quantization on validation only. The multiplier reflects a preference for avoiding misses. Changing it can change the ranking.

| Evaluation set | Base FP / negatives | Base FN / positives | Mixed FP / negatives | Mixed FN / positives | Mixed ROC AUC | Word count ROC AUC |
|---|---:|---:|---:|---:|---:|---:|
| Public English test | 87/438 | 37/457 | 84/438 | 41/457 | .944 | .715 |
| Hard paired messages | 8/50 | 30/50 | 15/50 | 17/50 | .790 | .458 |
| Independently written pairs | 10/50 | 2/50 | 13/50 | 0/50 | .972 | .408 |
| Earlier HashCue trials | 13/66 | 18/32 | 12/66 | 11/32 | .845 | .763 |

The first [50 pairs](../experiments/gate/challenge.txt) were fixed before the first training run. Their weak results motivated the second run, making them diagnostic. A separate Luna agent wrote the [second 50 pairs](../experiments/gate/blind.txt) without access to training data or predictions. Those examples often use direct declarations. Neither set represents production prevalence. The earlier 98 messages have already been used for experiments.

The model still missed short updates like “My car's a Leaf” and flagged some speculative questions. On the hardest pairs it ranked the real update above the decoy 44/50 times, up from 35/50 for the base model. Substantial threshold overlap remained.

## Local alternatives on the hard pairs

| Model | Threshold | False alarms / 50 | Misses / 50 | ROC AUC | Median CPU ms |
|---|---:|---:|---:|---:|---:|
| Jev-Style 0.8B Q4 | .05 | 28 | 10 | .662 | 862 |
| Crivo 32M | .40 | 41 | 9 | .422 | 32 |
| Laya typed decisions INT8 | .05 | 34 | 17 | .539 | 1,140 |
| DeBERTa v3 xsmall NLI | .05 | 50 | 3 | .295 | 49 |
| Base MiniLM | .60 | 8 | 30 | .627 | 2.4 |
| Mixed MiniLM | .50 | 15 | 17 | .790 | 2.3 |

The comparison covers individual prompts and runtimes. It does not establish each model's best achievable performance. Jev kept the earlier filter prompt and threshold. The other three general models used a common declarative prompt with thresholds selected on the earlier 98 messages. NLI used entailment versus contradiction. The classifiers were evaluated separately from Luna. Lower AUC than chance indicates a poor scoring formulation on these examples. Latency includes warm tokenization and scoring, with some trials running concurrently. Jev used six threads and others four. See [results.json](../experiments/gate/results.json) for counts, hashes and timings.

Training on an RTX 2070 Super took 66 s and 102 s with peak PyTorch allocations of 2,270 and 2,687 MiB respectively. The mixed CPU model and tokenizer take 23.3 MB. Its public test median was 2.3 ms and p95 was 5.64 ms. The public test missed 9.0% of positives and flagged 19.2% of negatives. This falls short of the 5% miss target.

## Reproduce

Use a clean checkout for a new trial. The training environment is separate from the normal runtime. Public downloads are pinned in [fetch.py](../experiments/gate/fetch.py). The extra comparison models include Crivo under CC BY-NC 4.0 and are not included in the MiniLM bundle.

```powershell
uv venv --python 3.12 .stress/train-env
$p = ".stress/train-env/Scripts/python.exe"
uv pip install --python $p --index-url https://download.pytorch.org/whl/cu128 torch==2.8.0
uv pip install --python $p numpy==2.3.5 transformers==4.57.3 onnx==1.19.1 onnxruntime==1.32.0 sentencepiece
& $p experiments/gate/fetch.py .stress/gate-lab --comparisons
& $p experiments/gate/train.py .stress/gate-lab
& $p experiments/gate/evaluate.py .stress/gate-lab
& $p experiments/gate/compare.py .stress/gate-lab deberta laya crivo
& $p experiments/gate/fetch.py .stress/gate-lab2
& $p experiments/gate/train.py .stress/gate-lab2 --mixed
& $p experiments/gate/evaluate.py .stress/gate-lab2
```

Use the normal HashCue environment for [luna.py](../experiments/gate/luna.py). Assign each agent a fresh arm, show only the adapter output, and let it respond through JSON on stdin with `--send`. Send an answer string to advance or a list of tool-name and argument pairs for live tool results. Arms a/b/c/g cover the magazine and d/e/f/h the observatory, in manual, always, base, mixed order. When all arms are complete, run `python experiments/gate/probe.py .stress/gate-lab`. Re-running an arm in the same folder resumes it. Results can vary across model runs, drivers and library versions.
