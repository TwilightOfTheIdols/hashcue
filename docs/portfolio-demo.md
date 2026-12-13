# HashCue: when a close match is not evidence

HashCue is a local MCP memory server for AI agents. It stores notes in SQLite, retrieves by meaning with local Ollama embeddings, and can check an explicit reference against the current record before returning it as evidence.

## Run the demo

From the repo, with the requirements installed in `.venv`, Ollama running, and `qwen3-embedding:0.6b` available:

```powershell
& ./.venv/Scripts/python.exe -B portfolio_demo.py
```

On Linux or macOS use `.venv/bin/python -B portfolio_demo.py`. No chat model is needed. The runner starts the actual MCP server over stdio and uses a temporary SQLite database seeded with eight fictional decisions. It never opens the regular memory database. The JSON output includes every query and both sets of returned references. An unexpected result from the exact-anchor path fails the run.

## One-minute walkthrough

1. **Set up the ambiguity (0:00-0:20).** Show the Atlas notes for Seattle (`AT-17`, a read-only dry run) and Portland (`AT-170`, ship only the schema migration).
2. **Try the near match (0:20-0:55).** Ask for `AT-170`. In the recorded run, semantic-only recall put `AT-17` first. The exact-ID path returned only `AT-170`. Open that record and read the decision.
3. **Show when it declines (0:55-1:15).** Ask for the entirely unsaved `AT-71`. Then ask for `AT-17` in Portland. Each query returns plausible neighbors without anchors, but neither has a current record satisfying the supplied clues.
4. **Show the result and its limits (1:15-1:30).** The table measures candidate retrieval for a small synthetic fixture, not answer accuracy or performance on a large corpus.

## Recorded run

December 3, 2026. Real MCP stdio server, local Ollama, `qwen3-embedding:0.6b`.

| What was measured | Semantic-only | With exact anchors |
|---|---:|---:|
| Supported queries with the intended record returned | 8/8 | 8/8 |
| Unsupported queries that still returned candidate records | 4/4 | 0/4 |

Semantic-only uses the default top five; the guarded path scans up to ten candidates before filtering. Candidates are not answers. This fixture does not test arbitrary paraphrases, end-to-end agent behavior, or exhaustive database lookup. A no-match result means the current candidates did not satisfy the required anchors.

Reproducing the test needs no API key, cloud account, or private project data.
