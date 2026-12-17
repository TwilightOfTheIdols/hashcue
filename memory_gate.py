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


class LocalGate:
    """English CPU classifier. Score long messages using overlapping token windows."""

    def __init__(self, directory, threshold=None):
        import json
        import onnxruntime as ort
        from tokenizers import Tokenizer

        path = Path(directory)
        if threshold is None:
            threshold = json.loads((path/"policy.json").read_text(encoding="utf8"))["threshold"]
        if not 0 <= threshold <= 1:
            raise ValueError("Threshold must be between 0 and 1.")
        self.threshold = threshold
        self.tokenizer = Tokenizer.from_file(str(path/"tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        self.cls = self.tokenizer.token_to_id("[CLS]")
        self.sep = self.tokenizer.token_to_id("[SEP]")
        if self.cls is None or self.sep is None:
            raise ValueError("Expected MiniLM special tokens.")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(str(path/"gate.onnx"), sess_options=options,
                                            providers=["CPUExecutionProvider"])

    def probability(self, text):
        import math
        import numpy as np
        # Explicit windows keep the tail even when a tokenizer limits overflow output.
        tokens = self.tokenizer.encode(text, add_special_tokens=False).ids
        width, overlap = 254, 32
        best = float("-inf")
        for start in range(0, max(1, len(tokens)), width - overlap):
            part = tokens[start:start+width]
            ids = np.asarray([[self.cls, *part, self.sep]], dtype=np.int64)
            outputs = self.session.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids)})
            logit = float(outputs[0][0])
            if not math.isfinite(logit):
                raise ValueError("Invalid memory gate score")
            best = max(best, logit)
            if start + width >= len(tokens):
                break
        return float(np.exp(-np.logaddexp(0, -best)))

    def __call__(self, text, previous=""):
        return self.probability(text) >= self.threshold
