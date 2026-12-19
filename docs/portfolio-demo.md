# Finding the right project code

The Seattle team approved a read-only dry run under `AT-17`. Portland approved a schema migration under `AT-170`. When asked about Portland’s code, semantic search ranked the Seattle note first. Adding `AT-170` to `required_anchors` returned only the Portland note.

## Run the demo

Follow the [setup instructions](../README.md#setup) and start Ollama. You only need the embedding model.

```powershell
& ./.venv/Scripts/python.exe -B portfolio_demo.py
```

On Linux or macOS use `.venv/bin/python -B portfolio_demo.py`. The script starts the MCP server over stdio and loads eight fictional decisions into a temporary SQLite database. It prints both result sets as JSON and fails if an anchored query returns an unexpected result.

Try looking up the missing code `AT-71`, or asking about `AT-17` in Portland. Neither has a record matching all the clues.

## Recorded run

December 3, 2026. Real MCP stdio server, local Ollama, `qwen3-embedding:0.6b`.

| What was measured | Semantic-only | With exact anchors |
|---|---:|---:|
| Supported queries with the intended record returned | 8/8 | 8/8 |
| Unsupported queries that still returned candidate records | 4/4 | 0/4 |

Semantic search returned the top five candidates. The anchored search checked up to ten. An empty result means none of those candidates matched all the anchors. This test measures retrieval on a small dataset. It doesn’t score the assistant’s answer.
