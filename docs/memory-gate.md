# Advisory memory flags

The experimental local chat host scores ordinary user turns with the independent
[Jev-Style 0.8B v3 GGUF model](https://huggingface.co/chaoliangUNSW/Jev-Style-0.8B-Decision-v3-GGUF).
These results apply to the Q4_K_M build only. No hosted Jev service was tested.
Keep this off by default. It did not improve incidental saves in this trial.

## What the host does

1. The host handles `/private TEXT` and recognized opt-outs in isolation. They go
   to the local answering model with no tools, no history and no classifier.
   Use `/private` for explicit control. The existing `NO_SAVE` pattern only recognizes
   some phrasings. `/memory TEXT` bypasses scoring for manual tools, subject to that guard.
2. The classifier sees the latest message. Only the context variant also sees up
   to 600 trailing characters from the previous user turn. There is no database
   lookup or assistant output in this input.
3. A score at or above the threshold adds a fixed system hint during this turn.
   The main model sees neither the score nor the classifier's raw output.
   Both flagged and unflagged ordinary messages have the same universal MCP tools.
   Only the chat model decides whether to call them. The hint never enters history.
4. Incidental writes keep the answer and append the tool receipt. Scoring errors,
   including input budget errors, warn and fall back to manual tools.
   The answering model still has its own 4,096-token context limit.

## Findings from the local trial

Before scoring new data, we used the existing instruction suite with 9 positive
and 24 negative turns. We minimized false positives plus three times false
negatives across the four primary prompts and 11 thresholds in [gate_trial.py](../gate_trial.py).
The extra weight assumes a missed memory is more costly than a mistaken hint,
which the model can ignore. The selected filter prompt at 0.05 caught 9/9 with
12/24 false positives in development. We froze that choice.

[The holdout](../gate_cases.py) has 66 synthetic turns in 13 conversations.
One privacy turn bypassed the classifier. Each of the 23 positives contains at
least one new reusable fact. The other 42 include temporary instructions,
questions, restatements and fictional or hypothetical material. The labels
are judgments about future usefulness, not user-verified preferences.

| Prompt at 0.05 | False positives / 42 | False negatives / 23 | Precision | Recall |
|---|---:|---:|---:|---:|
| Broad importance | 42 (100%) | 1 (4.3%) | 34.4% | 95.7% |
| Concrete personal facts | 26 (61.9%) | 6 (26.1%) | 39.5% | 73.9% |
| Facts with exclusions, locked | 28 (66.7%) | 6 (26.1%) | 37.8% | 73.9% |
| Same with previous turn | 23 (54.8%) | 6 (26.1%) | 42.5% | 73.9% |
| Declarative, exploratory | 29 (69.0%) | 3 (13.0%) | 40.8% | 87.0% |

Prompt text lives in [memory_gate.py](../memory_gate.py). The fifth prompt was
added after development and was ineligible for selection. The 0.05 threshold is
a decision cutoff, not a measured probability of future usefulness.

| Filter threshold | True positives | False positives | False negatives | True negatives |
|---|---:|---:|---:|---:|
| 0.05 | 17 | 28 | 6 | 14 |
| 0.10 | 15 | 14 | 8 | 28 |
| 0.20 | 4 | 3 | 19 | 39 |
| 0.50 | 1 | 0 | 22 | 42 |

The bare fact prompt at 0.10 had 11 false positives and 7 misses. This is an
exploratory comparison on already seen data. A fresh set would be needed to
validate changing the settings. The locked policy cost 46 on the holdout.
Hinting every time would cost 42 under the same weighting.

The locked scorer gave the forwarded theatre thread 0.173 without a personal
update and 0.163 with a new film club role. Both triggered a hint. It missed
the club name correction, a dishwasher replacement and both race results.
No threshold separates the two theatre messages in the intended direction.

On six CPU threads, model startup took about 2.1 seconds. Median filter scoring
took 1.03 s on the holdout, with a 1.49 s empirical 95th percentile and 2.87 s
maximum. The average input was 146 classifier tokens. The paired chat run
measured 1.27 s median and 30.25 s total for 23 scored turns. Some experiments
ran concurrently, so these are approximate interactive costs.

## Did the chat model actually write?

The first six holdout conversations were designated for paired testing.
Qwen3.5 4B via Ollama answered 24 turns per policy at temperature zero with
real MCP sessions and a fresh SQLite database per policy and conversation.
The host used identical tools, receipt handling and privacy rules across arms.
We inspected tool calls and database rows after each turn. The positive unit
is a turn with a correct new save, even if it contains several facts.

| Policy | Hints | Useful turns saved / 9 | Unwanted write turns / 15 | Recall calls | Chat rounds | Prompt / generated tokens |
|---|---:|---:|---:|---:|---:|---:|
| Manual | 0 | 1 | 0 | 23 | 49 | 60,872 / 2,639 |
| Locked flag | 15 | 1 | 0 | 28 | 54 | 69,700 / 2,925 |
| Always hint on eligible turns | 23 | 1 | 0 | 23 | 49 | 61,144 / 2,547 |

Every arm saved only the Korg purchase. The flag reached 7/9 positive turns.
Qwen ignored six useful hints and all eight false alarms. One of the 15
negative turns was isolated by the privacy guard. Each arm missed 8/9 useful
turns. These are single runs with small denominators. There is no evidence
here about stronger main models. Token counts sum Ollama's reported counts
across tool rounds including repeated context. They are not unique tokens,
and the 14% higher total in the gated arm includes extra searches.

Four separate explicit requests beginning with “Please remember” saved all
four facts correctly in clean databases. In a follow-up with eight isolated
messages and a forced positive flag, both the original hint and a more direct
first-action instruction saved 0/4 incidental facts and 0/4 decoys.
The same purchase that worked as a standalone announcement went unsaved
when followed by a sequencer question. Prioritize testing how the main model
handles mixed tasks before tuning the classifier further.

## Reproduce on Windows

Start with the normal project environment and local Ollama models. The optional
build needs MinGW-w64, CMake, Ninja, curl.exe and tar.exe on PATH. Close any
active scorer before rebuilding. Use only a trusted local build directory.
The setup script checks pinned file hashes and builds a native CPU executable.

```powershell
uv pip install --python .venv/Scripts/python.exe tokenizers==0.23.2
./setup-jev.ps1
$python = ".venv/Scripts/python.exe"
$model = ".stress/jev-gguf"
$out = ".stress/gate-replay"
& $python memory_chat.py --memory-gate $model --db .stress/flag-demo.sqlite3
& $python gate_trial.py $model $out
& $python gate_trial.py $model $out --statement
& $python gate_chat_trial.py $model $out
& $python gate_hint_trial.py "$out/hints.jsonl"
```

Use `--gate-prompt` and `--gate-threshold` in chat to vary the policy.
The trial scripts write synthetic scores, model responses and database snapshots
to the chosen output directory. Use a new output directory for each run.
