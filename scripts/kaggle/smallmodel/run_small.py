"""run_small.py — the ADR-028 small-model dev runs on a Kaggle GPU, served by Ollama.

Runs as a Kaggle script kernel (``kernel-metadata.json`` next to this file). The
private dataset ``verikg-smallmodel-code`` holds the repo's ``src``, ``configs``,
``prompts`` and ``pyproject.toml``, plus ``data/biored`` cut down to the dev split
(``scripts/kaggle/smallmodel/build_dataset.py``). No gold is uploaded (ADR-007):
the runs come back with ``make smallmodel-fetch`` and are scored locally.

Order: B0 first, so its first-try answers fill the response cache, then the three
retry arms side by side. Ollama serves them on GPU 0 with three parallel slots;
the verikg processes, and so the zero-shot detector, use GPU 1.

The overrides below are the ones ``ollama_dev.py --check`` diffed against the
gpt-oss-120b twins on the laptop: only provider, model, thinking level and pacing
differ.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

MODEL = os.environ.get("VERIKG_OLLAMA_MODEL", "qwen3.5:4b")
#: Kaggle kills a session at 12 h. Stop starting attempts well before that, so the
#: runs folder and the cache are written out.
DEADLINE_S = 11 * 3600
START = time.time()
WORK = Path("/kaggle/working")
REPO = WORK / "verikg"

PACE = ["llm.calls_per_minute=null", "llm.calls_per_day=null"]
#: Thinking off (ADR-028 amendment 1): at "low", Qwen3.5-4B still thinks without
#: limit and spent the whole 2,048-token budget on a one-sentence probe.
THINK = ["llm.thinking_level=none"]
BASE = ["run.split=dev", "llm.provider=ollama", f"llm.model_id={MODEL}", *THINK, *PACE]
B0 = (
    "B0",
    "configs/baselines/B0.yaml",
    ["detect.threshold=0.5", "verify.constraints=configs/constraints/umls.v1.yaml"],
)
ARMS: list[tuple[str, str, list[str]]] = [
    ("targeted", "configs/ablations/A4.yaml", []),
    ("random", "configs/ablations/A4-random.yaml", []),
    ("placebo", "configs/ablations/A4-placebo.yaml", []),
]


def log(msg: str) -> None:
    print(f"[{(time.time() - START) / 60:6.1f} min] {msg}", flush=True)


def sh(cmd: str) -> None:
    log(f"$ {cmd}")
    subprocess.run(cmd, shell=True, check=True)


def unpack_repo() -> None:
    tars = glob.glob("/kaggle/input/**/verikg.tar.gz", recursive=True)
    if tars:
        REPO.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tars[0]) as tf:
            tf.extractall(REPO, filter="data")
        return
    trees = [Path(p).parent for p in glob.glob("/kaggle/input/**/pyproject.toml", recursive=True)]
    if not trees:
        sys.exit("no verikg.tar.gz or pyproject.toml under /kaggle/input")
    shutil.copytree(trees[0], REPO)


def start_ollama() -> None:
    sh("apt-get -qq update && apt-get -qq install -y zstd > /dev/null")
    sh("curl -fsSL https://ollama.com/install.sh | sh")
    env = {
        **os.environ,
        "CUDA_VISIBLE_DEVICES": "0",
        "OLLAMA_NUM_PARALLEL": "3",
        # Retry prompts carry the abstract, the first answer and the reasons; the
        # default window would cut them silently.
        "OLLAMA_CONTEXT_LENGTH": "16384",
        "OLLAMA_KEEP_ALIVE": "-1",
    }
    # The server outlives this function, so its log file stays open with it.
    server_log = open(WORK / "ollama.log", "w")  # noqa: SIM115
    subprocess.Popen(["ollama", "serve"], env=env, stdout=server_log, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            urllib.request.urlopen("http://localhost:11434/api/version", timeout=2)
            break
        except OSError:
            time.sleep(2)
    sh(f"ollama pull {MODEL}")
    sh("ollama --version")


def probe() -> None:
    """One call shaped like the pipeline's, logged so the run record shows what the server did."""
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": 'Reply with JSON {"ok": true}.'}],
        "temperature": 0.0,
        "max_tokens": 2048,
        "reasoning_effort": "none",
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "probe",
                "schema": {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
            },
        },
    }
    req = urllib.request.Request(
        "http://localhost:11434/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    t = time.time()
    out = json.load(urllib.request.urlopen(req, timeout=600))
    log(f"probe {time.time() - t:.1f}s: {json.dumps(out)[:1500]}")


def run(label: str, cfg: str, extra: list[str]) -> int:
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "1", "PYTHONUNBUFFERED": "1"}
    rc = 1
    for attempt in range(1, 4):
        if time.time() - START > DEADLINE_S:
            log(f"[{label}] deadline reached, not starting attempt {attempt}")
            return rc
        with open(WORK / f"{label}.log", "a") as fh:
            rc = subprocess.run(
                ["verikg", "run", "--config", cfg, *BASE, *extra],
                cwd=REPO,
                env=env,
                stdout=fh,
                stderr=subprocess.STDOUT,
            ).returncode
        log(f"[{label}] attempt {attempt} exit={rc}")
        if rc == 0:
            return 0
        time.sleep(30)
    return rc


def main() -> None:
    unpack_repo()
    deps = "'hydra-core>=1.3' 'orjson>=3.10' 'typer>=0.12' 'python-dotenv>=1.0' 'anthropic>=2.8.0'"
    sh(f"pip install -q {deps} && pip install -q --no-deps -e {REPO}")
    start_ollama()
    probe()
    log("B0 start")
    run(*B0)
    log("arms start")
    procs: list[tuple[str, int]] = []
    if sys.platform == "win32":
        sys.exit("os.fork is Linux only: run this script on Kaggle")
    for arm in ARMS:
        pid = os.fork()
        if pid == 0:
            os._exit(run(*arm))
        procs.append((arm[0], pid))
    for label, pid in procs:
        _, status = os.waitpid(pid, 0)
        log(f"[{label}] done, status {os.waitstatus_to_exitcode(status)}")
    for path in sorted((REPO / "runs").glob("run_*/results.json")):
        log(f"{path.parent.name}: {path.read_text()[:400]}")
    log("all done")


if __name__ == "__main__":
    main()
