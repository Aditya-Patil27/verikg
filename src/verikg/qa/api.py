"""Routes for the live demo: ask a question, ingest an abstract, see what the cache did.

Built lazily on the first request (the embedder and judges take a few seconds to
load). Local and unauthenticated like the rest of the dashboard API; unlike it,
these routes call model APIs, under the cost cap in :func:`make_clients`.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from verikg.qa.semcache import Mode

PAGE = Path(__file__).with_name("ask.html")


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class IngestRequest(BaseModel):
    text: str = Field(min_length=40, max_length=6000)


def mount_qa(app: FastAPI, *, runs_root: Path, small: str = "qwen4b", repo_root: Path | None = None) -> None:
    state: dict[str, Any] = {}
    lock = threading.Lock()

    def ready() -> dict[str, Any]:
        with lock:
            if not state:
                from verikg.pipeline import REPO_ROOT
                from verikg.qa.build import (
                    HAIKU,
                    SMALL_MODELS,
                    SONNET,
                    make_clients,
                    make_extractor,
                    make_service,
                    research_grade_runs,
                    seed_index,
                )

                root = repo_root or REPO_ROOT
                model = SMALL_MODELS[small]
                clients = make_clients({model.provider, "anthropic"}, runs_root)
                index = seed_index(research_grade_runs(runs_root))
                state["clients"] = clients
                state["service"] = make_service(
                    small=model, fallback=HAIKU, clients=clients, index=index, mode=Mode.NLI, tau=0.85
                )
                # Load the local model and the embedder now, not on the audience's first question.
                state["service"].parser.parse("Does aspirin increase TNF?")
                state["service"].embedder.embed(["warm up"])
                if state["service"].cache.equiv is not None:
                    state["service"].cache.equiv("warm up", ["warm up"])
                state["extractors"] = [
                    make_extractor(model, clients.by_provider[model.provider], repo_root=root),
                    make_extractor(SONNET, clients.by_provider["anthropic"], repo_root=root),
                ]
            return state

    @app.get("/ask", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(PAGE, media_type="text/html")

    @app.post("/api/ask")
    def ask(body: AskRequest) -> dict[str, Any]:
        return ready()["service"].ask(body.question)  # type: ignore[no-any-return]

    @app.post("/api/ingest")
    def ingest_abstract(body: IngestRequest) -> dict[str, Any]:
        from verikg.qa.service import ingest

        st = ready()
        try:
            return ingest(body.text, st["service"].index, st["extractors"])
        except RuntimeError as exc:  # cost cap, rate limit, provider failure
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/qa/stats")
    def stats() -> dict[str, Any]:
        st = ready()
        svc = st["service"]
        log = svc.log
        hits = [r for r in log if r["cached"]]
        return {
            "facts": len(svc.index),
            "entities": len(svc.index.by_entity),
            "cache_entries": len(svc.cache.entries),
            "questions": len(log),
            "cache_hits": len(hits),
            "mean_ms_hit": sum(r["ms"] for r in hits) / len(hits) if hits else None,
            "mean_ms_miss": (
                sum(r["ms"] for r in log if not r["cached"]) / (len(log) - len(hits))
                if len(log) > len(hits)
                else None
            ),
            "cost": st["clients"].meter.snapshot(),
            "small_model": small,
        }
