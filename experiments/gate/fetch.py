"""Download pinned public artifacts for the optional training and comparison runs."""
import argparse
from pathlib import Path

from huggingface_hub import hf_hub_download, snapshot_download
import shutil

parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path)
parser.add_argument("--comparisons", action="store_true")
args = parser.parse_args()
folder = args.folder
folder.mkdir(parents=True, exist_ok=True)
source = hf_hub_download("chris0809/memory-write-gate-20k", repo_type="dataset",
                         revision="004add9de074a96e1d2eeddf8c3f695f9e121b2a",
                         filename="data/memory_write_gate_20000.jsonl")
shutil.copyfile(source, folder/"public.jsonl")
files = ["model.safetensors", "config.json", "tokenizer.json", "tokenizer_config.json"]
snapshot_download("sentence-transformers/all-MiniLM-L6-v2", local_dir=folder/"mini",
                  revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41", allow_patterns=files+["vocab.txt"])
if args.comparisons:
    snapshot_download("cross-encoder/nli-deberta-v3-xsmall", local_dir=folder/"deberta",
                      revision="a150876415327c80daeff35ca6f68f5ed8cf5c24", allow_patterns=files+["spm.model"])
    snapshot_download("tardellirs/crivo-32m", local_dir=folder/"crivo",
                      revision="141bf5c0077f266936be785452f2140c80f59c5a",
                      allow_patterns=files+["model.py", "crivo.py", "README.md"])
    snapshot_download("yehor-oleksiuk/laya-typed-decisions-onnx", local_dir=folder/"laya",
                      revision="d46a1217068e09c211ec3f098fb2932f750d903e",
                      allow_patterns=["tokenizer.json", "tokenizer_config.json", "model_int8.onnx"])
