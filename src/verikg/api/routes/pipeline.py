"""Pipeline monitoring and table status endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/api/pipeline", tags=["Pipeline Status"])

DATA_DIR = Path("data")

TABLE_FILES = [
    ("documents", "documents.jsonl", "Source literature corpus retrieved from PubMed"),
    ("passages", "passages.jsonl", "Segmented passages with strict offset invariants"),
    ("candidates", "candidates.jsonl", "Extracted triples per attempt with retry chain"),
    ("verdicts", "verdicts.jsonl", "Judgements from NLI detector and schema validator"),
    ("graph_edges", "graph_edges.jsonl", "Committed graph triples with merged provenance"),
    ("annotations", "annotations.jsonl", "Human-adjudicated review records (double-annotation queue)"),
]


@router.get("/status")
def get_pipeline_status() -> dict:
    """Returns status and row counts of all 6 append-only JSONL tables."""
    tables_info = []
    total_records = 0

    for table_name, filename, description in TABLE_FILES:
        filepath = DATA_DIR / filename
        count = 0
        file_size_bytes = 0
        last_modified = None

        if filepath.exists():
            file_size_bytes = filepath.stat().st_size
            last_modified = filepath.stat().st_mtime
            with open(filepath, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        count += 1

        total_records += count
        tables_info.append({
            "table": table_name,
            "filename": filename,
            "description": description,
            "row_count": count,
            "size_bytes": file_size_bytes,
            "exists": filepath.exists(),
        })

    return {
        "status": "ready",
        "total_records": total_records,
        "tables": tables_info,
        "architecture_milestone": "Phase P2 / Review Prep",
        "active_constraints": ["UMLS v1 (configs/constraints/umls.v1.yaml)", "Wikidata v1"],
    }
