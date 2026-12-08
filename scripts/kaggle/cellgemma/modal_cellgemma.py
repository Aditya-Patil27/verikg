"""modal_cellgemma.py — the CellGemma Stage 1 kernel on a Modal A10 instead of Kaggle.

Kaggle's GPU queue has held runs for hours at a time since 2026-11-09, so this
runs ``run_cellgemma.py`` unchanged on Modal. An A10 has native bf16, so the
kernel takes its full-precision branch (a Kaggle T4 would have loaded the model
in 4-bit). Weights land in the shared ``verikg-hf-cache`` volume. The kernel
writes to local disk; every SYNC_EVERY seconds its complete lines are copied to
the ``verikg-cellgemma`` volume and committed, so a partial run can be scored
before it ends. Paid from Modal credits: the kernel stops itself after 7 h and
the function is killed at 8 h, about $8 of A10 time at most.

A run resumes: the volume's cellgemma_preds.jsonl is copied back to local disk
first, and the kernel skips the (cell, chemical) rows it already holds. To start
from zero, delete that file from the volume.

Launch through a deployed app and spawn(). ``modal run --detach`` was cancelled
twice (2026-12-04) about two minutes after the local client exited.

usage:
  modal deploy scripts/kaggle/cellgemma/modal_cellgemma.py
  python scripts/kaggle/cellgemma/modal_cellgemma.py        # spawns run(), returns at once
  modal app logs verikg-cellgemma                           # follow progress
  modal volume get --force verikg-cellgemma / <local dir>   # meta.json, cellgemma_preds.jsonl
  modal app stop verikg-cellgemma                           # to stop early / when done
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

import modal

GPU = "A10"
HF_HOME = "/root/.cache/huggingface"
LOCAL_OUT = "/tmp/cellgemma"  # the kernel writes here
VOLUME_OUT = "/results"  # complete lines are copied here, then committed
SYNC_EVERY = 120  # seconds

image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("torch", index_url="https://download.pytorch.org/whl/cu128")
    .uv_pip_install("transformers", "accelerate", "huggingface_hub", "safetensors", "numpy")
    .add_local_file(Path(__file__).parent / "run_cellgemma.py", "/root/run_cellgemma.py")
)
hf_cache = modal.Volume.from_name("verikg-hf-cache", create_if_missing=True)
results = modal.Volume.from_name("verikg-cellgemma", create_if_missing=True)
app = modal.App("verikg-cellgemma")


def sync() -> None:
    """Copy the kernel's output into the volume, leaving out a line still being written."""
    for src in Path(LOCAL_OUT).iterdir():
        data = src.read_bytes()
        if src.suffix == ".jsonl":
            data = data[: data.rfind(b"\n") + 1]
        (Path(VOLUME_OUT) / src.name).write_bytes(data)
    results.commit()


@app.function(
    image=image,
    gpu=GPU,
    timeout=8 * 60 * 60,
    volumes={HF_HOME: hf_cache, VOLUME_OUT: results},
)
def run() -> None:
    os.environ["HF_HOME"] = HF_HOME  # set before the kernel's setdefault to a Kaggle path
    import run_cellgemma as kernel

    kernel.OUT_DIR = LOCAL_OUT
    kernel.pip_install = lambda: None  # the image already holds the dependencies
    os.makedirs(LOCAL_OUT, exist_ok=True)
    prev = Path(VOLUME_OUT) / "cellgemma_preds.jsonl"  # resume from the last committed copy
    if prev.exists():
        (Path(LOCAL_OUT) / prev.name).write_bytes(prev.read_bytes())
    finished = threading.Event()

    def sync_loop() -> None:
        while not finished.wait(SYNC_EVERY):
            try:
                sync()
            except Exception as exc:  # a missed copy is retried on the next round
                print(f"sync failed: {exc!r}", flush=True)

    syncer = threading.Thread(target=sync_loop, daemon=True)
    syncer.start()
    try:
        kernel.main()
    finally:
        finished.set()
        syncer.join()  # no copy may overlap the final one
        sync()


if __name__ == "__main__":
    call = modal.Function.from_name("verikg-cellgemma", "run").spawn()
    print(f"spawned {call.object_id}")
