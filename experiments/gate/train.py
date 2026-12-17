"""Train the optional English memory flag with a frozen split and weighted loss."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
from time import perf_counter

import numpy as np
import torch
from torch import nn
from transformers import AutoModel, AutoTokenizer

from compare import select

SHA = "a5e583d8aaa2a0eef049424baf70faf00a4a427bf45052dfe5a214c52c5b29a8"


def dataset(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Wrong data revision")
    splits = {"train": [], "validation": [], "test": []}
    groups = {}
    seen = set()
    for line in raw.decode("utf-8").splitlines():
        r = json.loads(line)
        if r["language"] != "en":
            continue
        g, s, t = r["seed_id"], r["split"], r["text"]
        if groups.setdefault(g, s) != s or t in seen:
            raise ValueError("Scenario leakage or duplicate")
        seen.add(t)
        splits[s].append((g, t, r["label_id"]))
    return splits


def balance(rows):
    # Equal total positive and negative weight within each length band.
    bins = np.digitize([len(t.split()) for _, t, _ in rows], [6, 11, 16, 26, 36])
    y = np.array([label for _, _, label in rows])
    w = np.ones(len(y), dtype=np.float32)
    for b in set(bins):
        for k in (0, 1):
            mask = (bins == b) & (y == k)
            if mask.any():
                w[mask] = (bins == b).sum() / (2 * mask.sum())
    return w


class Gate(nn.Module):
    def __init__(self, path):
        super().__init__()
        self.encoder = AutoModel.from_pretrained(path, local_files_only=True, attn_implementation="eager",
                                                 add_pooling_layer=False)
        self.head = nn.Sequential(nn.Dropout(.1), nn.Linear(self.encoder.config.hidden_size, 1))

    def forward(self, input_ids, attention_mask):
        h = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        m = attention_mask.unsqueeze(-1).float()
        return self.head((h*m).sum(1)/m.sum(1)).squeeze(-1)


def train(root, mixed=False):
    torch.manual_seed(72)
    random.seed(72)
    torch.set_num_threads(4)
    start = perf_counter()
    data = dataset(root/"public.jsonl")
    rows, val = data["train"], data["validation"]
    if mixed:
        from augment import augment
        rows = augment(rows)
        print("Mixed training rows", len(rows))
    model = Gate(root/"mini").to("cuda")
    tok = AutoTokenizer.from_pretrained(root/"mini", local_files_only=True)
    print(torch.cuda.get_device_name(), {k: len(v) for k, v in data.items()})
    def encode(items):
        return tok([t for _, t, _ in items], return_tensors="pt", padding=True,
                   return_token_type_ids=False, truncation=False).to("cuda")
    train_x, val_x = encode(rows), encode(val)
    print(train_x.input_ids.shape, val_x.input_ids.shape)
    y = torch.tensor([l for _, _, l in rows], device="cuda", dtype=torch.float)
    w = torch.tensor(balance(rows), device="cuda")
    opt = torch.optim.AdamW([{"params": model.encoder.parameters(), "lr": 2e-5},
                             {"params": model.head.parameters(), "lr": 5e-4}])
    history = []
    best = float("inf")
    for epoch in range(3):
        model.train()
        for ids in torch.randperm(len(rows), device="cuda").split(32):
            batch = {k: v[ids] for k, v in train_x.items()}
            opt.zero_grad(set_to_none=True)
            loss = nn.functional.binary_cross_entropy_with_logits(model(**batch), y[ids], weight=w[ids])
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.)
            opt.step()
        model.eval()
        with torch.no_grad():
            predictions = torch.cat([model(**{k:v[i:i+64] for k,v in val_x.items()}).sigmoid()
                                     for i in range(0, len(val), 64)]).cpu().numpy()
        res = select([l for _, _, l in val], predictions)
        print(epoch+1, res, round(perf_counter()-start,1))
        history.append(res)
        if res["cost"] < best:
            best = res["cost"]
            torch.save(model.state_dict(), root/"trained.pt")
    meta = dict(epochs=history, peak_gpu_mib=round(torch.cuda.max_memory_allocated()/2**20),
                train_seconds=round(perf_counter()-start, 2), seed=72)
    (root/"training.json").write_text(json.dumps(meta, indent=2))
    print(meta)


def export(root):
    from onnxruntime.quantization import QuantType, quantize_dynamic
    torch.set_num_threads(4)
    net = Gate(root/"mini")
    net.load_state_dict(torch.load(root/"trained.pt", map_location="cpu", weights_only=True))
    net.eval()
    folder = root/"gate"
    folder.mkdir(exist_ok=True)
    x = torch.ones((1, 8), dtype=torch.long)
    torch.onnx.export(net, (x, x), str(root/"gate-fp32.onnx"), input_names=["input_ids", "attention_mask"],
                      output_names=["logits"], opset_version=17, dynamo=False,
                      dynamic_axes={"input_ids":{0:"batch",1:"length"},
                                    "attention_mask":{0:"batch",1:"length"}, "logits":{0:"batch"}})
    quantize_dynamic(root/"gate-fp32.onnx", folder/"gate.onnx", weight_type=QuantType.QUInt8)
    shutil.copyfile(root/"mini"/"tokenizer.json", folder/"tokenizer.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--mixed", action="store_true")
    parser.add_argument("--export-only", action="store_true")
    args = parser.parse_args()
    if not args.export_only:
        train(args.root, args.mixed)
    export(args.root)
