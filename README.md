# HashCue

HashCue is a local MCP server for notes your assistant can use across chats. It stores notes in SQLite and uses Ollama to search them by meaning. Your assistant decides when to save or search.

## Setup

Install Python 3.12 or later, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/). Start Ollama, then run these commands from the repository in PowerShell.

```powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
ollama pull qwen3-embedding:0.6b
```

On Linux and macOS, use `.venv/bin/python` in place of `.venv/Scripts/python.exe`.

## Connect your assistant

Add HashCue as a stdio server in your MCP client. Use absolute paths for Python, the script and the database.

```json
{
  "mcpServers": {
    "hashcue": {
      "command": "X:/hashcue/.venv/Scripts/python.exe",
      "args": ["X:/hashcue/memory_server.py", "--universal", "--db", "X:/hashcue/notes.sqlite3"]
    }
  }
}
```

With `--universal`, the assistant gets three tools. It can search with `recall`, open a result with `read` and save or edit a note with `remember`. Leave the flag off for the [classic tools](docs/classic.md).

## Try it in the terminal

The bundled chat client also needs a chat model.

```powershell
ollama pull qwen3.5:4b
./.venv/Scripts/python.exe memory_chat.py --universal --db trial.sqlite3
```

Say “Remember that my Eiffel Tower tickets are at 4 p.m.” Type `/new` to clear the conversation, then ask “Check my notes. What time are my Eiffel Tower tickets?”

Type `/quit`, then run the [memory map](docs/map.md) and open [127.0.0.1:8770](http://127.0.0.1:8770/).

```powershell
./.venv/Scripts/python.exe memory_map.py --db trial.sqlite3
```

[Tool reference](docs/universal-memory.md) · [Tests and experiments](docs/README.md)
