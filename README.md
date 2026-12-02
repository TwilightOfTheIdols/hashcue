# HashCue

Local memory for AI assistants. HashCue saves notes in SQLite, finds them by meaning, and follows links between related memories. Corrections retain the original version.

## Try it

With Python 3.12+, uv, and Ollama installed, start Ollama and run these commands in PowerShell.

```powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
ollama pull qwen3-embedding:0.6b
ollama pull qwen3.5:4b
& ./.venv/Scripts/python.exe memory_chat.py
```

Say “Remember that my Eiffel Tower tickets are at 4 p.m.” Type `/new`, then ask “When are my tickets?”

## Connect an MCP client

Use stdio with the absolute path to the virtual environment’s Python executable as the command and the absolute path to `memory_server.py` as its first argument. Add `--db` and a database path to choose where memories are saved.

The server uses the embedding model. The chat model download is for the bundled chat demo.
