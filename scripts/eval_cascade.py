"""Small model first, Claude for the leftovers: how much of the graph does the small model build?

Real PubMed abstracts (fetched once, saved) go through two systems:

    cascade      the small model with judges + targeted retry; Claude only when the
                 small model leaves failures it could not repair (verikg.qa.service.ingest)
    claude-only  Claude with the same judges + targeted retry

Reported per system: accepted facts, Claude calls, all model calls, tokens, seconds.

    uv run python scripts/eval_cascade.py fetch --n 20
    uv run python scripts/eval_cascade.py run --small qwen4b
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx

from verikg.pipeline import REPO_ROOT
from verikg.qa.build import SMALL_MODELS, SONNET, make_clients, make_extractor
from verikg.qa.kg import FactIndex
from verikg.qa.service import ingest

ROOT = Path("runs/cascade")
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
#: Drug-gene-disease topics like BioRED's, from recent years, so the abstracts are new to the graph.
TOPICS = [
    "metformin AMPK", "statin LDL receptor", "tamoxifen estrogen receptor breast cancer",
    "imatinib BCR-ABL", "aspirin COX-2 colorectal", "curcumin NF-kB", "resveratrol SIRT1",
    "dexamethasone glucocorticoid receptor inflammation", "lithium GSK-3", "sorafenib VEGFR hepatocellular",
]  # fmt: skip


def cmd_fetch(args: argparse.Namespace) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    out = ROOT / "abstracts.jsonl"
    per_topic = max(1, args.n // len(TOPICS))
    rows: list[dict[str, Any]] = []
    with httpx.Client(timeout=30) as http:
        for topic in TOPICS:
            ids = http.get(
                f"{EUTILS}/esearch.fcgi",
                params={
                    "db": "pubmed",
                    "term": f"{topic} AND hasabstract AND 2025:2026[dp]",
                    "retmax": per_topic,
                    "sort": "relevance",
                    "retmode": "json",
                },
            ).json()["esearchresult"]["idlist"]
            time.sleep(0.4)
            if not ids:
                continue
            xml = http.get(
                f"{EUTILS}/efetch.fcgi", params={"db": "pubmed", "id": ",".join(ids), "retmode": "xml"}
            ).text
            time.sleep(0.4)
            for art in ElementTree.fromstring(xml).iter("PubmedArticle"):
                pmid = art.findtext(".//PMID") or ""
                parts = ["".join(a.itertext()) for a in art.iter("AbstractText")]
                text = " ".join(" ".join(parts).split())
                if 300 <= len(text) <= 3000:
                    rows.append({"pmid": pmid, "topic": topic, "text": text})
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(f"wrote {len(rows)} abstracts -> {out}")


def cmd_run(args: argparse.Namespace) -> None:
    abstracts = [json.loads(x) for x in (ROOT / "abstracts.jsonl").read_text(encoding="utf-8").splitlines()]
    small = SMALL_MODELS[args.small]
    systems: dict[str, Any] = {}
    for name in ("cascade", "claude-only"):
        clients = make_clients({small.provider, "anthropic"}, Path("runs"), max_cost_usd=10.0)
        claude = make_extractor(SONNET, clients.by_provider["anthropic"], repo_root=REPO_ROOT)
        chain = [make_extractor(small, clients.by_provider[small.provider], repo_root=REPO_ROOT), claude]
        if name == "claude-only":
            chain = [claude]
        index = FactIndex()
        per: list[dict[str, Any]] = []
        t0 = time.perf_counter()
        for a in abstracts:
            r = ingest(a["text"], index, chain)
            per.append(
                {
                    "pmid": a["pmid"],
                    "models": [
                        {k: m[k] for k in ("model_id", "proposed", "failed_first_try", "accepted")}
                        | {"new": len(m["new_facts"])}
                        for m in r["models"]
                    ],
                }
            )
        secs = time.perf_counter() - t0
        new_by_model: dict[str, int] = {}
        claude_used = 0
        for p in per:
            for m in p["models"]:
                new_by_model[m["model_id"]] = new_by_model.get(m["model_id"], 0) + m["new"]
            claude_used += any(m["model_id"].startswith("claude") for m in p["models"])
        systems[name] = {
            "abstracts": len(abstracts),
            "facts": len(index),
            "facts_by_model": new_by_model,
            "abstracts_needing_claude": claude_used,
            "seconds": round(secs, 1),
            "cost": clients.meter.snapshot(),
            "per_abstract": per,
        }
        print(name, {k: v for k, v in systems[name].items() if k != "per_abstract"})
    out = ROOT / f"results_{args.small}.json"
    out.write_text(json.dumps(systems, indent=1), encoding="utf-8")
    print(f"wrote {out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--n", type=int, default=20)
    r = sub.add_parser("run")
    r.add_argument("--small", choices=sorted(SMALL_MODELS), default="qwen4b")
    args = ap.parse_args()
    {"fetch": cmd_fetch, "run": cmd_run}[args.cmd](args)


if __name__ == "__main__":
    main()
