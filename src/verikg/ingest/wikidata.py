"""Wikidata ingest — General domain text -> documents, passages, splits.

This provides the general-domain test set (test-general) mandated by the Master Guide.
It consumes a JSONL of Wikidata items and their associated Wikipedia summary text,
producing the canonical Document and Passage tables.

Usage:
    uv run python -m verikg.ingest.wikidata --raw data/raw/wikidata/items.jsonl --out data/wikidata
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import orjson

from verikg.common.jsonl import write_rows
from verikg.common.schemas import Document, Passage

__all__ = [
    "LICENSE",
    "SEGMENTER_ID",
    "doc_id_for",
    "ingest",
    "main",
    "passage_id_for",
    "to_document",
    "to_passage",
]

LICENSE = "CC0 1.0 (Wikidata) / CC BY-SA 4.0 (Wikipedia text)"
SEGMENTER_ID = "whole_summary.v1"
SPLIT = "test-general"

DOCUMENTS_FILE = "documents.jsonl"
PASSAGES_FILE = "passages.jsonl"
SPLITS_FILE = "splits.json"
OUTPUT_FILES = (DOCUMENTS_FILE, PASSAGES_FILE, SPLITS_FILE)


def doc_id_for(qid: str) -> str:
    return f"doc:wikidata:{qid}"


def passage_id_for(qid: str) -> str:
    return f"psg:wikidata:{qid}:0"


def to_document(item: dict[str, str], retrieved_at: datetime) -> Document:
    return Document(
        doc_id=doc_id_for(item["qid"]),
        source="wikidata",
        external_id=item["qid"],
        text=item["text"],
        retrieved_at=retrieved_at,
        license=LICENSE,
        meta={"title": item.get("title", ""), "wikidata_split": SPLIT},
    )


def to_passage(item: dict[str, str]) -> Passage:
    text = item["text"]
    return Passage(
        passage_id=passage_id_for(item["qid"]),
        doc_id=doc_id_for(item["qid"]),
        start=0,
        end=len(text),
        text=text,
        segmenter_id=SEGMENTER_ID,
    )


def ingest(raw_items: list[dict[str, str]], out: Path, retrieved_at: datetime) -> dict[str, object]:
    clashes = [name for name in OUTPUT_FILES if (out / name).exists()]
    if clashes:
        raise FileExistsError(f"{out} already has {', '.join(clashes)}; pass --force to rebuild it")

    documents = [to_document(item, retrieved_at) for item in raw_items]
    passages = [to_passage(item) for item in raw_items]

    # All goes to test-general
    splits = {"source": "wikidata", SPLIT: [p.passage_id for p in passages]}

    out.mkdir(parents=True, exist_ok=True)
    write_rows(out / DOCUMENTS_FILE, documents, table="documents")
    write_rows(out / PASSAGES_FILE, passages, table="passages")

    with (out / SPLITS_FILE).open("x", encoding="utf-8", newline="\n") as fh:
        fh.write(orjson.dumps(splits, option=orjson.OPT_INDENT_2).decode("utf-8"))
        fh.write("\n")

    return {"documents": len(documents), "split": SPLIT}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest Wikidata summaries into JSONL tables.")
    parser.add_argument("--raw", type=Path, required=True, help="Input items.jsonl (qid, text, title).")
    parser.add_argument("--out", type=Path, required=True, help="Output folder, e.g. data/wikidata.")
    parser.add_argument("--force", action="store_true", help="DELETE output dir first.")
    args = parser.parse_args(argv)

    raw: Path = args.raw
    out: Path = args.out

    if args.force and out.exists():
        shutil.rmtree(out)

    if not raw.exists():
        print(f"error: input file {raw} not found.", file=sys.stderr)
        return 2

    # Parse JSONL
    items = []
    with open(raw, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                items.append(json.loads(line))

    retrieved_at = datetime.fromtimestamp(raw.stat().st_mtime, tz=UTC).replace(microsecond=0)

    try:
        stats = ingest(items, out, retrieved_at)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(orjson.dumps(stats, option=orjson.OPT_INDENT_2).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
