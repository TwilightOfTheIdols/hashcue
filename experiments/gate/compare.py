"""Reproduce CPU comparisons. Prior trial turns calibrate thresholds, paired cases test them."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

PROBE = ("The user reveals something about themselves in this message that would "
         "still be useful to know in a different conversation next month.")
HERE = Path(__file__).resolve().parent


def challenge(name="challenge"):
    for i, line in enumerate((HERE / f"{name}.txt").read_text(encoding="utf8").splitlines()):
        yes, no = line.split("|")
        yield str(i), yes, 1
        yield str(i), no, 0


def calibration():
    # The prior study's 98 eligible turns, excluding its two private inputs.
    sys.path.insert(0, str(HERE.parents[1]))
    from gate_cases import HOLDOUT
    from instruction_trial import SESSIONS, TARGETS
    for name, turns in SESSIONS.items():
        for i, text in enumerate(turns):
            if (name, i) != ("desk", 5):
                yield name, text, int(i in TARGETS.get(name, {}))
    for name, turns in HOLDOUT.items():
        for i, (label, text) in enumerate(turns):
            if (name, i) != ("travel", 2):
                yield name, text, label


def stats(y, s, t):
    y, s = np.asarray(y), np.asarray(s)
    pos, neg = s[y == 1], s[y == 0]
    diff = pos[:, None] - neg
    fp, fn = int((neg >= t).sum()), int((pos < t).sum())
    return dict(threshold=float(t), fp=fp, fn=fn, cost=fp+3*fn,
                positives=len(pos), negatives=len(neg),
                auc=round(float(((diff > 0)+.5*(diff == 0)).mean()), 4))


def select(y, scores):
    grid = [.05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95]
    return min((stats(y, scores, t) for t in grid),
               key=lambda m: (m["cost"], m["fn"], abs(m["threshold"]-.5)))


def measure(name, infer, folder):
    output = {}
    for split, data in [("calibration", calibration()),
                        ("challenge", challenge())]:
        records = []
        for group, text, y in data:
            start = perf_counter()
            p = float(infer(text))
            records.append((group, y, p, round(1000*(perf_counter()-start), 3)))
        _, labels, scores, latency = zip(*records)
        if split == "calibration":
            result = select(labels, scores)
            threshold = result["threshold"]
        else:
            result = stats(labels, scores, threshold)
            result["correctly_ranked_pairs"] = sum(a > b for a, b in zip(scores[::2], scores[1::2]))
        result.update(median_ms=round(float(np.median(latency)), 2),
                      p95_ms=round(float(np.percentile(latency, 95)), 2))
        print(name, split, result, flush=True)
        output[split] = dict(summary=result, records=records)
    (folder / (name+".json")).write_text(json.dumps(output, indent=2), encoding="utf8")


def laya(path):
    import onnxruntime as ort
    from tokenizers import Tokenizer
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 4
    session = ort.InferenceSession(str(path / "model_int8.onnx"), opt, providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(str(path / "tokenizer.json"))
    tok.no_padding()
    tok.no_truncation()
    def enc(s):
        return tok.encode(s, add_special_tokens=False).ids
    cls, sep, mask = map(tok.token_to_id, ("[CLS]", "[SEP]", "[MASK]"))
    ids = [cls, *enc("noul question: " + PROBE), sep]
    positions = []
    for option in (" false: no, the statement does not hold", " true: yes, the statement holds"):
        positions.append(len(ids))
        ids.extend([mask, *enc(option)])
    ids.append(sep)
    def infer(text):
        state = enc(text)
        budget = 512 - len(ids) - 1
        values = []
        for i in range(0, len(state), budget):
            x = np.array([ids + state[i:i+budget] + [sep]], dtype=np.int64)
            z = session.run(["logits"], dict(input_ids=x, attention_mask=np.ones_like(x),
                marker_pos=np.array([positions], np.int64), marker_mask=np.ones((1, 2), bool),
                qtype=np.array([2], np.int64)))[0][0]
            values.append(1/(1+np.exp(float(z[0]-z[1]))))
        return max(values)
    return infer


def crivo(path):
    # Verified upstream inference helpers, kept outside the project.
    for f, digest in (("model.py", "1cc321658747e71d7bb05ee2a5b12dbba2fa7957894c921371551615d3a008cc"),
                      ("crivo.py", "79b23b01138f0dd00f43eb809b73a5405f00d189570db38fef6cb19c51b81321")):
        if hashlib.sha256((path / f).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected Crivo source {f}")
    sys.path.insert(0, str(path.resolve()))
    from crivo import Crivo
    # This release stores Transformers 5 tokenizer and rotary settings.
    from transformers import PreTrainedTokenizerFast, ModernBertConfig, AutoTokenizer
    from unittest.mock import patch
    config = json.loads((path / "config.json").read_text())
    tok = PreTrainedTokenizerFast(tokenizer_file=str(path / "tokenizer.json"),
            cls_token="[CLS]", sep_token="[SEP]", pad_token="[PAD]", mask_token="[MASK]")
    assert tok.convert_tokens_to_ids("[OPT]") == config["decision"]["opt_token_id"]
    with patch.object(AutoTokenizer, "from_pretrained", return_value=tok), patch(
            "transformers.ModernBertConfig", side_effect=lambda **kw: ModernBertConfig(
                local_rope_theta=kw["rope_parameters"]["sliding_attention"]["rope_theta"],
                reference_compile=False, **kw)):
        model = Crivo(path, device="cpu")
    return lambda text: model.answer(text, {"x": dict(type="noul", instructions=PROBE)})["x"]["noul"]


def deberta(path):
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(path, local_files_only=True).eval()
    def infer(text):
        batch = tok(text, PROBE, max_length=512, truncation="only_first", padding=True,
                    return_overflowing_tokens=True, return_tensors="pt")
        batch.pop("overflow_to_sample_mapping")
        z = model(**batch).logits[:, [0, 1]]
        return z.softmax(-1)[:, 1].max().item()
    return infer


if __name__ == "__main__":
    import torch
    torch.set_num_threads(4)
    engines = {"crivo": crivo, "laya": laya, "deberta": deberta}
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("models", nargs="+", choices=engines)
    args = parser.parse_args()
    with torch.inference_mode():
        for name in args.models:
            measure(name, engines[name](args.folder / name), args.folder)
