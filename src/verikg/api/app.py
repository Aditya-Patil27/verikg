"""FastAPI service for the dashboard (FR-10). Read-only, local, unauthenticated.

FR-10.4: a convenience layer. The CLI is authoritative and nothing here is on
an experimental path: no endpoint starts a run or writes a file.
``POST /api/check`` runs the local judges on a user's own sentence. With
``qa_small`` set, the live question-answering routes of ``verikg.qa.api`` are
added; those are the only routes that call a model API.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from verikg.api.live import CHECKPOINT, LiveChecker
from verikg.api.store import NotFoundError, Store, reasons

STATIC_DIR = Path("frontend/out")
#: `next dev` origins. The built UI is same-origin and needs no CORS.
DEV_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]


class CheckRequest(BaseModel):
    premise: str = Field(min_length=1, max_length=4000, description="The evidence sentence(s).")
    subject: str = Field(min_length=1, max_length=200)
    subject_type: str | None = Field(default=None, max_length=40)
    predicate: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z_ ]+$")
    object: str = Field(min_length=1, max_length=200)
    object_type: str | None = Field(default=None, max_length=40)


def create_app(
    *,
    runs_root: Path = Path("runs"),
    data_root: Path = Path("data/biored"),
    detector_root: Path = Path("data/detector"),
    detector_out: Path = Path("data/detector_out"),
    static_dir: Path | None = STATIC_DIR,
    checker: LiveChecker | None = None,
    qa_small: str | None = None,
) -> FastAPI:
    store = Store(
        runs_root=runs_root, data_root=data_root, detector_root=detector_root, detector_out=detector_out
    )
    app = FastAPI(title="VeriKG", version="1", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(
        CORSMiddleware, allow_origins=DEV_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"]
    )

    @app.middleware("http")
    async def headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def found(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "runs": len(store.run_ids())}

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        return store.overview()

    @app.get("/api/reasons")
    def reason_codes() -> list[dict[str, Any]]:
        return reasons()

    @app.get("/api/runs")
    def runs() -> list[dict[str, Any]]:
        return store.runs()

    @app.get("/api/runs/{run_id}")
    def run(run_id: str) -> dict[str, Any]:
        return found(lambda: store.run(run_id))  # type: ignore[no-any-return]

    @app.get("/api/runs/{run_id}/passages")
    def passages(run_id: str) -> dict[str, Any]:
        return found(lambda: store.passages(run_id))  # type: ignore[no-any-return]

    @app.get("/api/runs/{run_id}/passages/{passage_id}")
    def passage(run_id: str, passage_id: str) -> dict[str, Any]:
        return found(lambda: store.passage(run_id, passage_id))  # type: ignore[no-any-return]

    @app.get("/api/runs/{run_id}/graph")
    def graph(run_id: str, passage: str | None = Query(default=None, max_length=80)) -> dict[str, Any]:
        return found(lambda: store.graph(run_id, passage))  # type: ignore[no-any-return]

    @app.get("/api/compare")
    def compare(a: str = Query(max_length=40), b: str = Query(max_length=40)) -> dict[str, Any]:
        return found(lambda: store.compare(a, b))  # type: ignore[no-any-return]

    @app.get("/api/detector")
    def detector() -> dict[str, Any]:
        return store.detector()

    def live() -> LiveChecker:
        nonlocal checker
        if checker is None:
            headline = store.detector_headline() or {}
            threshold = (headline.get("pubmedbert") or {}).get("threshold")
            checker = LiveChecker(checkpoint=detector_out / "models" / CHECKPOINT.name, threshold=threshold)
        return checker

    @app.get("/api/schema")
    def schema() -> dict[str, Any]:
        return live().schema()

    @app.get("/api/check/status")
    def check_status() -> dict[str, Any]:
        ok, why = live().detector_status()
        return {"detector_available": ok, "reason": why, "threshold": live().threshold}

    @app.post("/api/check")
    def check(body: CheckRequest) -> dict[str, Any]:
        return live().check(
            premise=body.premise,
            subject=body.subject,
            subject_type=body.subject_type,
            predicate=body.predicate.strip().replace(" ", "_"),
            obj=body.object,
            object_type=body.object_type,
        )

    if qa_small is not None:
        from verikg.qa.api import mount_qa

        mount_qa(app, runs_root=runs_root, small=qa_small)

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")
    return app
