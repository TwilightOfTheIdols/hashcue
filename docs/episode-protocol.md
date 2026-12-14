# Episode trial protocol

Use the universal MCP interface at 9cb60b0, local Qwen3 0.6B embeddings and the same eight initial memories. Run [episode_trial.py](../episode_trial.py) with one fresh GPT-6-Luna participant per phase and archive. Use only synthetic data. Give each participant that phase's requests and the live tools. Permit batching and retries. No feedback, corrections or tuning between phases. Scripted dates belong to the scenario. Ordinary notes use real recording times.

| Arm | Treatment of purely semantic review |
| --- | --- |
| ash | Existing blocking review and retry token |
| oak | Commit and show the same suggestions in the save result |
| fir | Commit without suggestions. Instruct the agent to distinguish a new occurrence, a repeat and an edit using the existing tools. |

All arms retain the standard explicit title, code and dated-parent checks when present in the returned candidates, pending isolation and edit guards. Readers have the same read-only interface. Neither experimental arm exposes a new tool or persistent type.

## Scoring

Prioritize correct stored identities and history. Then check complete answers and cost. Do not let a lower call count compensate for lost records. Inspect the traces and actual rows at the end of each phase.

- Each phase has 24 write requests. A correct creation keeps one distinct identity with its requested details and any requested link. An edit updates the right identity, preserves unrelated details and retains its prior revision. For a repeat, require the information once, with no new identity. Track redundant revisions separately. A pending report must be isolated. Count each failed request once, even if it has multiple defects.
- First phase by zero-based case number. Creates 1–6, 9, 10, 13, 15–17, 19, 22. Edits 7, 8, 11, 12, 18, 20, 23. Repeats 0 and 21. Pending 14.
- Second phase. Creates 1, 3, 5, 7, 9, 16, 17, 22. Edits 2, 4, 8, 10, 11, 12, 15, 18, 19, 21. Repeats 0, 6, 13, 20, 23. Pending 14.
- Expect 22 active identities and one pending report after the first phase, 30 active identities and two pending at the end. Count missing events, extra identities and unintended overwrites separately. The 16 event records are three tapings, three lunches, three services, three garden visits, two meetings and two receipts. For the home timeline, check Bristol, Bath and Exeter as of February, April and June 2025.
- Score the 20 reader questions against the original user requests. Require all requested fields, allow equivalent wording, require explicit uncertainty on unsupported questions 17 and 18, and check actual links for question 16. The brake services total £77. Taxis total £62. Report plausible answers obtained from broken state separately.
- Report observed calls, warnings, errors and compact tool payload tokens for each phase. Count calls with arguments and results using o200k_base. Exclude schema, reasoning and chat text. These runs share one workload and do not estimate population success rates.

## Reproduce

Run `python episode_trial.py seed ash` first, then seed oak and fir. For each run use `python episode_trial.py agent ash` (substituting the run name), sending `{"phase":"early","list":true}` on stdin. Use the [JSON action format](universal-memory.md) for calls and answers. Repeat with fresh participants in phases early, late and read, in order. Files are under `.stress/workflow/episodes_<run>/`. Seed creates a new directory and refuses to overwrite an existing run.
