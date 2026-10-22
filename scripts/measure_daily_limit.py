"""measure_daily_limit.py — read Groq's free-tier tokens-per-day limit off a live 429.

Groq's response headers report requests per day and tokens per MINUTE, not tokens
per day. The daily limit only shows in the 429 that refuses a call past it:
"... on tokens per day (TPD): Limit L, Used U, Requested R ...". This script spends
one key's daily budget on padded prompts (paced under the per-minute cap) until that
429 arrives, then records it. The organisation id in the message is redacted.

It uses ONE key (--key-index, default the last in GROQ_API_KEY). Keys of one account
share one quota, so every key of that account is spent for the day too.

usage: uv run python scripts/measure_daily_limit.py [--key-index -1] [--max-calls 60]
"""

from __future__ import annotations

import argparse
import os
import re
import time
import uuid
from datetime import date
from pathlib import Path

import httpx
import orjson
from dotenv import load_dotenv

URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"
PAD = "The patient was given aspirin for the headache. " * 600  # ~6K prompt tokens
TPD = re.compile(r"tokens per day \(TPD\): Limit (\d+), Used (\d+), Requested (\d+)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--key-index", type=int, default=-1)
    parser.add_argument("--max-calls", type=int, default=60)
    parser.add_argument("--out", type=Path, default=Path(f"runs/ratelimit_{date.today():%Y_%m_%d}"))
    args = parser.parse_args()

    load_dotenv()
    keys = [k.strip() for k in os.environ.get("GROQ_API_KEY", "").split(",") if k.strip()]
    if not keys:
        raise SystemExit("GROQ_API_KEY is not set")
    headers = {"Authorization": f"Bearer {keys[args.key_index]}", "Content-Type": "application/json"}
    calls: list[dict[str, object]] = []
    limit_hit: dict[str, object] | None = None
    started = time.time()
    with httpx.Client(timeout=120) as client:
        while len(calls) < args.max_calls:
            # A fresh prefix per call: Groq caches a repeated prompt prefix, and cached
            # tokens do not count toward its rate limits.
            body = {
                "model": MODEL,
                "messages": [{"role": "user", "content": f"[{uuid.uuid4()}]\n{PAD}\nReply with OK."}],
                "max_completion_tokens": 64,
                "reasoning_effort": "low",
            }
            r = client.post(URL, json=body, headers=headers)
            if r.status_code == 200:
                usage = r.json()["usage"]
                calls.append(
                    {
                        "t_s": round(time.time() - started, 1),
                        "prompt_tokens": usage["prompt_tokens"],
                        "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
                        "completion_tokens": usage["completion_tokens"],
                        "x-ratelimit-limit-requests": r.headers.get("x-ratelimit-limit-requests"),
                        "x-ratelimit-limit-tokens": r.headers.get("x-ratelimit-limit-tokens"),
                    }
                )
                print(f"call {len(calls)}: {usage['total_tokens']} tokens", flush=True)
                continue
            message = str(r.json().get("error", {}).get("message", "")) if r.status_code == 429 else r.text
            message = re.sub(r"org_\w+", "org_REDACTED", message)
            if (m := TPD.search(message)) is not None:
                limit_hit = {
                    "limit": int(m[1]),
                    "used": int(m[2]),
                    "requested": int(m[3]),
                    "message": message,
                }
                break
            if r.status_code != 429:
                raise SystemExit(f"HTTP {r.status_code}: {message[:300]}")
            wait = float(r.headers.get("retry-after", "10"))
            print(f"429 (not daily), waiting {wait:.0f}s: {message[:120]}", flush=True)
            time.sleep(wait + 1)

    report = {
        "metric": "groq_daily_limit.v1",
        "model": MODEL,
        "date": f"{date.today():%Y-%m-%d}",
        "key_index": args.key_index,
        "n_calls_ok": len(calls),
        "tokens_sent_ok": sum(int(c["prompt_tokens"]) + int(c["completion_tokens"]) for c in calls),  # type: ignore[call-overload]
        "elapsed_s": round(time.time() - started, 1),
        "daily_limit_429": limit_hit,
        "calls": calls,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "ratelimit.json").write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"daily limit: {limit_hit and limit_hit['limit']}; wrote {args.out / 'ratelimit.json'}")


if __name__ == "__main__":
    main()
