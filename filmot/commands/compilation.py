"""Quote discovery, editable clip plans, and resumable video compilation."""

from __future__ import annotations

import json
import math
import shlex
from pathlib import Path
from typing import Optional

import click
from click.core import ParameterSource
from rich.markup import escape
from rich.table import Table

from ..api import FilmotClient
from ..cli_support import (
    console, emit_raw_result, prepare_raw_result, stderr_console,
    whole_word_summary,
)
from ..compilation import build_plan, exact_query, load_plan, save_plan
from ..compilation_media import check_dependencies, render_plan
from ..schemas import CommandResult, ErrorDetail, ResultStatus
from ..session_context import continuation_argv_prefix, session_option


def _resume_output(plan_path: Path) -> Path:
    name = plan_path.name
    stem = name[:-10] if name.endswith(".plan.json") else plan_path.stem
    return plan_path.with_name(stem + ".mp4")


def _search_file(path: Path) -> dict:
    # Saved raw searches can be large, but must not consume unbounded memory.
    if not path.is_file():
        raise ValueError("Saved search must be a regular JSON file.")
    with path.open("rb") as stream:
        content = stream.read(32 * 1024 * 1024 + 1)
    if len(content) > 32 * 1024 * 1024:
        raise ValueError("Saved search exceeds the 32 MiB limit.")
    response = json.loads(content)
    if not isinstance(response, dict):
        raise ValueError("Saved search must be a JSON object from filmot search --raw.")
    metadata = response.get("_filmot", response)
    if isinstance(metadata, dict) and metadata.get("command") not in (None, "search", "search-all", "export"):
        raise ValueError("Saved input must be a subtitle search response, not another command's result.")
    if isinstance(metadata, dict) and metadata.get("status") in {"failed", "interrupted"}:
        raise ValueError("Saved search failed or was interrupted; use a successful search artifact.")
    # Canonical envelopes are accepted alongside the CLI's flattened raw shape.
    if response.get("schema") == "filmot.result/v1":
        data = response.get("data")
        if not isinstance(data, dict):
            raise ValueError("Saved search envelope data must be a JSON object.")
        response = dict(data)
        if metadata.get("status") == "partial":
            response["partial"] = True
    elif isinstance(metadata, dict) and metadata.get("status") == "partial":
        response = dict(response, partial=True)
    if not isinstance(response.get("result", response.get("videos")), list):
        raise ValueError("Saved search must contain a result or videos array.")
    return response


def _check_parent(path: Path) -> None:
    for parent in path.parents:
        if parent.exists() and not parent.is_dir():
            raise ValueError("Output parent is not a directory: {}".format(parent))


def _show_plan(plan: dict) -> None:
    table = Table(title="Compilation clip plan")
    table.add_column("#", justify="right")
    table.add_column("Source")
    table.add_column("Start → end (seconds)", justify="right")
    table.add_column("Matches", justify="right")
    for index, clip in enumerate(plan["clips"], 1):
        title = clip.get("title") or clip["video_id"]
        table.add_row(
            str(index), escape(title),
            "{:.3f} → {:.3f}".format(clip["start_seconds"], clip["end_seconds"]),
            str(len(clip["matches"])),
        )
    console.print(table)


def _emit(outcome: CommandResult, *, raw: bool) -> None:
    from ..ledger import log_result

    outcome = prepare_raw_result(outcome)
    # Keep saved session events compact; the plan and sources sidecar retain
    # detailed provenance. Human and JSON output share this outcome.
    summary = {key: value for key, value in outcome.data.items() if key != "plan"}
    log_result("compile", outcome, data=summary)
    if raw:
        emit_raw_result(outcome, indent=2)
        return
    data = outcome.data
    if data.get("plan") is not None and data.get("dry_run"):
        _show_plan(data["plan"])
    if data.get("plan_file"):
        console.print("Plan: " + escape(data["plan_file"]))
    if data.get("output"):
        console.print("Video: " + escape(data["output"]))
    if data.get("sources_file"):
        console.print("Sources: " + escape(data["sources_file"]))
    console.print("Status: " + outcome.status_value)
    if "rendered_clips" in data:
        console.print("Clips: {} rendered, {} failed".format(
            data["rendered_clips"], data.get("failed_clips", 0),
        ))
    for warning in outcome.warnings:
        console.print("[yellow]" + escape(warning) + "[/yellow]")
    for error in outcome.errors:
        stderr_console.print("[red]" + escape(error.message) + "[/red]")
    if data.get("resume_argv"):
        # Bash-style examples match the public guide; JSON argv is portable.
        console.print("Resume (Bash): " + shlex.join(data["resume_argv"]),
                      markup=False, soft_wrap=True)
    if not outcome.ok:
        raise click.exceptions.Exit(1)


@click.command("compile")
@click.argument("quote", required=False)
@click.option("--before", default=60.0, type=click.FloatRange(0, 3600), show_default=True,
              help="Seconds before each subtitle match.")
@click.option("--after", default=60.0, type=click.FloatRange(0, 3600), show_default=True,
              help="Seconds after the available match end (or start if unknown).")
@click.option("--max-clips", default=20, type=click.IntRange(1, 200), show_default=True,
              help="Maximum clips after merging overlapping windows per video.")
@click.option("--pages", default=1, type=click.IntRange(1, 50), show_default=True,
              help="Maximum Filmot search pages; up to 50 videos per page.")
@click.option("--lang", "-l", default=None, help="Subtitle language code.")
@click.option("--manual-subs", is_flag=True, help="Search manual rather than automatic subtitles.")
@click.option("--output", "-o", type=click.Path(path_type=Path, dir_okay=False),
              help="MP4 output (default: compilation.mp4; resume derives name from plan).")
@click.option("--plan", "plan_path", type=click.Path(path_type=Path, dir_okay=False),
              help="New clip-plan JSON path (default: OUTPUT stem + .plan.json).")
@click.option("--dry-run", is_flag=True,
              help="Search/save or preview a plan without downloading/rendering. Live search uses credits.")
@click.option("--from-search", type=click.Path(path_type=Path, exists=True, dir_okay=False),
              help="Use saved raw search JSON instead of calling Filmot; QUOTE is required.")
@click.option("--resume", type=click.Path(path_type=Path, exists=True, dir_okay=False),
              help="Render an existing editable plan without repeating the search.")
@click.option("--raw", is_flag=True, help="Emit one versioned JSON outcome.")
@session_option
def compile_video(quote: Optional[str], before: float, after: float, max_clips: int,
                  pages: int, lang: Optional[str], manual_subs: bool,
                  output: Optional[Path], plan_path: Optional[Path], dry_run: bool,
                  from_search: Optional[Path], resume: Optional[Path], raw: bool):
    """Find an exact QUOTE and assemble surrounding footage into an MP4.

    The quote is automatically enclosed in Filmot phrase syntax. Search results
    reflect the indexed subtitles and page budget, not all of YouTube. Use
    --dry-run to inspect the saved clip list before downloading full videos.

    Examples:

        filmot compile "one more thing" --before 60 --after 60 --dry-run

        filmot compile --resume compilation.plan.json
    """
    data = {"dry_run": dry_run, "output": None, "sources_file": None}
    plan = None
    stage = "validate"
    try:
        ctx = click.get_current_context()
        if not math.isfinite(before) or not math.isfinite(after):
            raise ValueError("--before and --after must be finite numbers.")
        if resume:
            conflicts = [
                name for name in ("before", "after", "max_clips", "pages", "lang", "manual_subs")
                if ctx.get_parameter_source(name) != ParameterSource.DEFAULT
            ]
            if quote is not None or from_search is not None or plan_path is not None or conflicts:
                raise ValueError("--resume cannot be combined with QUOTE, --from-search, --plan, "
                                 "or search/timing options. Edit the saved plan to change clips.")
            plan_path = resume.resolve()
            plan = load_plan(plan_path)
            output = output if output is not None else _resume_output(plan_path)
        else:
            if quote is None:
                raise ValueError("Provide a QUOTE or --resume PLAN.json.")
            if from_search and any(ctx.get_parameter_source(name) != ParameterSource.DEFAULT
                                   for name in ("pages", "lang", "manual_subs")):
                raise ValueError("--from-search uses the saved search scope; --pages, --lang, "
                                 "and --manual-subs cannot refilter it.")
            api_query = exact_query(quote)
            output = output if output is not None else Path("compilation.mp4")
            plan_path = (plan_path or output.with_suffix(".plan.json")).resolve()
            if plan_path.exists():
                raise ValueError("Plan already exists: {}. Use --resume or a different --plan path.".format(plan_path))
            if from_search is not None and plan_path == from_search.resolve():
                raise ValueError("Plan path must differ from the saved search input.")
        output = output.resolve()
        _check_parent(output)
        _check_parent(plan_path)
        if output.suffix.lower() != ".mp4":
            raise ValueError("--output must have the .mp4 extension.")
        reserved_paths = {output, output.with_suffix(".sources.json")}
        work_dir = output.with_suffix(".filmot-work")
        if plan_path in reserved_paths or work_dir == plan_path or work_dir in plan_path.parents:
            raise ValueError("Plan path must be separate from output, sources, and the media work directory.")
        if from_search and from_search.resolve() in reserved_paths:
            raise ValueError("Output paths must differ from the saved search input.")
        if not resume and any(path.exists() for path in reserved_paths):
            raise ValueError("Output or sources file already exists. Use --resume with its plan, "
                             "or choose a new --output path.")
        continuation = [*continuation_argv_prefix("compile"), "--resume", str(plan_path),
                        "--output", str(output)]
        data["planned_output"] = str(output)
        if resume:
            data.update(plan_file=str(plan_path), resume_argv=continuation)
        if plan is None:
            stage = "search"
            if from_search:
                response = _search_file(from_search)
                recorded_query = response.get("effective_query", response.get("query"))
                if recorded_query is not None and (
                    not isinstance(recorded_query, str)
                    or " ".join(recorded_query.split()).casefold() != " ".join(api_query.split()).casefold()
                ):
                    raise ValueError("Saved search query does not match this exact phrase. "
                                     "Export a matching quoted phrase search or use its existing clip plan.")
            else:
                if not dry_run:
                    stage = "dependencies"
                    check_dependencies(needs_download=True)
                stage = "search"
                client = FilmotClient()
                response = client.search_subtitles_all(
                    api_query, max_pages=pages, lang=lang,
                    search_manual_subs=int(manual_subs), hit_format=0,
                )
            stage = "plan"
            scope = {"api_query": api_query, "source": "file" if from_search else "filmot"}
            if not from_search:
                scope.update(pages_requested=pages, lang=lang, manual_subs=manual_subs)
            elif isinstance(response.get("effective_filters"), dict):
                scope.update({key: response["effective_filters"][key]
                              for key in ("lang", "manual_subs") if key in response["effective_filters"]})
            plan = build_plan(response, quote, before=before, after=after, max_clips=max_clips,
                              search_scope=scope)
            if from_search and recorded_query is None:
                plan["warnings"].append("Saved search has no recorded query; matches are used as supplied.")
            save_plan(plan, plan_path, overwrite=False)
            data.update(plan_file=str(plan_path), resume_argv=continuation)
        data["plan"] = plan
        data["total_clips"] = len(plan["clips"])
        warnings = list(plan.get("warnings", []))
        partial = bool(plan.get("search_scope", {}).get("partial"))
        if not plan["clips"]:
            status = ResultStatus.PARTIAL if partial else ResultStatus.EMPTY
            warnings.append("No usable timed matches; no video was created.")
            outcome = CommandResult("compile", status, data, warnings=warnings)
        elif dry_run:
            status = ResultStatus.PARTIAL if partial else ResultStatus.COMPLETED
            outcome = CommandResult("compile", status, data, warnings=warnings)
        else:
            stage = "render"

            def progress(message):
                if not raw:
                    stderr_console.print(escape(str(message)))

            rendered = render_plan(plan, output, progress=progress)
            data.update(rendered)
            status = ResultStatus(rendered["status"])
            if partial and status == ResultStatus.COMPLETED:
                status = ResultStatus.PARTIAL
            errors = [ErrorDetail("MediaError", whole_word_summary(error.get("message", "Media failure"), 500),
                                  stage="render", details={"clip_id": error.get("clip_id")})
                      for error in rendered.get("errors", [])]
            outcome = CommandResult("compile", status, data, errors=errors, warnings=warnings)
    except (KeyboardInterrupt, click.Abort):
        outcome = CommandResult("compile", ResultStatus.INTERRUPTED, data,
                                errors=[ErrorDetail("Interrupted", "Compilation interrupted. Resume the saved plan.", stage=stage)])
    except Exception as error:
        outcome = CommandResult.failed("compile", data,
                                       ErrorDetail(type(error).__name__, whole_word_summary(error, 500), stage=stage))
    _emit(outcome, raw=raw)
