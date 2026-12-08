"""VeriKG command line entrypoint.

Every experimental path goes through here so that every run produces a
`run_id`, a `config_hash`, and a `runs/<run_id>/results.json`. Nothing is ever
launched from an ad-hoc script or a notebook (§12.3).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import orjson
import typer

from verikg.common.jsonl import validate_file
from verikg.common.schemas import TABLES

app = typer.Typer(add_completion=False, help="VeriKG — verification-in-the-loop KG construction.")

#: Exit codes. Separated so CI can tell "your file is bad" (1) from "you invoked
#: me wrong" (2) — a Makefile target that treats those the same hides typos.
_EXIT_INVALID_ROWS = 1
_EXIT_USAGE = 2
#: Not a failure: today's free-tier quota is spent. Re-launch tomorrow (D-04).
_EXIT_DAILY_LIMIT = 3
#: The provider kept failing after its own retries (e.g. a rate limit that would
#: not lift). Answers received before that are cached; re-running replays them.
_EXIT_PROVIDER = 4

#: Module-level singleton: a Typer call in a default with a mutable annotation
#: trips ruff's B008. Hoisting it is the fix bugbear itself recommends.
_OVERRIDES = typer.Argument(None, help="Hydra-style overrides, e.g. run.split=dev")
_RUN_DIRS = typer.Argument(..., help="Run directories, e.g. runs/run_*")


@app.command()
def run(
    config: str = typer.Option(
        ..., "--config", help="Path to a config under configs/, e.g. configs/baselines/B0.yaml"
    ),
    overrides: list[str] = _OVERRIDES,
    data_root: str = typer.Option(
        "data/biored", "--data", help="Directory with passages.jsonl and splits.json."
    ),
    runs_root: str = typer.Option("runs", "--runs", help="Where runs/<run_id>/ and the response cache live."),
) -> None:
    """Execute one pipeline run and print its results.json."""
    # Imported here so `verikg validate` does not pay Hydra's import time.
    from verikg.common.providers.gemini import GeminiError
    from verikg.common.providers.openai_compat import OpenAICompatError
    from verikg.common.ratelimit import DailyLimitReached
    from verikg.pipeline import compose_config, run_pipeline

    try:
        cfg = compose_config(config, overrides or [])
        results = run_pipeline(
            cfg, runs_root=Path(runs_root), data_root=Path(data_root), now=lambda: datetime.now(UTC)
        )
    except (ValueError, FileNotFoundError, NotImplementedError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(_EXIT_USAGE) from exc
    except DailyLimitReached as exc:
        # Everything already answered is in the response cache, so a re-launch
        # tomorrow replays it for free (D-04). results.json was not written.
        typer.echo(f"stopped: {exc}", err=True)
        raise typer.Exit(_EXIT_DAILY_LIMIT) from exc
    except (GeminiError, OpenAICompatError) as exc:
        # The run directory is left without results.json, i.e. incomplete. Every
        # answer received so far is in the response cache, so re-running the same
        # command starts a fresh run that replays them without spending quota.
        typer.echo(f"provider error: {exc}", err=True)
        typer.echo("answers received so far are cached; re-run the same command to continue.", err=True)
        raise typer.Exit(_EXIT_PROVIDER) from exc
    typer.echo(orjson.dumps(results, option=orjson.OPT_INDENT_2).decode("utf-8"))


@app.command()
def validate(
    table: str = typer.Argument(
        ..., help="documents | passages | candidates | verdicts | graph_edges | gold"
    ),
    path: str = typer.Argument(..., help="Path to a JSONL file."),
) -> None:
    """Validate a JSONL file against its schema, reporting every bad line."""
    if table not in TABLES:
        typer.echo(f"unknown table {table!r}; known tables: {', '.join(sorted(TABLES))}", err=True)
        raise typer.Exit(_EXIT_USAGE)

    target = Path(path)
    if not target.is_file():
        typer.echo(f"no such file: {target}", err=True)
        raise typer.Exit(_EXIT_USAGE)

    issues = validate_file(target, table=table)
    # Print every issue, not the first: on a 40,000-line table the useful signal
    # is whether one writer is broken or one row is, and you only see that from
    # the whole list.
    for issue in issues:
        typer.echo(f"{target}:{issue.line}: [{issue.table}] {issue.message}", err=True)

    if issues:
        typer.echo(f"{len(issues)} invalid row(s) in {target}", err=True)
        raise typer.Exit(_EXIT_INVALID_ROWS)

    with target.open("r", encoding="utf-8", newline="\n") as fh:
        rows = sum(1 for line in fh if line.strip())
    typer.echo(f"OK: {rows} row(s) in {target} are valid {table}")


@app.command("eval")
def eval_run(
    run_dir: str = typer.Argument(..., help="A run directory, e.g. runs/run_2026_09_13_4aef04"),
    data_root: str = typer.Option(
        "data/biored", "--data", help="Directory with splits.json and reference_relations.jsonl."
    ),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing eval_pair_match.json."),
) -> None:
    """Score a run with the entity-pair match metric; write RUN_DIR/eval_pair_match.json."""
    from verikg.eval.pair_match import OUTPUT_FILENAME, format_summary, score_run, write_report

    target = Path(run_dir)
    if (target / OUTPUT_FILENAME).exists() and not force:
        typer.echo(f"error: {target / OUTPUT_FILENAME} already exists; pass --force to overwrite", err=True)
        raise typer.Exit(_EXIT_USAGE)
    try:
        report = score_run(target, Path(data_root))
        path = write_report(target, report, force=force)
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(_EXIT_USAGE) from exc
    typer.echo(format_summary(report))
    typer.echo(f"\nwrote {path}")


@app.command("review-gold")
def review_gold(
    run_dirs: list[str] = _RUN_DIRS,
    data_root: str = typer.Option(
        "data/biored", "--data", help="Directory with splits.json and reference_relations.jsonl."
    ),
) -> None:
    """Write RUN_DIR/review_gold.json (per-triple gold flags) for the dashboard. Test runs are skipped."""
    from verikg.eval.review import review_run, write_review

    failed = 0
    for run_dir in run_dirs:
        target = Path(run_dir)
        if not (target / "config.json").is_file():
            continue
        try:
            path = write_review(target, review_run(target, Path(data_root)))
        except (ValueError, FileNotFoundError) as exc:
            if "held out" in str(exc):
                typer.echo(f"skip  {target.name}: held-out split (ADR-007)")
                continue
            typer.echo(f"error {target.name}: {exc}", err=True)
            failed += 1
            continue
        typer.echo(f"wrote {path}")
    if failed:
        raise typer.Exit(_EXIT_USAGE)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind address. Keep it local: there is no auth."),
    port: int = typer.Option(8000, "--port"),
    runs_root: str = typer.Option("runs", "--runs"),
    data_root: str = typer.Option("data/biored", "--data"),
    qa: str = typer.Option(
        "qwen4b", "--qa", help="Small model for the live /ask page: qwen4b | oss20b | off."
    ),
) -> None:
    """Serve the dashboard API, the built UI, and the live /ask page. Needs `uv sync --extra api`."""
    try:
        import uvicorn

        from verikg.api.app import create_app
    except ImportError as exc:
        typer.echo(f"error: {exc}. Install the extra: uv sync --extra api", err=True)
        raise typer.Exit(_EXIT_USAGE) from exc
    qa_small = None if qa == "off" else qa
    app_ = create_app(runs_root=Path(runs_root), data_root=Path(data_root), qa_small=qa_small)
    uvicorn.run(app_, host=host, port=port)


if __name__ == "__main__":
    app()
