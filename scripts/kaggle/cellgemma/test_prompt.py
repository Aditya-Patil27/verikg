#!/usr/bin/env python
"""Off-GPU check of the CellGemma kernel's prompt construction and parsing.

Exercises the kernel's own helpers (no copies) against the real
controls_sample.json and decoders/tahoe/mean_delta_global.json, so a template
or escaping bug surfaces before the kernel downloads 15.5 GB and spends GPU
hours. Does not import torch or transformers.

usage:
  uv run python scripts/kaggle/cellgemma/test_prompt.py \
      <controls_sample.json> <mean_delta_global.json>
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import json

import run_cellgemma as kernel

controls_path, mean_path = sys.argv[1], sys.argv[2]
controls = json.loads(Path(controls_path).read_text(encoding="utf-8"))[kernel.DATASET]
mean_deltas = {
    k.upper(): float(v) for k, v in json.loads(Path(mean_path).read_text(encoding="utf-8")).items()
}

genes = [g.upper() for g in controls["genes"]]
gene_set = set(genes)
missing = [g for g in genes if g not in mean_deltas]
assert not missing, f"{len(missing)} genes lack a mean delta, e.g. {missing[:5]}"
mean_vec = np.array([mean_deltas[g] for g in genes], dtype=np.float32)

print(
    f"dataset={kernel.DATASET} cell_line={controls.get('cell_line')} "
    f"genes={len(genes)} cells={len(controls['cells'])} chemicals={len(kernel.CHEMICALS)}"
)
assert len(kernel.CHEMICALS) == 28, len(kernel.CHEMICALS)

# ---- 1. Source comes from the shipped sentence; the baseline is computed.
cell_id, source, mean_global = kernel.cell_inputs(controls, genes, mean_vec, 0)
assert source == controls["cells"][0]["prompt_sentence"].strip()
assert len(source.split()) == kernel.TOP_K_GENES, len(source.split())
assert len(mean_global.split()) == kernel.TOP_K_GENES, len(mean_global.split())
assert source != mean_global, "mean-shift baseline is identical to the control"
assert not set(source.split()) - gene_set, "Source holds genes outside the vocabulary"
assert not set(mean_global.split()) - gene_set, "baseline holds genes outside the vocabulary"

# The baseline must be tie-free, or its order would not be reproducible --
# this is why Source is taken verbatim instead of recomputed.
base = np.maximum(0.0, np.asarray(controls["cells"][0]["expression"], dtype=np.float32) + mean_vec)
top = np.sort(base[base > 0])[::-1][: kernel.TOP_K_GENES]
assert len(np.unique(top)) == kernel.TOP_K_GENES, f"baseline has ties: {len(np.unique(top))}/1000"
assert kernel.cell_inputs(controls, genes, mean_vec, 0)[2] == mean_global, "baseline not deterministic"
print("Source taken verbatim from prompt_sentence; baseline tie-free and deterministic")

# Every cell we will actually use must carry a Source sentence.
for i in range(min(kernel.N_CELLS, len(controls["cells"]))):
    cid, src, mg = kernel.cell_inputs(controls, genes, mean_vec, i)
    assert len(src.split()) == len(mg.split()) == kernel.TOP_K_GENES, i
print(f"all {min(kernel.N_CELLS, len(controls['cells']))} cells to be run have usable inputs")

# ---- 2. Prompt field order and the turn wrapper.
prompt = kernel.build_prompt(kernel.perturbation_text(kernel.CHEMICALS[0]), source, mean_global)
# Match the field labels at line starts: the preamble itself quotes
# 'Source:' and 'Mean Global prediction:', so a bare substring search
# finds those mentions instead of the real fields.
LABELS = (
    "\nDrug name: ",
    "\nDrug SMILES: ",
    "\nConcentration: 0.5 uM",
    "\nSource: ",
    "\nMean Global prediction: ",
    "\nTarget: ",
)
for field in LABELS:
    assert prompt.count(field) == 1, f"{field!r} appears {prompt.count(field)}x"
order = [prompt.index(f) for f in LABELS]
assert order == sorted(order), f"prompt fields out of order: {order}"
assert prompt.startswith(kernel.PREAMBLE), "preamble must come first"
assert prompt.endswith("Target: "), repr(prompt[-20:])

wrapped = kernel.wrap_turns(prompt)
assert wrapped.startswith("<bos><|turn>user\n")
assert wrapped.endswith("<turn|>\n<|turn>model\n")
print("prompt fields, order and turn wrapper OK")

# ---- 3. SMILES survived embedding (backslashes are the fragile part).
smiles = {c["name"]: c["smiles"] for c in kernel.CHEMICALS}
assert smiles["Romidepsin"].count("\\") == 2, smiles["Romidepsin"]
assert "\\" in smiles["Maleate(2-)"], smiles["Maleate(2-)"]
assert not any("." in s for s in smiles.values()), "a salt fragment survived desalting"
for name, s in smiles.items():
    assert s == s.strip() and " " not in s, (name, s)
    assert f"Drug SMILES: {s}\n" in kernel.perturbation_text({"name": name, "smiles": s}) + "\n"
print(f"all {len(smiles)} SMILES embedded intact")

# ---- 4. Parsing: ranks kept, unknown genes counted, bare tokens ignored.
up, down, unknown = kernel.parse_genes(
    f"+{genes[5]} -{genes[9]} +{genes[1]} -NOTAGENE +ALSONOT {genes[2]}", gene_set
)
assert up == [genes[5], genes[1]], up
assert down == [genes[9]], down
assert unknown == 2, unknown
assert kernel.parse_genes("", gene_set) == ([], [], 0)
assert kernel.parse_genes("+abc1", {"ABC1"}) == (["ABC1"], [], 0), "case folding"
print("parse_genes OK (rank order, unknown count, case folding)")

# ---- 5. Every claim's target gene is reachable in this vocabulary.
claims_path = Path(__file__).resolve().parent / "claims_final.json"
if claims_path.exists():
    claims = json.loads(claims_path.read_text(encoding="utf-8"))
    absent = sorted({c["gene_symbol"] for c in claims if c["gene_symbol"] not in gene_set})
    assert not absent, f"claim genes absent from the vocabulary: {absent}"
    chem_ids = {c["chem_id"] for c in kernel.CHEMICALS}
    orphan = sorted({c["chem_id"] for c in claims} - chem_ids)
    assert not orphan, f"claims reference chemicals the kernel will not run: {orphan}"
    print(f"{len(claims)} claims: all target genes in vocabulary, all chemicals covered")

print("\nALL CHECKS PASSED")
print(f"prompt chars={len(prompt)} (~{len(prompt) // 4} tokens est.)")
