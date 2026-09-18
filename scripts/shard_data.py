#!/usr/bin/env python3
"""Shard a passages.jsonl file into 5 separate files by doc_id.

This ensures no document is split across multiple team members,
preventing data leakage and duplicate evaluation on the same document context.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path


def shard_data(input_file: Path, output_dir: Path) -> None:
    if not input_file.exists():
        print(f"Error: {input_file} does not exist.")
        sys.exit(1)

    output_dir.mkdir(parents=True, exist_ok=True)

    # Read all passages and group by doc_id
    doc_to_passages = defaultdict(list)
    total_passages = 0
    with open(input_file, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            record = json.loads(line)
            doc_id = record["doc_id"]
            doc_to_passages[doc_id].append(record)
            total_passages += 1

    doc_ids = list(doc_to_passages.keys())
    # Sort doc_ids to ensure deterministic splitting
    doc_ids.sort()

    total_docs = len(doc_ids)
    print(f"Loaded {total_passages} passages across {total_docs} documents.")

    team_members = ["aditya", "prathmesh", "priyansh", "sakshant", "sanket"]
    num_members = len(team_members)

    # Split doc_ids into 5 buckets
    chunk_size = (total_docs + num_members - 1) // num_members  # ceil division
    buckets: dict[str, list[str]] = {member: [] for member in team_members}

    for i, doc_id in enumerate(doc_ids):
        member_idx = i // chunk_size
        if member_idx >= num_members:
            member_idx = num_members - 1
        member = team_members[member_idx]
        buckets[member].append(doc_id)

    # Write out the sharded files
    for member in team_members:
        member_doc_ids = buckets[member]
        out_path = output_dir / f"passages_{member}.jsonl"

        written_passages = 0
        with open(out_path, "w", encoding="utf-8") as f_out:
            for d_id in member_doc_ids:
                for passage in doc_to_passages[d_id]:
                    f_out.write(json.dumps(passage, ensure_ascii=False) + "\n")
                    written_passages += 1

        print(f"Wrote {written_passages} passages ({len(member_doc_ids)} docs) to {out_path.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Shard passages.jsonl for the team")
    parser.add_argument("input_file", type=Path, help="Path to input passages.jsonl")
    parser.add_argument("--out", type=Path, default=Path("data/raw/sharded"), help="Output directory")
    args = parser.parse_args()

    shard_data(args.input_file, args.out)
