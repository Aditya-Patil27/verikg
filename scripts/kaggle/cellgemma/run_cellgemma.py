#!/usr/bin/env python
"""Stage 1 of the CellGemma verifier pilot: gold-direction calibration.

Runs google/cellgemma-e4b over the 28 small molecules named in the BioRED dev
split's Chemical-Gene Positive/Negative_Correlation relations, against Tahoe
A549 control cells, and saves the raw ranked residual DEG output (+GENE/-GENE)
for each (chemical, cell) pair. Scoring happens offline in
scripts/score_cellgemma.py; this kernel only generates.

Dev split only. No BioRED text is sent to the model: the perturbation prompt
carries the drug name, its SMILES and a fixed concentration, nothing else.
That is the point of the experiment -- the verifier never reads the abstract.

Prompt field order and the turn wrapper follow the CellGemma model card
exactly; deviating from it silently degrades the model, which is not
conversational and cannot be prompted back into shape.

Kaggle kernel: GPU (T4 x2 or better), internet on. Writes to /kaggle/working.
The pure helpers below import nothing heavy at module scope, so the prompt
construction can be unit-checked off-GPU (scripts/kaggle/cellgemma/test_prompt.py).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

T_START = time.time()
BUDGET_S = 7.0 * 3600  # leave headroom under Kaggle's 9h GPU session limit

MODEL_ID = "google/cellgemma-e4b"
DATASET = "tahoe"  # small-molecule decoder; its control cells are A549
CONCENTRATION = "0.5 uM"  # model card's own example dose; held fixed
N_CELLS = 5  # control cells per chemical, cell-major so partial runs are even
TEMPERATURE = 0.7
MAX_NEW_TOKENS = 8192
TOP_K_GENES = 1000
OUT_DIR = "/kaggle/working"

PREAMBLE = (
    "Examine how the single-cell sample, captured in 'Source:', responds "
    "transcriptionally to the perturbation under the stated experimental "
    "conditions. You are given the dataset-wide average prediction in 'Mean "
    "Global prediction:' and you need to predict the residual from that mean "
    "to the true final expression."
)

# 28 chemicals, desalted to parent ion. Built offline by finalize_manifest.py
# from the dev-split gold relations; the inclusion rule is a single defined
# carbon-containing compound of MW <= 900 Da that is not a MeSH class term.
# BEGIN CHEMICALS (generated from chemicals_final.json -- do not hand-edit)
CHEMICALS = json.loads(r"""[
 {
  "chem_id": "C013934",
  "name": "Otilonium",
  "smiles": "CCCCCCCCOC1=CC=CC=C1C(=O)NC2=CC=C(C=C2)C(=O)OCC[N+](C)(CC)CC"
 },
 {
  "chem_id": "D005947",
  "name": "D-Glucose",
  "smiles": "C([C@@H]1[C@H]([C@@H]([C@H](C(O1)O)O)O)O)O"
 },
 {
  "chem_id": "C000605798",
  "name": "Gartanin",
  "smiles": "CC(=CCC1=C(C(=C2C(=C1O)C(=O)C3=C(C=CC(=C3O2)O)O)CC=C(C)C)O)C"
 },
 {
  "chem_id": "D007545",
  "name": "Isoproterenol",
  "smiles": "CC(C)NCC(C1=CC(=C(C=C1)O)O)O"
 },
 {
  "chem_id": "D013311",
  "name": "Streptozocin",
  "smiles": "CN(C(=O)N[C@@H]1[C@H]([C@@H]([C@H](O[C@@H]1O)CO)O)O)N=O"
 },
 {
  "chem_id": "D047630",
  "name": "Romidepsin",
  "smiles": "C/C=C\\1/C(=O)N[C@H](C(=O)O[C@H]\\2CC(=O)N[C@@H](C(=O)N[C@H](CSSCC/C=C2)C(=O)N1)C(C)C)C(C)C"
 },
 {
  "chem_id": "D004958",
  "name": "Estradiol",
  "smiles": "C[C@]12CC[C@H]3[C@H]([C@@H]1CC[C@@H]2O)CCC4=C3C=CC(=C4)O"
 },
 {
  "chem_id": "D005472",
  "name": "5-Fluorouracil",
  "smiles": "C1=C(C(=O)NC(=O)N1)F"
 },
 {
  "chem_id": "D014212",
  "name": "Retinoic Acid",
  "smiles": "CC1=C(C(CCC1)(C)C)/C=C/C(=C/C=C/C(=C/C(=O)O)/C)/C"
 },
 {
  "chem_id": "D013469",
  "name": "Sulpiride",
  "smiles": "CCN1CCCC1CNC(=O)C2=C(C=CC(=C2)S(=O)(=O)N)OC"
 },
 {
  "chem_id": "D015215",
  "name": "Zidovudine",
  "smiles": "CC1=CN(C(=O)NC1=O)[C@H]2C[C@@H]([C@H](O2)CO)N=[N+]=[N-]"
 },
 {
  "chem_id": "C030272",
  "name": "Maleate(2-)",
  "smiles": "C(=C\\C(=O)[O-])\\C(=O)[O-]"
 },
 {
  "chem_id": "D001622",
  "name": "Betaine",
  "smiles": "C[N+](C)(C)CC(=O)[O-]"
 },
 {
  "chem_id": "D014801",
  "name": "Retinol",
  "smiles": "CC1=C(C(CCC1)(C)C)/C=C/C(=C/C=C/C(=C/CO)/C)/C"
 },
 {
  "chem_id": "D016291",
  "name": "Dizocilpine",
  "smiles": "C[C@@]12C3=CC=CC=C3C[C@@H](N1)C4=CC=CC=C24"
 },
 {
  "chem_id": "D000077588",
  "name": "Deferasirox",
  "smiles": "C1=CC=C(C(=C1)C2=NN(C(=N2)C3=CC=CC=C3O)C4=CC=C(C=C4)C(=O)O)O"
 },
 {
  "chem_id": "D013196",
  "name": "Dihydrotestosterone",
  "smiles": "C[C@]12CCC(=O)C[C@@H]1CC[C@@H]3[C@@H]2CC[C@]4([C@H]3CC[C@@H]4O)C"
 },
 {
  "chem_id": "D000068677",
  "name": "Sildenafil",
  "smiles": "CCCC1=NN(C2=C1N=C(NC2=O)C3=C(C=CC(=C3)S(=O)(=O)N4CCN(CC4)C)OCC)C"
 },
 {
  "chem_id": "C516667",
  "name": "Pazopanib",
  "smiles": "CC1=C(C=C(C=C1)NC2=NC=CC(=N2)N(C)C3=CC4=NN(C(=C4C=C3)C)C)S(=O)(=O)N"
 },
 {
  "chem_id": "D019335",
  "name": "Nomega-nitro-L-arginine",
  "smiles": "C(C[C@@H](C(=O)O)N)CN=C(N)N[N+](=O)[O-]"
 },
 {
  "chem_id": "C080122",
  "name": "7-Nitroindazole",
  "smiles": "C1=CC2=C(C(=C1)[N+](=O)[O-])NN=C2"
 },
 {
  "chem_id": "C090663",
  "name": "N-Iminoethyl-L-lysine",
  "smiles": "CC(=NCCCC[C@@H](C(=O)O)N)N"
 },
 {
  "chem_id": "C031942",
  "name": "Argatroban",
  "smiles": "C[C@@H]1CCN([C@H](C1)C(=O)O)C(=O)[C@H](CCCN=C(N)N)NS(=O)(=O)C2=CC=CC3=C2NCC(C3)C"
 },
 {
  "chem_id": "D017257",
  "name": "Ramipril",
  "smiles": "CCOC(=O)[C@H](CCC1=CC=CC=C1)N[C@@H](C)C(=O)N2[C@H]3CCC[C@H]3C[C@H]2C(=O)O"
 },
 {
  "chem_id": "C476217",
  "name": "Cinacalcet",
  "smiles": "C[C@H](C1=CC=CC2=CC=CC=C21)NCCCC3=CC(=CC=C3)C(F)(F)F"
 },
 {
  "chem_id": "C052075",
  "name": "Thioperamide",
  "smiles": "C1CCC(CC1)NC(=S)N2CCC(CC2)C3=CN=CN3"
 },
 {
  "chem_id": "D005998",
  "name": "Glycine",
  "smiles": "C(C(=O)O)N"
 },
 {
  "chem_id": "D002216",
  "name": "Captopril",
  "smiles": "C[C@H](CS)C(=O)N1CCC[C@H]1C(=O)O"
 }
]""")
# END CHEMICALS


def log(msg: str) -> None:
    print(f"[{time.time() - T_START:7.1f}s] {msg}", flush=True)


# ------------------------------------------------------------- pure helpers
def top_genes(values, genes: list[str], k: int = TOP_K_GENES) -> str:
    """The top-k expressed genes, highest first, space separated."""
    import numpy as np

    v = np.asarray(values, dtype=np.float32)
    return " ".join([genes[i] for i in np.argsort(v)[::-1] if v[i] > 0][:k])


def cell_inputs(controls: dict, genes: list[str], mean_vec, cell_idx: int):
    """(cell_id, Source sentence, Mean Global prediction sentence).

    Source is taken verbatim from the shipped `prompt_sentence` rather than
    recomputed. Raw control counts are heavily tied -- only ~61 distinct
    values span the top 1000 genes -- so the rank-1000 cutoff falls inside a
    large tie group and no deterministic sort reproduces the shipped list
    (we checked four tie-break rules: 0/100 cells matched, Jaccard 0.94 on
    the gene set alone). The mean-shift baseline has no such problem: adding
    the continuous per-gene delta leaves 1000/1000 distinct values, so it is
    reproducible and is computed here.
    """
    import numpy as np

    cell = controls["cells"][cell_idx]
    source = cell.get("prompt_sentence")
    if not source:
        raise KeyError(f"cell {cell_idx} has no prompt_sentence to use as Source")
    ctrl = np.asarray(cell["expression"], dtype=np.float32)
    baseline = np.maximum(0.0, ctrl + mean_vec)
    return cell["cell_id"], source.strip(), top_genes(baseline, genes)


def perturbation_text(chem: dict, concentration: str = CONCENTRATION) -> str:
    return f"Drug name: {chem['name']}\nDrug SMILES: {chem['smiles']}\nConcentration: {concentration}"


def build_prompt(pert: str, source: str, mean_global: str) -> str:
    return f"{PREAMBLE}\n\n{pert}\n\nSource: {source}\n\nMean Global prediction: {mean_global}\nTarget: "


def wrap_turns(prompt: str) -> str:
    return f"<bos><|turn>user\n{prompt}<turn|>\n<|turn>model\n"


def parse_genes(text: str, gene_set: set[str]) -> tuple[list[str], list[str], int]:
    """Ranked up/down calls, keeping only genes in the dataset vocabulary.

    Rank is meaningful: CellGemma emits the residual DEGs in order, so list
    position is kept rather than collapsed into a set.
    """
    up: list[str] = []
    down: list[str] = []
    unknown = 0
    for tok in text.split():
        if tok[:1] not in ("+", "-"):
            continue
        gene = tok[1:].upper()
        if gene not in gene_set:
            unknown += 1
        elif tok[0] == "+":
            up.append(gene)
        else:
            down.append(gene)
    return up, down, unknown


# ------------------------------------------------------------------- runtime
def completed(path: str) -> set[tuple[int, str]]:
    """(cell_idx, chem_id) pairs already written to ``path``; a torn last line is dropped."""
    if not os.path.exists(path):
        return set()
    with open(path, "rb") as f:
        data = f.read()
    keep = data[: data.rfind(b"\n") + 1]
    if len(keep) != len(data):
        with open(path, "wb") as f:  # cut the torn line so appends start on a fresh line
            f.write(keep)
    rows = [json.loads(line) for line in keep.decode("utf-8").splitlines() if line.strip()]
    return {(r["cell_idx"], r["chem_id"]) for r in rows}


def pip_install() -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "-q",
            "-U",
            "transformers",
            "accelerate",
            "bitsandbytes",
            "huggingface_hub",
            "safetensors",
        ],
        check=True,
    )


def main() -> None:
    log("installing deps")
    pip_install()
    os.environ.setdefault("HF_HOME", "/kaggle/temp/hf")

    import numpy as np
    import torch
    import transformers
    from huggingface_hub import hf_hub_download, snapshot_download
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    log(f"transformers {transformers.__version__}, torch {torch.__version__}")
    gpus = [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]
    log(f"GPUs: {gpus}")

    log("downloading model (~15.5 GB, kg_sentences.json skipped)")
    local = snapshot_download(MODEL_ID, ignore_patterns=["kg_sentences.json"])

    # Ask for *native* bf16: on a T4 the plain is_bf16_supported() says yes via
    # emulation, which runs far too slowly to finish inside the session.
    try:
        native_bf16 = torch.cuda.is_bf16_supported(including_emulated=False)
    except TypeError:  # older torch has no keyword
        native_bf16 = torch.cuda.get_device_capability()[0] >= 8
    if native_bf16:
        precision = "bfloat16"
        model = AutoModelForCausalLM.from_pretrained(local, device_map="auto", dtype=torch.bfloat16)
    else:
        # Turing (T4) has no bf16, and Gemma overflows in fp16, so quantise.
        precision = "nf4-4bit/fp16-compute"
        model = AutoModelForCausalLM.from_pretrained(
            local,
            device_map="auto",
            quantization_config=BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.float16,
            ),
        )
    model.eval()
    tokenizer = AutoTokenizer.from_pretrained(local)
    eot_id = tokenizer.convert_tokens_to_ids("<turn|>")
    log(f"model loaded, precision={precision}")

    with open(hf_hub_download(MODEL_ID, "controls_sample.json"), encoding="utf-8") as f:
        controls = json.load(f)[DATASET]
    with open(hf_hub_download(MODEL_ID, f"decoders/{DATASET}/mean_delta_global.json"), encoding="utf-8") as f:
        mean_deltas = {k.upper(): float(v) for k, v in json.load(f).items()}

    genes = [g.upper() for g in controls["genes"]]
    gene_set = set(genes)
    mean_vec = np.array([mean_deltas[g] for g in genes], dtype=np.float32)
    log(
        f"cell_line={controls.get('cell_line')} ({controls.get('cell_line_id')}), "
        f"{len(genes)} genes, {len(controls['cells'])} control cells"
    )

    def generate(prompt: str, seed: int) -> tuple[str, int, int]:
        inputs = tokenizer(wrap_turns(prompt), return_tensors="pt", add_special_tokens=False)
        inputs = inputs.to(model.device)
        torch.manual_seed(seed)
        with torch.no_grad():
            out = model.generate(
                **inputs,
                max_new_tokens=MAX_NEW_TOKENS,
                do_sample=True,
                temperature=TEMPERATURE,
                pad_token_id=tokenizer.pad_token_id,
                eos_token_id=[tokenizer.eos_token_id, eot_id],
            )
        n_in = inputs["input_ids"].shape[1]
        text = tokenizer.decode(out[0, n_in:], skip_special_tokens=True).strip()
        return text, int(n_in), int(out.shape[1] - n_in)

    with open(f"{OUT_DIR}/meta.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "model_id": MODEL_ID,
                "transformers": transformers.__version__,
                "precision": precision,
                "dataset": DATASET,
                "cell_line": controls.get("cell_line"),
                "cell_line_id": controls.get("cell_line_id"),
                "concentration": CONCENTRATION,
                "temperature": TEMPERATURE,
                "max_new_tokens": MAX_NEW_TOKENS,
                "top_k_genes": TOP_K_GENES,
                "n_cells": N_CELLS,
                "n_chemicals": len(CHEMICALS),
                "n_genes": len(genes),
                "preamble": PREAMBLE,
                "gpus": gpus,
            },
            f,
            indent=1,
        )

    out_path = f"{OUT_DIR}/cellgemma_preds.jsonl"
    finished = completed(out_path)
    if finished:
        log(f"resuming: {len(finished)} generations already in {out_path}")
    done = 0  # position in the (cell, chem) order; seeds follow it, so a resumed run matches a full one
    stop = False
    with open(out_path, "a", encoding="utf-8") as sink:
        for cell_idx in range(min(N_CELLS, len(controls["cells"]))):
            if stop:
                break
            cell_id, source, mean_global = cell_inputs(controls, genes, mean_vec, cell_idx)
            log(f"=== cell {cell_idx} ({cell_id})")
            for chem in CHEMICALS:
                if (cell_idx, chem["chem_id"]) in finished:
                    done += 1
                    continue
                if time.time() - T_START > BUDGET_S:
                    log("wall-clock budget reached, stopping early")
                    stop = True
                    break
                t0 = time.time()
                text, n_in, n_new = generate(
                    build_prompt(perturbation_text(chem), source, mean_global),
                    seed=1_000_000 + done,
                )
                up, down, unknown = parse_genes(text, gene_set)
                sink.write(
                    json.dumps(
                        {
                            "chem_id": chem["chem_id"],
                            "chem_name": chem["name"],
                            "smiles": chem["smiles"],
                            "concentration": CONCENTRATION,
                            "cell_idx": cell_idx,
                            "cell_id": cell_id,
                            "seed": 1_000_000 + done,
                            "up": up,
                            "down": down,
                            "n_unknown_tokens": unknown,
                            "n_prompt_tokens": n_in,
                            "n_new_tokens": n_new,
                            "seconds": round(time.time() - t0, 2),
                            "raw": text,
                        }
                    )
                    + "\n"
                )
                sink.flush()
                done += 1
                log(
                    f"  {chem['name'][:26]:<26} up={len(up):<5} down={len(down):<5} "
                    f"unk={unknown:<4} tok={n_new:<5} {time.time() - t0:6.1f}s"
                )

    log(f"done: {done} generations -> {out_path}")


if __name__ == "__main__":
    main()
