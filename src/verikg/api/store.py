"""Read-only views over ``runs/`` and the corpus, shaped for the dashboard (FR-10).

Rules this module keeps:

* **Read only.** Nothing here writes a file or calls a model API.
* **No new metrics** (FR-10.4). Every number comes from a file the CLI wrote.
  Counting rows (how many triples a passage has) is display, not a metric.
* **No ground truth** except through eval's own output. Gold flags come from
  ``review_gold.json`` (written by ``verikg review-gold``), which eval refuses to
  write for a held-out split. This module never opens ``reference_relations.jsonl``
  (ADR-007; the leakage lint enforces the import side).
"""

from __future__ import annotations

import itertools
import re
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import orjson

from verikg.common.reasons import REASON_EMITTER, RETRY_WORTHINESS, ReasonCode

RUN_ID = re.compile(r"^run_\d{4}_\d{2}_\d{2}_[0-9a-f]{6}$")
HELD_OUT_SPLITS = frozenset({"test"})
REVIEW_FILENAME = "review_gold.json"
AGGREGATES = {
    "paired": ("paired.json", "dev"),
    "paired_test": ("paired_test.json", "test"),
    "router": ("router.json", "dev"),
    "router_test": ("router_test.json", "test"),
}
_HEADLINE = ("pair_precision", "relation_recall", "f1")
_WS = re.compile(r"\s+")

JSON = dict[str, Any]


class NotFoundError(LookupError):
    """A run or passage that does not exist. The app maps it to HTTP 404."""


def _ci(entry: Any) -> JSON | None:
    if not isinstance(entry, dict):
        return None
    return {k: entry.get(k) for k in ("value", "ci_low", "ci_high", "matched", "total") if k in entry}


def _headline(matcher: Any) -> JSON | None:
    if not isinstance(matcher, dict):
        return None
    return {rate: _ci(matcher.get(rate)) for rate in _HEADLINE}


def _flatten(prefix: str, value: Any, out: dict[str, Any]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten(f"{prefix}.{k}" if prefix else str(k), v, out)
    else:
        out[prefix] = value


def node_key(surface: str) -> str:
    """Graph node identity: casefold + collapsed whitespace. Display only, not a matcher."""
    return _WS.sub(" ", surface.casefold()).strip()


def stage_of(verifier_id: str) -> str:
    return verifier_id.split(".", 1)[0] if "." in verifier_id else verifier_id


@dataclass
class Store:
    runs_root: Path
    data_root: Path
    detector_root: Path = Path("data/detector")
    detector_out: Path = Path("data/detector_out")
    _cache: dict[tuple[str, float], Any] = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    # ------------------------------------------------------------------ files
    def _json(self, path: Path) -> Any:
        """Parsed JSON, cached on (path, mtime). ``None`` when the file is absent."""
        try:
            mtime = path.stat().st_mtime
        except FileNotFoundError:
            return None
        key = (str(path), mtime)
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        value = orjson.loads(path.read_bytes())
        with self._lock:
            self._cache[key] = value
        return value

    def _jsonl(self, path: Path) -> list[JSON]:
        try:
            mtime = path.stat().st_mtime
        except FileNotFoundError:
            return []
        key = (f"jsonl:{path}", mtime)
        with self._lock:
            if key in self._cache:
                return list(self._cache[key])
        rows = [orjson.loads(line) for line in path.read_bytes().splitlines() if line.strip()]
        with self._lock:
            self._cache[key] = rows
        return list(rows)

    def _passages(self) -> dict[str, JSON]:
        return {p["passage_id"]: p for p in self._jsonl(self.data_root / "passages.jsonl")}

    def _splits(self) -> JSON:
        value = self._json(self.data_root / "splits.json")
        return value if isinstance(value, dict) else {}

    # ------------------------------------------------------------------- runs
    def run_ids(self) -> list[str]:
        if not self.runs_root.is_dir():
            return []
        return sorted(
            (
                p.name
                for p in self.runs_root.iterdir()
                if RUN_ID.match(p.name) and (p / "config.json").is_file()
            ),
            reverse=True,
        )

    def run_dir(self, run_id: str) -> Path:
        if not RUN_ID.match(run_id):
            raise NotFoundError(f"not a run id: {run_id!r}")
        path = self.runs_root / run_id
        if not (path / "config.json").is_file():
            raise NotFoundError(f"no run {run_id}")
        return path

    def _config(self, run_id: str) -> JSON:
        record = self._json(self.run_dir(run_id) / "config.json") or {}
        return record if isinstance(record, dict) else {}

    def summary(self, run_id: str) -> JSON:
        run_dir = self.run_dir(run_id)
        record = self._config(run_id)
        cfg: JSON = record.get("config", {})
        results: JSON = self._json(run_dir / "results.json") or {}
        ev: JSON = self._json(run_dir / "eval_pair_match.json") or {}
        detect, verify, retry = cfg.get("detect", {}), cfg.get("verify", {}), cfg.get("retry", {})
        split = cfg.get("run", {}).get("split")
        matchers = ev.get("matchers", {})
        system = results.get("system") or (
            "B0" if not detect.get("enabled") and not verify.get("enabled") else None
        )
        return {
            "run_id": run_id,
            "config_hash": record.get("config_hash"),
            "created_at": record.get("created_at"),
            "split": split,
            "held_out": split in HELD_OUT_SPLITS,
            "complete": bool(results),
            "system": system,
            "arm": results.get("arm") or (retry.get("arm") if retry.get("enabled") else None),
            "k": results.get("k"),
            "model_id": cfg.get("llm", {}).get("model_id"),
            "provider": cfg.get("llm", {}).get("provider"),
            "prompt": cfg.get("extract", {}).get("prompt"),
            "detect": {
                "enabled": bool(detect.get("enabled")),
                "backend": detect.get("backend") if detect.get("enabled") else None,
                "threshold": detect.get("threshold") if detect.get("enabled") else None,
                "model_id": detect.get("model_id") if detect.get("enabled") else None,
            },
            "verify": {
                "enabled": bool(verify.get("enabled")),
                "backend": verify.get("backend") if verify.get("enabled") else None,
                "constraints": verify.get("constraints") if verify.get("enabled") else None,
            },
            "research_grade": results.get("research_grade"),
            "counts": {
                "passages": results.get("n_passages"),
                "attempt0": results.get("n_candidates_attempt0", results.get("n_candidates")),
                "failed_attempt0": results.get("n_failed_attempt0"),
                "recovered": results.get("n_recovered"),
                "final_accepted": results.get("n_final_accepted"),
            },
            "tokens": {
                "input": (results.get("cost") or {}).get("input_tokens"),
                "output": (results.get("cost") or {}).get("output_tokens"),
                "retry_extra": (results.get("extra_input_tokens") or 0)
                + (results.get("extra_output_tokens") or 0)
                if "extra_input_tokens" in results
                else None,
            },
            "eval": {
                "exact": _headline(matchers.get("exact")),
                "exact+rel": _headline(matchers.get("exact+rel")),
                "scored_set": ev.get("scored_set"),
            }
            if ev
            else None,
            "has_review": (run_dir / REVIEW_FILENAME).is_file(),
            "has_ablations": (run_dir / "ablations.json").is_file(),
        }

    def runs(self) -> list[JSON]:
        return [self.summary(r) for r in self.run_ids()]

    def run(self, run_id: str) -> JSON:
        run_dir = self.run_dir(run_id)
        results = self._json(run_dir / "results.json") or {}
        ev = self._json(run_dir / "eval_pair_match.json")
        return {
            "summary": self.summary(run_id),
            "config": self._config(run_id).get("config", {}),
            "results": results,
            "per_reason": results.get("per_reason"),
            "terminations": results.get("terminations"),
            "eval": {
                "matchers": {name: _headline(m) for name, m in (ev or {}).get("matchers", {}).items()},
                "n_passages": (ev or {}).get("n_passages"),
                "scored_set": (ev or {}).get("scored_set"),
                "bootstrap": (ev or {}).get("bootstrap"),
            }
            if ev
            else None,
            "vsh": self._json(run_dir / "vsh.json"),
            "ablations": self._json(run_dir / "ablations.json"),
        }

    # ------------------------------------------------------------ candidates
    def _rows(self, run_id: str) -> tuple[list[JSON], dict[str, list[JSON]], list[JSON]]:
        run_dir = self.run_dir(run_id)
        candidates = self._jsonl(run_dir / "candidates.jsonl")
        verdicts: dict[str, list[JSON]] = defaultdict(list)
        for v in self._jsonl(run_dir / "verdicts.jsonl"):
            verdicts[v["cand_id"]].append(v)
        return candidates, verdicts, self._jsonl(run_dir / "trajectories.jsonl")

    def _kept_ids(self, candidates: list[JSON], chains: list[JSON]) -> tuple[set[str], str]:
        """Same rule as eval's scored set: first-try passes plus accepted retries."""
        if not chains:
            return {c["cand_id"] for c in candidates}, "all"
        roots = {c["root_cand_id"] for c in chains if c.get("root_cand_id")}
        accepted = {c["accepted_cand_id"] for c in chains if c.get("accepted_cand_id")}
        kept = {
            c["cand_id"]
            for c in candidates
            if (c.get("retry_of") is None and c["cand_id"] not in roots) or c["cand_id"] in accepted
        }
        return kept, "kept"

    def _review(self, run_id: str) -> JSON | None:
        if self.summary(run_id)["held_out"]:
            return None  # belt and braces: eval refuses to write it, the API refuses to read it
        review = self._json(self.run_dir(run_id) / REVIEW_FILENAME)
        return review if isinstance(review, dict) else None

    def passages(self, run_id: str) -> JSON:
        summary = self.summary(run_id)
        candidates, verdicts, chains = self._rows(run_id)
        kept, _ = self._kept_ids(candidates, chains)
        review = self._review(run_id)
        texts = self._passages()
        order = list(self._splits().get(summary["split"] or "", []))
        by_passage: dict[str, list[JSON]] = defaultdict(list)
        for c in candidates:
            by_passage[c["passage_id"]].append(c)
        for pid in by_passage:
            if pid not in order:
                order.append(pid)
        chain_by_passage: dict[str, list[JSON]] = defaultdict(list)
        for ch in chains:
            chain_by_passage[ch["passage_id"]].append(ch)
        rows = []
        for pid in order:
            cands = by_passage.get(pid, [])
            gold = (review or {}).get("relations", {}).get(pid) if review else None
            countable = [r for r in gold or [] if not r.get("self_relation")]
            rows.append(
                {
                    "passage_id": pid,
                    "preview": (texts.get(pid, {}).get("text") or "")[:160],
                    "n_candidates": len(cands),
                    "n_attempt0": sum(1 for c in cands if c["attempt_index"] == 0),
                    "n_kept": sum(1 for c in cands if c["cand_id"] in kept),
                    "n_failed_roots": sum(1 for ch in chain_by_passage[pid] if ch.get("root_cand_id")),
                    "n_recovered": sum(1 for ch in chain_by_passage[pid] if ch.get("accepted_cand_id")),
                    "n_rejections": sum(
                        1 for c in cands for v in verdicts.get(c["cand_id"], []) if v["decision"] == "fail"
                    ),
                    "gold": {
                        "relations": len(countable),
                        "found": sum(1 for r in countable if r.get("found")),
                    }
                    if review
                    else None,
                }
            )
        return {"run": summary, "gold_available": review is not None, "passages": rows}

    def passage(self, run_id: str, passage_id: str) -> JSON:
        summary = self.summary(run_id)
        candidates, verdicts, chains = self._rows(run_id)
        text = self._passages().get(passage_id)
        cands = [c for c in candidates if c["passage_id"] == passage_id]
        in_split = passage_id in set(self._splits().get(summary["split"] or "", []))
        if text is None or (not cands and not in_split):
            raise NotFoundError(f"no passage {passage_id} in {run_id}")
        kept, scored_set = self._kept_ids(candidates, chains)
        review = self._review(run_id)
        flags = (review or {}).get("candidates", {})
        out_cands = []
        for c in sorted(cands, key=lambda c: (c["span_start"], c["attempt_index"])):
            out_cands.append(
                {
                    "cand_id": c["cand_id"],
                    "attempt_index": c["attempt_index"],
                    "subject": c["subject"],
                    "predicate": c["predicate"],
                    "object": c["object"],
                    "span_start": c["span_start"],
                    "span_end": c["span_end"],
                    "span_text": c["span_text"],
                    "span_match_score": c["span_match_score"],
                    "retry_of": c.get("retry_of"),
                    "triggering_reason": c.get("triggering_reason"),
                    "prompt_id": c.get("prompt_id", "").split("#", 1)[0],
                    "kept": c["cand_id"] in kept,
                    "verdicts": [
                        {
                            "stage": stage_of(v["verifier_id"]),
                            "verifier_id": v["verifier_id"],
                            "decision": v["decision"],
                            "score": v.get("score"),
                            "reason_code": v.get("reason_code"),
                            "detail": v.get("detail"),
                        }
                        for v in verdicts.get(c["cand_id"], [])
                    ],
                    "gold": flags.get(c["cand_id"]) if review else None,
                }
            )
        return {
            "run": summary,
            "passage": {"passage_id": passage_id, "doc_id": text.get("doc_id"), "text": text.get("text", "")},
            "scored_set": scored_set,
            "candidates": out_cands,
            "chains": [ch for ch in chains if ch["passage_id"] == passage_id],
            "gold": {
                "available": review is not None,
                "why_not": None
                if review is not None
                else (
                    "held-out split: gold is never shown (ADR-007)"
                    if summary["held_out"]
                    else "no review_gold.json yet: run `make review-gold`"
                ),
                "relations": (review or {}).get("relations", {}).get(passage_id, []) if review else [],
            },
        }

    # ------------------------------------------------------------------ graph
    def graph(self, run_id: str, passage_id: str | None = None) -> JSON:
        summary = self.summary(run_id)
        candidates, _, chains = self._rows(run_id)
        kept, scored_set = self._kept_ids(candidates, chains)
        review = self._review(run_id)
        flags = (review or {}).get("candidates", {})
        labels: dict[str, Counter[str]] = defaultdict(Counter)
        types: dict[str, Counter[str]] = defaultdict(Counter)
        passages: dict[str, set[str]] = defaultdict(set)
        edges = []
        for c in candidates:
            if c["cand_id"] not in kept or (passage_id and c["passage_id"] != passage_id):
                continue
            s, o = node_key(c["subject"]["surface"]), node_key(c["object"]["surface"])
            if not s or not o:
                continue
            for key, term in ((s, c["subject"]), (o, c["object"])):
                labels[key][term["surface"].strip()] += 1
                if term.get("type"):
                    types[key][term["type"]] += 1
                passages[key].add(c["passage_id"])
            edges.append(
                {
                    "id": c["cand_id"],
                    "source": s,
                    "target": o,
                    "predicate": c["predicate"]["surface"],
                    "passage_id": c["passage_id"],
                    "span_text": c["span_text"],
                    "attempt_index": c["attempt_index"],
                    "triggering_reason": c.get("triggering_reason"),
                    "gold": flags.get(c["cand_id"]) if review else None,
                }
            )
        degree: Counter[str] = Counter()
        for e in edges:
            degree[e["source"]] += 1
            degree[e["target"]] += 1
        nodes = [
            {
                "id": key,
                "label": labels[key].most_common(1)[0][0],
                "type": types[key].most_common(1)[0][0] if types[key] else None,
                "degree": degree[key],
                "n_passages": len(passages[key]),
            }
            for key in labels
        ]
        return {
            "run": summary,
            "scored_set": scored_set,
            "gold_available": review is not None,
            "nodes": nodes,
            "edges": edges,
        }

    # ---------------------------------------------------------------- compare
    def compare(self, a: str, b: str) -> JSON:
        cfg_a: dict[str, Any] = {}
        cfg_b: dict[str, Any] = {}
        _flatten("", self._config(a).get("config", {}), cfg_a)
        _flatten("", self._config(b).get("config", {}), cfg_b)
        diff = [
            {"key": k, "a": cfg_a.get(k), "b": cfg_b.get(k)}
            for k in sorted(set(cfg_a) | set(cfg_b))
            if cfg_a.get(k) != cfg_b.get(k)
        ]
        ra = self._json(self.run_dir(a) / "results.json") or {}
        rb = self._json(self.run_dir(b) / "results.json") or {}
        reasons = sorted(set(ra.get("per_reason") or {}) | set(rb.get("per_reason") or {}))
        return {
            "a": self.summary(a),
            "b": self.summary(b),
            "comparable": self.summary(a)["split"] == self.summary(b)["split"],
            "config_diff": diff,
            "per_reason": [
                {
                    "reason": r,
                    "a": (ra.get("per_reason") or {}).get(r),
                    "b": (rb.get("per_reason") or {}).get(r),
                }
                for r in reasons
            ],
            "paired": self._paired_for(a, b),
        }

    def _paired_for(self, a: str, b: str) -> JSON | None:
        """The paired comparison score_paired already wrote for these two runs, if any."""
        for name in ("paired", "paired_test"):
            doc = self._json(self.runs_root / AGGREGATES[name][0])
            for key, pair in ((doc or {}).get("pairs") or {}).items():
                runs = {pair.get("a", {}).get("run"), pair.get("b", {}).get("run")}
                if runs == {a, b}:
                    return {"source": AGGREGATES[name][0], "key": key, **pair}
        return None

    # --------------------------------------------------------------- overview
    def _arms(self, name: str) -> list[JSON]:
        doc = self._json(self.runs_root / AGGREGATES[name][0])
        if not isinstance(doc, dict):
            return []
        return [
            {
                "run_id": run_id,
                "arm": arm.get("arm"),
                "detect_threshold": arm.get("detect_threshold"),
                "totals": arm.get("totals"),
            }
            for run_id, arm in (doc.get("arms") or {}).items()
        ]

    def _pairs(self, name: str) -> list[JSON]:
        doc = self._json(self.runs_root / AGGREGATES[name][0])
        if not isinstance(doc, dict):
            return []
        return [
            {
                "key": key,
                "a": p.get("a"),
                "b": p.get("b"),
                "detect_threshold": p.get("detect_threshold"),
                "totals": p.get("totals"),
                "tokens": p.get("tokens"),
                "calls": p.get("calls"),
                "recovery": {k: v for k, v in (p.get("recovery") or {}).items() if k != "by_cell"},
            }
            for key, p in (doc.get("pairs") or {}).items()
        ]

    def ablations(self) -> list[JSON]:
        out = []
        for run_id in self.run_ids():
            run_dir = self.runs_root / run_id
            doc = self._json(run_dir / "ablations.json")
            if not isinstance(doc, dict):
                continue
            arms = {
                name: {
                    "note": arm.get("note"),
                    "kept": arm.get("kept"),
                    "exact": _headline(arm.get("exact")),
                    "exact+rel": _headline(arm.get("exact+rel")),
                }
                for name, arm in (doc.get("arms") or {}).items()
            }
            ev = self._json(run_dir / "eval_pair_match.json") or {}
            summary = self.summary(run_id)
            if ev:
                arms["A4"] = {
                    "note": f"full VeriKG: detect + verify + {summary['arm']} retry",
                    "kept": ev.get("n_candidates"),
                    "exact": _headline(ev.get("matchers", {}).get("exact")),
                    "exact+rel": _headline(ev.get("matchers", {}).get("exact+rel")),
                }
            out.append(
                {
                    "run_id": run_id,
                    "split": doc.get("split"),
                    "arm": summary["arm"],
                    "detect_threshold": doc.get("detect_threshold"),
                    "n_passages": doc.get("n_passages"),
                    "arms": arms,
                }
            )
        return out

    def overview(self) -> JSON:
        summaries = self.runs()
        splits = Counter(s["split"] for s in summaries)
        return {
            "counts": {
                "runs": len(summaries),
                "complete": sum(1 for s in summaries if s["complete"]),
                "evaluated": sum(1 for s in summaries if s["eval"]),
                "by_split": dict(splits),
            },
            "retry": {
                "dev": {"arms": self._arms("paired"), "pairs": self._pairs("paired")},
                "test": {"arms": self._arms("paired_test"), "pairs": self._pairs("paired_test")},
            },
            "ablations": self.ablations(),
            "detector": self.detector_headline(),
        }

    # --------------------------------------------------------------- detector
    def detector_headline(self) -> JSON | None:
        doc = self._json(self.runs_root / "detector_eval.json")
        if not isinstance(doc, dict):
            return None
        pop = (doc.get("populations") or {}).get("b0_attempt0", {}).get("exact", {})
        return {
            family: {
                "auroc": entry.get("auroc"),
                "ci": entry.get("ci"),
                "threshold": (entry.get("at_threshold") or {}).get("threshold"),
            }
            for family, entry in pop.items()
        }

    def detector(self) -> JSON:
        report = self._json(self.detector_out / "report.json") or {}
        manifest = self._json(self.detector_root / "manifest.json") or {}
        runs = [
            {
                "family": r.get("family"),
                "seed": r.get("seed"),
                "epochs": [
                    {
                        k: e.get(k)
                        for k in ("epoch", "val_auroc", "val_llm_auroc", "val_acc_at_0.5", "elapsed_s")
                    }
                    for e in r.get("epochs", [])
                ],
            }
            for r in report.get("runs", [])
        ]
        return {
            "eval": self._json(self.runs_root / "detector_eval.json"),
            "training": {
                "labels": manifest.get("train_labels"),
                "counts": manifest.get("counts"),
                "selected": report.get("selected"),
                "zeroshot": report.get("zeroshot"),
                "runs": runs,
            },
            "checkpoint_present": (
                self.detector_out / "models" / "pubmedbert" / "model.safetensors"
            ).is_file(),
        }


def _reason_docs() -> dict[str, str]:
    """Each code's attribute docstring. Python drops them at runtime, so read the source."""
    import ast
    import inspect

    from verikg.common import reasons as module

    docs: dict[str, str] = {}
    for node in ast.walk(ast.parse(inspect.getsource(module))):
        if isinstance(node, ast.ClassDef) and node.name == "ReasonCode":
            body = node.body
            for stmt, nxt in itertools.pairwise(body):
                if (
                    isinstance(stmt, ast.Assign)
                    and isinstance(stmt.targets[0], ast.Name)
                    and isinstance(nxt, ast.Expr)
                    and isinstance(nxt.value, ast.Constant)
                    and isinstance(nxt.value.value, str)
                ):
                    docs[stmt.targets[0].id] = nxt.value.value.strip()
    return docs


def reasons() -> list[JSON]:
    """The 8-code failure taxonomy with its documented meaning, owner and retry hypothesis."""
    docs = _reason_docs()
    return [
        {
            "code": code.value,
            "meaning": docs.get(code.name, ""),
            "emitter": REASON_EMITTER[code],
            "retry_worthiness": RETRY_WORTHINESS[code],
        }
        for code in ReasonCode
    ]
