"""train_detector.py — fine-tune the ADR-004 groundedness detector on a Kaggle GPU.

Runs as a Kaggle script kernel (``kernel-metadata.json`` next to this file).
It is standalone on purpose: Kaggle has no verikg install, and the training
side must not be able to reach gold beyond what ``build_detector_data.py``
already put in the dataset (train-split pairs, smoke val labels, unlabelled
dev pairs).

For each model family and seed it fine-tunes a 3-way NLI head
(entailment / neutral / contradiction), keeps the epoch with the best AUROC on
``val_llm`` (real extractor candidates on the held-out smoke passages), and
scores every dev pair with ``P(entailment)``, the score ``verikg.detect.nli``
uses. Dev labels are not here; ``scripts/eval_detector.py`` joins them locally.

Families:

* ``deberta_nli`` — warm start from the zero-shot fallback model itself, so the
  comparison isolates what fine-tuning adds. Its untrained scores are written
  too (``zeroshot``) as a cross-check against the pipeline's own verdicts.
* ``pubmedbert`` — a biomedical encoder with a fresh 3-way head.

Outputs in /kaggle/working: ``dev_pairs_scores.jsonl``, ``val_llm_scores.jsonl``,
``report.json`` and the best checkpoint per family under ``models/<family>/`` (loadable by
``verikg.detect.nli.NLIDetector`` through its ``model_id``).
"""

from __future__ import annotations

import json
import math
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

import torch
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    get_linear_schedule_with_warmup,
)
from transformers import __version__ as transformers_version

LABELS = ("entailment", "neutral", "contradiction")
FAMILIES: dict[str, dict[str, Any]] = {
    "deberta_nli": {"model_id": "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli", "lr": 2e-5},
    "pubmedbert": {"model_id": "microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext", "lr": 3e-5},
}
FAMILY_NAMES = os.environ.get("VERIKG_FAMILIES", ",".join(FAMILIES)).split(",")
SEEDS = [int(s) for s in os.environ.get("VERIKG_SEEDS", "13,42,7").split(",")]
EPOCHS = int(os.environ.get("VERIKG_EPOCHS", "3"))
#: VERIKG_DRY_RUN=1 runs on CPU over ~48 rows per file, to catch bugs before spending GPU time.
DRY_RUN = os.environ.get("VERIKG_DRY_RUN") == "1"
BATCH = 32
EVAL_BATCH = 128
TRAIN_MAX_TOKENS = 320
SCORE_MAX_TOKENS = 512  # verikg.detect.nli._MAX_TOKENS
WARMUP = 0.06
WEIGHT_DECAY = 0.01

OUT = Path(os.environ.get("VERIKG_OUT", "/kaggle/working"))


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def find_data() -> Path:
    """The dataset folder: the one under /kaggle/input that holds manifest.json and train.jsonl."""
    if os.environ.get("VERIKG_DATA"):
        return Path(os.environ["VERIKG_DATA"])
    for manifest in sorted(Path("/kaggle/input").rglob("manifest.json")):
        if (manifest.parent / "train.jsonl").is_file():
            return manifest.parent
    sys.exit("no dataset with manifest.json + train.jsonl under /kaggle/input")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def auroc(scores: list[float], labels: list[bool]) -> float | None:
    """Mann-Whitney AUROC with ties counted half. None when one class is empty.

    Plain Python, not numpy: mypy cannot parse numpy's stubs at python 3.11.
    """
    ranked = sorted(zip(scores, labels, strict=True), key=lambda pair: pair[0])
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None
    rank_sum, i = 0.0, 0
    while i < len(ranked):
        j = i
        while j + 1 < len(ranked) and ranked[j + 1][0] == ranked[i][0]:
            j += 1
        tied_pos = sum(1 for k in range(i, j + 1) if ranked[k][1])
        rank_sum += tied_pos * ((i + j) / 2.0 + 1.0)
        i = j + 1
    return (rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def seed_all(seed: int) -> None:
    random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def label_ids(model: Any) -> dict[str, int]:
    """Our label names -> this model's class indices, read from its config, never assumed."""
    by_name = {str(name).lower(): int(idx) for idx, name in model.config.id2label.items()}
    missing = [name for name in LABELS if name not in by_name]
    if missing:
        sys.exit(f"{model.config.name_or_path}: id2label {model.config.id2label} lacks {missing}")
    return {name: by_name[name] for name in LABELS}


def load(family: str) -> tuple[Any, Any]:
    model_id = FAMILIES[family]["model_id"]
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    if family == "deberta_nli":
        model = AutoModelForSequenceClassification.from_pretrained(model_id)
    else:
        model = AutoModelForSequenceClassification.from_pretrained(
            model_id,
            num_labels=len(LABELS),
            id2label=dict(enumerate(LABELS)),
            label2id={name: i for i, name in enumerate(LABELS)},
        )
    return tokenizer, model


def score(model: Any, tokenizer: Any, rows: list[dict[str, Any]], device: str) -> list[float]:
    """P(entailment) for each row, with softmax over all classes as the pipeline computes it."""
    model.eval()
    entail = label_ids(model)["entailment"]
    out: list[float] = []
    for i in range(0, len(rows), EVAL_BATCH):
        batch = rows[i : i + EVAL_BATCH]
        enc = tokenizer(
            [r["premise"] for r in batch],
            [r["hypothesis"] for r in batch],
            truncation=True,
            max_length=SCORE_MAX_TOKENS,
            padding=True,
            return_tensors="pt",
        ).to(device)
        with torch.no_grad():
            logits = model(**enc).logits.float()
        out.extend(torch.softmax(logits, dim=-1)[:, entail].cpu().tolist())
    bad = sum(1 for s in out if not math.isfinite(s))
    if bad:
        raise FloatingPointError(f"{bad} of {len(out)} scores are not finite")
    return out


def evaluate(
    model: Any, tokenizer: Any, val: list[dict[str, Any]], val_llm: list[dict[str, Any]], device: str
) -> dict[str, Any]:
    val_scores = score(model, tokenizer, val, device)
    llm_scores = score(model, tokenizer, val_llm, device)
    return {
        "val_auroc": auroc(val_scores, [r["label"] == "entailment" for r in val]),
        "val_acc_at_0.5": sum(
            (s >= 0.5) == (r["label"] == "entailment") for s, r in zip(val_scores, val, strict=True)
        )
        / len(val),
        "val_llm_auroc": auroc(llm_scores, [bool(r["gold"]) for r in val_llm]),
    }


def train_one(
    family: str,
    seed: int,
    data: dict[str, list[dict[str, Any]]],
    device: str,
    use_fp16: bool,
) -> tuple[dict[str, Any], Any, Any]:
    """Fine-tune one (family, seed). Returns (record, tokenizer, best model)."""
    seed_all(seed)
    tokenizer, model = load(family)
    # transformers 5 loads a checkpoint in its stored dtype, fp16 for the DeBERTa
    # NLI one. AdamW on fp16 weights turns them to NaN in one step (eps 1e-8
    # rounds to 0), so the trained weights are fp32; autocast does the fp16 part.
    model.float()
    model.to(device)
    ids = label_ids(model)
    train = data["train"]

    steps_per_epoch = math.ceil(len(train) / BATCH)
    total = steps_per_epoch * EPOCHS
    no_decay = ("bias", "LayerNorm.weight", "layernorm", "layer_norm")
    groups = [
        {
            "params": [p for n, p in model.named_parameters() if not any(k in n for k in no_decay)],
            "weight_decay": WEIGHT_DECAY,
        },
        {
            "params": [p for n, p in model.named_parameters() if any(k in n for k in no_decay)],
            "weight_decay": 0.0,
        },
    ]
    optim = torch.optim.AdamW(groups, lr=FAMILIES[family]["lr"])
    sched = get_linear_schedule_with_warmup(optim, int(WARMUP * total), total)
    scaler = torch.amp.GradScaler("cuda", enabled=use_fp16)

    record: dict[str, Any] = {"family": family, "seed": seed, "fp16": use_fp16, "epochs": []}
    best_key: tuple[float, float] = (-1.0, -1.0)
    best_state: dict[str, torch.Tensor] | None = None
    rng = random.Random(seed)
    started = time.time()
    for epoch in range(1, EPOCHS + 1):
        model.train()
        order = list(range(len(train)))
        rng.shuffle(order)
        running, n_bad = 0.0, 0
        for step in range(steps_per_epoch):
            batch = [train[i] for i in order[step * BATCH : (step + 1) * BATCH]]
            enc = tokenizer(
                [r["premise"] for r in batch],
                [r["hypothesis"] for r in batch],
                truncation=True,
                max_length=TRAIN_MAX_TOKENS,
                padding=True,
                return_tensors="pt",
            ).to(device)
            target = torch.tensor([ids[r["label"]] for r in batch], device=device)
            with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=use_fp16):
                logits = model(**enc).logits
            loss = torch.nn.functional.cross_entropy(logits.float(), target)
            if not torch.isfinite(loss):
                n_bad += 1
                if n_bad > 20:
                    raise FloatingPointError(f"{family} seed {seed}: loss not finite {n_bad} times")
                optim.zero_grad(set_to_none=True)
                continue
            scaler.scale(loss).backward()
            scaler.unscale_(optim)
            norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            if not torch.isfinite(norm) and not scaler.is_enabled():
                # The fp16 scaler skips such a step itself; in fp32 nothing would.
                n_bad += 1
                if n_bad > 20:
                    raise FloatingPointError(f"{family} seed {seed}: gradient not finite {n_bad} times")
                optim.zero_grad(set_to_none=True)
                continue
            scaler.step(optim)
            scaler.update()
            sched.step()
            optim.zero_grad(set_to_none=True)
            running += loss.item()
            if (step + 1) % 100 == 0:
                log(f"{family} s{seed} e{epoch} step {step + 1}/{steps_per_epoch} loss {running / 100:.4f}")
                running = 0.0
        metrics = evaluate(model, tokenizer, data["val"], data["val_llm"], device)
        metrics |= {
            "epoch": epoch,
            "skipped_nonfinite_steps": n_bad,
            "elapsed_s": round(time.time() - started, 1),
        }
        record["epochs"].append(metrics)
        log(f"{family} s{seed} e{epoch}: {metrics}")
        key = (metrics["val_llm_auroc"] or 0.0, metrics["val_auroc"] or 0.0)
        if key > best_key:
            best_key = key
            best_state = {k: v.detach().to("cpu", copy=True) for k, v in model.state_dict().items()}
            record["best_epoch"] = epoch
    assert best_state is not None
    model.load_state_dict(best_state)
    record["best"] = {"val_llm_auroc": best_key[0], "val_auroc": best_key[1]}
    return record, tokenizer, model


def main() -> None:
    data_dir = find_data()
    log(f"data: {data_dir}")
    data = {name: read_jsonl(data_dir / f"{name}.jsonl") for name in ("train", "val", "val_llm", "dev_pairs")}
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    if DRY_RUN:
        n = int(os.environ.get("VERIKG_DRY_ROWS", "48"))
        data = {k: v[:: max(1, len(v) // n)][:n] for k, v in data.items()}
    log(str({k: len(v) for k, v in data.items()}))

    if not torch.cuda.is_available() and not DRY_RUN:
        sys.exit("no CUDA device: enable the GPU accelerator for this kernel")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    gpu = torch.cuda.get_device_name(0) if device == "cuda" else "cpu (dry run)"
    log(f"torch {torch.__version__}, transformers {transformers_version}, {gpu}")

    report: dict[str, Any] = {
        "metric": "detector_train.v1",
        "data_manifest": manifest,
        "env": {"torch": torch.__version__, "transformers": transformers_version, "gpu": gpu},
        "config": {
            "families": FAMILIES,
            "seeds": SEEDS,
            "epochs": EPOCHS,
            "batch": BATCH,
            "train_max_tokens": TRAIN_MAX_TOKENS,
            "score_max_tokens": SCORE_MAX_TOKENS,
            "warmup": WARMUP,
            "weight_decay": WEIGHT_DECAY,
            "selection": "per seed: epoch with best val_llm AUROC; per family: seed with best val_llm AUROC",
        },
        "runs": [],
        "selected": {},
    }
    # Scores per scored file and model column. val_llm scores are kept so the
    # threshold can be picked on held-out train passages, never on dev.
    columns: dict[str, dict[str, list[float]]] = {"dev_pairs": {}, "val_llm": {}}

    def score_all(name: str, model: Any, tokenizer: Any) -> None:
        for split, cols in columns.items():
            cols[name] = score(model, tokenizer, data[split], device)

    # The untrained fallback model: the pipeline's zero-shot detector, scored the same way.
    # Loaded exactly as verikg.detect.nli does (default dtype), so its scores are comparable.
    tokenizer, model = load("deberta_nli")
    model.to(device)
    report["env"]["zeroshot_dtype"] = str(next(model.parameters()).dtype)
    report["zeroshot"] = evaluate(model, tokenizer, data["val"], data["val_llm"], device)
    score_all("zeroshot", model, tokenizer)
    log(f"zeroshot: {report['zeroshot']}")
    del model
    torch.cuda.empty_cache()

    for family in FAMILY_NAMES:
        best_family: tuple[float, int] = (-1.0, -1)
        for seed in SEEDS:
            try:
                record, tokenizer, model = train_one(family, seed, data, device, use_fp16=device == "cuda")
            except FloatingPointError as err:
                log(f"{err}; retrying in fp32")
                record, tokenizer, model = train_one(family, seed, data, device, use_fp16=False)
            score_all(f"{family}_s{seed}", model, tokenizer)
            report["runs"].append(record)
            if record["best"]["val_llm_auroc"] > best_family[0]:
                best_family = (record["best"]["val_llm_auroc"], seed)
                target = OUT / "models" / family
                model.save_pretrained(target)
                tokenizer.save_pretrained(target)
                log(f"saved {family} s{seed} to {target}")
            del model
            torch.cuda.empty_cache()
            report["selected"][family] = {"seed": best_family[1], "val_llm_auroc": best_family[0]}
            write_outputs(data, columns, report)  # after every seed, so a timeout keeps what finished
    write_outputs(data, columns, report)
    log(f"done: {report['selected']}")


#: Which input fields each scores file carries next to the score columns.
_KEEP = {"dev_pairs": ("cand_id", "run_id"), "val_llm": ("pair_id", "passage_id", "gold")}


def write_outputs(
    data: dict[str, list[dict[str, Any]]],
    columns: dict[str, dict[str, list[float]]],
    report: dict[str, Any],
) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for split, cols in columns.items():
        with (OUT / f"{split}_scores.jsonl").open("w", encoding="utf-8") as fh:
            for i, row in enumerate(data[split]):
                keep = {k: row[k] for k in _KEEP[split]}
                fh.write(json.dumps(keep | {k: v[i] for k, v in cols.items()}, allow_nan=False) + "\n")
    (OUT / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
