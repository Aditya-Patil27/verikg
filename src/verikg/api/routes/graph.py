"""Knowledge Graph browser and provenance endpoints (FR-10.2, FR-7)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/graph", tags=["Knowledge Graph"])

DATA_DIR = Path("data")


def _read_jsonl(filename: str) -> list[dict]:
    path = DATA_DIR / filename
    if not path.exists():
        return []
    records = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return records


@router.get("/elements")
def get_graph_elements() -> dict:
    """Returns nodes and edges formatted for visual graph rendering."""
    edges_raw = _read_jsonl("graph_edges.jsonl")
    candidates_raw = _read_jsonl("candidates.jsonl")

    # Map candidate terms to retrieve surface names and entity types
    term_meta: dict[str, dict] = {}
    for c in candidates_raw:
        s = c.get("subject", {})
        o = c.get("object", {})
        if s.get("uri"):
            term_meta[s["uri"]] = {"surface": s.get("surface"), "type": s.get("type", "Entity")}
        if o.get("uri"):
            term_meta[o["uri"]] = {"surface": o.get("surface"), "type": o.get("type", "Entity")}

    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    for e in edges_raw:
        s_uri = e["subject_uri"]
        o_uri = e["object_uri"]
        p_uri = e["predicate_uri"]
        edge_id = e["edge_id"]
        conf = e.get("confidence", 1.0)
        prov_count = len(e.get("provenance", []))

        # Node Subject
        if s_uri not in nodes:
            meta = term_meta.get(s_uri, {})
            nodes[s_uri] = {
                "id": s_uri,
                "label": meta.get("surface") or s_uri.split(":")[-1],
                "type": meta.get("type") or ("Drug" if "C00" in s_uri else "Entity"),
                "degree": 0,
            }
        nodes[s_uri]["degree"] += 1

        # Node Object
        if o_uri not in nodes:
            meta = term_meta.get(o_uri, {})
            nodes[o_uri] = {
                "id": o_uri,
                "label": meta.get("surface") or o_uri.split(":")[-1],
                "type": meta.get("type") or ("Disease" if "C00" in o_uri else "Entity"),
                "degree": 0,
            }
        nodes[o_uri]["degree"] += 1

        edges.append({
            "id": edge_id,
            "source": s_uri,
            "target": o_uri,
            "label": p_uri,
            "confidence": conf,
            "provenance_count": prov_count,
        })

    return {
        "nodes": list(nodes.values()),
        "edges": edges,
        "total_nodes": len(nodes),
        "total_edges": len(edges),
    }


@router.get("/edge/{edge_id}")
def get_edge_provenance(edge_id: str) -> dict:
    """Returns full provenance chain for an edge (FR-10.2 provenance-on-click)."""
    edges_raw = _read_jsonl("graph_edges.jsonl")
    passages = {p["passage_id"]: p for p in _read_jsonl("passages.jsonl")}
    documents = {d["doc_id"]: d for d in _read_jsonl("documents.jsonl")}

    target_edge = next((e for e in edges_raw if e["edge_id"] == edge_id), None)
    if not target_edge:
        raise HTTPException(status_code=404, detail=f"Edge {edge_id} not found")

    enriched_provenance = []
    for prov in target_edge.get("provenance", []):
        p_id = prov.get("passage_id")
        d_id = prov.get("doc_id")
        psg = passages.get(p_id, {})
        doc = documents.get(d_id, {})

        enriched_provenance.append({
            "cand_id": prov.get("cand_id"),
            "attempt_index": prov.get("attempt_index", 0),
            "passage_id": p_id,
            "passage_text": psg.get("text", ""),
            "doc_id": d_id,
            "doc_source": doc.get("source", "pubmed"),
            "doc_external_id": doc.get("external_id", ""),
            "doc_meta": doc.get("meta", {}),
            "span_text": prov.get("span_text", ""),
        })

    return {
        "edge_id": target_edge["edge_id"],
        "subject_uri": target_edge["subject_uri"],
        "predicate_uri": target_edge["predicate_uri"],
        "object_uri": target_edge["object_uri"],
        "confidence": target_edge.get("confidence", 1.0),
        "provenance": enriched_provenance,
    }
