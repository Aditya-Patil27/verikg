"""FastAPI application for VeriKG platform, review queue, and KG browser."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from verikg.api.routes import graph, pipeline, review, verify

app = FastAPI(
    title="VeriKG Platform & Review Workbench",
    description="REST API service for human review queue, KG browser with provenance, and schema verification.",
    version="0.1.0",
)

# Enable CORS for local dev / cross-origin requests
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routers
app.include_router(review.router)
app.include_router(graph.router)
app.include_router(verify.router)
app.include_router(pipeline.router)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    """Basic health check endpoint."""
    return {"status": "ok", "service": "verikg-api", "version": "0.1.0"}


# Mount frontend static files
frontend_dir = Path("frontend")
if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
