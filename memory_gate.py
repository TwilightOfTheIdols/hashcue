"""Optional local decision model. No database access or authority to write."""
import hashlib
import importlib.util
import os
from pathlib import Path

FACT = ("In the latest message, does the user tell us a concrete fact about their own life, "
        "work, preferences, plans or belongings that could be useful in future conversations, "
        "even if they also ask for help?")
FILTER = FACT + " Exclude temporary details, hypothetical situations, examples and quoted text."
PROMPTS = {
    "broad": "Does the latest user message contain information significant enough to save to memory?",
    "fact": FACT,
    "filter": FILTER,
    "context": FILTER,
    "statement": ("The user reveals something about themselves in this message that would "
                  "still be useful to know in a different conversation next month."),
}
DEFAULT_PROMPT = "filter"
DEFAULT_THRESHOLD = .05
HINT = ("There may be lasting information in the latest user message. Decide for yourself. "
        "If so, call remember separately for each new lasting fact or change before answering "
        "the request. Skip temporary, speculative, quoted, fictional or sensitive material.")


def state_for(text, previous, prompt):
    context = ""
    if prompt == "context" and previous:
        context = "Earlier user message (context only):\n" + previous[-600:] + "\n\n"
    return context + "Latest user message:\n" + text


def open_engine(directory):
    """Load the pinned optional runtime from a trusted local build."""
    root = Path(directory).resolve()
    for name, digest in (
        ("jev_style_decision_gguf.py", "e6b028f043d943b5e33d63368070405c5f038b6ee6f71a11b44e93caa562f5ed"),
        ("manifest.json", "9d541bbf651e60dfbed11bc7e1c8b223737237b650a4b64272561b367c763411"),
    ):
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Unexpected Jev-Style release file: {name}")
    spec = importlib.util.spec_from_file_location("jev_style_decision_gguf", root / "jev_style_decision_gguf.py")
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    binary = root / "build" / ("jev-score.exe" if os.name == "nt" else "jev-score")
    if not binary.is_file():
        raise FileNotFoundError(binary)
    return runtime.JevStyleDecisionGGUF(model_dir=root, binary=binary, threads=6,
                                        n_gpu_layers=0, quant="Q4_K_M", verify=True)


def score(engine, text, previous, prompt):
    result = engine.decide(state_for(text, previous, prompt), PROMPTS[prompt])
    return result["probabilities"]["true"], result["input_tokens"]
