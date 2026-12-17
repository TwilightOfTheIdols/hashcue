"""Native system-message and tool-call check with the configured local chat model."""
import asyncio
import logging
import shutil
from time import perf_counter

from instruction_trial import BASE, GUIDES, ROOT, SESSIONS, encode, events, mcp
from ollama_local import CHAT_MODEL, post_ollama


async def local(arm, name):
    folder = ROOT / ("local-"+arm) / name
    folder.mkdir(parents=True, exist_ok=True)
    if (folder/"complete.sqlite3").exists():
        return
    if name in ("errand", "mix", "release", "blank") and not (folder/"db.sqlite3").exists():
        shutil.copyfile(ROOT/"reference.sqlite3", folder/"db.sqlite3")
    if name == "handover" and not (folder/"db.sqlite3").exists():
        shutil.copyfile(folder.parent/"desk"/"complete.sqlite3", folder/"db.sqlite3")
    config = await mcp(folder, arm, None)
    (folder/"config.json").write_text(encode(config), encoding="utf8")
    tools = [dict(type="function", function=t) for t in config["tools"]]
    history = [dict(role="system", content=BASE+"\n"+config["server_instructions"])]
    previous = events(folder)
    for i, user in enumerate(SESSIONS[name]):
        history.append(dict(role="user", content=user))
        old = [e for e in previous if e["turn"] == i]
        for e in old:
            history.extend(e["messages"])
        if old and "answer" in old[-1]:
            continue
        for n in range(len(old), 6):
            start = perf_counter()
            result = post_ollama("/api/chat", dict(
                model=CHAT_MODEL, messages=history, stream=False, think=False,
                tools=tools if n < 5 else [],
                options=dict(temperature=0, num_ctx=8192, num_predict=300)), timeout=180)
            message = result["message"]
            sent = [message]
            event = dict(turn=i, prompt=result.get("prompt_eval_count"), generated=result.get("eval_count"),
                         model=CHAT_MODEL, seconds=perf_counter()-start, messages=sent)
            calls = [[c["function"]["name"], c["function"]["arguments"]] for c in message.get("tool_calls", [])]
            if calls:
                results = await mcp(folder, arm, calls)
                event.update(calls=calls, results=results)
                sent.extend(dict(role="tool", tool_name=k, content=encode(r))
                            for (k, _), r in zip(calls, results, strict=True))
            else:
                event["answer"] = message["content"]
            history.extend(sent)
            with (folder/"turns.jsonl").open("a", encoding="utf8") as f:
                print(encode(event), file=f)
            print(arm, name, i, [k for k, _ in calls], round(event["seconds"], 2), flush=True)
            if not calls:
                break
        else:
            raise ValueError("Tool loop exceeded")
    shutil.copyfile(folder/"db.sqlite3", folder/"complete.sqlite3")


if __name__ == "__main__":
    logging.disable(logging.INFO)
    for session in ("home", "mail", "errand", "mix", "release", "blank", "desk", "handover"):
        for key in GUIDES:
            asyncio.run(local(key, session))
