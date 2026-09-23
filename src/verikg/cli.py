"""VeriKG command line entrypoint.

Every experimental path goes through here so that every run produces a
`run_id`, a `config_hash`, and a `runs/<run_id>/results.json`. Nothing is ever
launched from an ad-hoc script or a notebook (§12.3).
"""

from __future__ import annotations

import typer

app = typer.Typer(add_completion=False, help="VeriKG — verification-in-the-loop KG construction.")


@app.command()
def run(
    config: str = typer.Option(..., "--config", help="Path to a composed Hydra config."),
    overrides: list[str] = typer.Argument(None, help="Hydra-style overrides, e.g. run.split=dev"),
) -> None:
    """Execute one pipeline run. STUB — implemented in Phase P1."""
    raise NotImplementedError(
        "Pipeline not implemented yet. Owner: Pipeline & Agent Lead, Phase P1 (Week 3). "
        f"Config: {config}, overrides: {overrides or []}"
    )


@app.command()
def validate(
    table: str = typer.Argument(..., help="documents | passages | candidates | verdicts | graph_edges | gold"),
    path: str = typer.Argument(..., help="Path to a JSONL file."),
) -> None:
    """Validate a JSONL file against its schema. STUB — implemented in Phase P0."""
    raise NotImplementedError(f"Not implemented. Would validate {path} against {table}.")


@app.command()
def ui(
    host: str = typer.Option("127.0.0.1", "--host", help="Host interface to bind to."),
    port: int = typer.Option(8000, "--port", help="Port to serve the UI on."),
    open_browser: bool = typer.Option(True, "--open/--no-open", help="Open browser on launch."),
) -> None:
    """Launch the VeriKG platform dashboard, review queue, and graph browser."""
    import threading
    import webbrowser
    import uvicorn

    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(f"http://{host}:{port}")).start()

    typer.echo(f"Starting VeriKG platform on http://{host}:{port} ...")
    uvicorn.run("verikg.api.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    app()
