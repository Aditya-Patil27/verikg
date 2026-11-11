"""modal_vllm.py — an open model on Modal, as a third labeller for the detector data.

Serves one model with vLLM behind an OpenAI-compatible endpoint, so
``scripts/label_detector_data.py --model qwen3-30b`` reaches it through the same
cached client as every other labeller. Paid from Modal credits; no Claude or
Groq quota is touched.

* **Model.** Qwen3-30B-A3B-Instruct-2507: Apache 2.0 (no licence strings on a
  detector trained from its labels), a different family from gpt-oss and Claude
  (so its mistakes are less correlated with theirs), and non-thinking only.
* **Locked.** vLLM refuses any request without ``VLLM_API_KEY``, which comes from
  the Modal secret ``verikg-vllm``. The same value is ``MODAL_VLLM_API_KEY`` in .env.
* **Stops itself.** The container shuts down after ``SCALEDOWN`` idle seconds, so
  a forgotten endpoint costs a few minutes of GPU, not a day. ``modal app stop
  verikg-vllm`` stops it at once.

usage:
  modal deploy scripts/modal_vllm.py    # prints the URL; put <URL>/v1 in .env as MODAL_VLLM_BASE_URL
  modal app stop verikg-vllm            # when the labelling run is done
"""

from __future__ import annotations

import os
import subprocess

import modal

MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507"
GPU = "A100-80GB"
SCALEDOWN = 300  # idle seconds before the GPU is released
PORT = 8000

image = (
    modal.Image.from_registry("nvidia/cuda:12.8.0-devel-ubuntu22.04", add_python="3.12")
    .entrypoint([])
    .uv_pip_install("vllm==0.10.1.1", "huggingface_hub[hf_transfer]==0.34.4")
    .env({"HF_HUB_ENABLE_HF_TRANSFER": "1"})
)

hf_cache = modal.Volume.from_name("verikg-hf-cache", create_if_missing=True)
vllm_cache = modal.Volume.from_name("verikg-vllm-cache", create_if_missing=True)

app = modal.App("verikg-vllm")


@app.function(
    image=image,
    gpu=GPU,
    scaledown_window=SCALEDOWN,
    timeout=60 * 60,
    max_containers=1,
    secrets=[modal.Secret.from_name("verikg-vllm")],
    volumes={"/root/.cache/huggingface": hf_cache, "/root/.cache/vllm": vllm_cache},
)
@modal.concurrent(max_inputs=32)
@modal.web_server(port=PORT, startup_timeout=20 * 60)
def serve() -> None:
    cmd = [
        "vllm",
        "serve",
        MODEL,
        "--served-model-name",
        MODEL,
        "--host",
        "0.0.0.0",
        "--port",
        str(PORT),
        "--api-key",
        os.environ["VLLM_API_KEY"],
        "--max-model-len",
        "8192",
        "--gpu-memory-utilization",
        "0.92",
    ]
    subprocess.Popen(cmd)  # fixed argv, no shell
