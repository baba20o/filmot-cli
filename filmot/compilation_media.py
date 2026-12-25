"""Resumable, local-first media rendering for quote compilation plans.

The planner owns editorial intent. This module owns downloaded source files,
content-checked normalized clips, and an atomic MP4 plus source timeline.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import importlib.util
import json
import math
import os
import re
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable, Optional

from .redaction import redact_sensitive_text


PROFILE = {"width": 1280, "height": 720, "fps": 30, "video": "h264", "audio": "aac", "revision": 1}
DOWNLOAD_TIMEOUT = 3600
RENDER_TIMEOUT = 3600
MIN_YTDLP_VERSION = (2025, 11, 12)
_WAIT_SLICE = 0.2
_FINAL_DURATION_TOLERANCE = 0.3


class MediaError(ValueError):
    """An actionable download, media, or output-ownership failure."""


def _safe_error(value: object) -> str:
    secrets = [value for key, value in os.environ.items()
               if value and any(marker in key.upper() for marker in ("API_KEY", "TOKEN", "SECRET", "PASSWORD", "PROXY_USERNAME"))]
    return redact_sensitive_text(value, secrets)[-2000:]


def _terminate(process: subprocess.Popen) -> None:
    """Stop child helpers as well as yt-dlp/FFmpeg itself on interruption."""
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:  # taskkill also terminates yt-dlp's child FFmpeg on Windows.
            result = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=10, check=False)
            if result.returncode:
                process.kill()
    except (OSError, subprocess.SubprocessError):
        process.kill()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


@contextmanager
def _interrupt_signals():
    """Let normal TERM/HUP unwind locks and terminate supervised child groups.

    Python only permits signal changes in its main thread. SIGKILL and a hard
    host shutdown cannot run cleanup; the persisted lock remains the recovery
    signal for those cases.
    """
    previous = {}
    if threading.current_thread() is threading.main_thread():
        def interrupt(signum, _frame):
            raise KeyboardInterrupt("Media operation interrupted by signal {}".format(signum))
        for name in ("SIGTERM", "SIGHUP"):
            signum = getattr(signal, name, None)
            if signum is not None:
                previous[signum] = signal.getsignal(signum)
                signal.signal(signum, interrupt)
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def _wait(process: subprocess.Popen, timeout: float) -> None:
    """Short waits let Python handle Ctrl-C promptly on Windows too."""
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(process.args, timeout)
        try:
            process.wait(timeout=min(_WAIT_SLICE, remaining))
            return
        except subprocess.TimeoutExpired:
            continue


def _run(argv: list[str], *, timeout: float = RENDER_TIMEOUT) -> str:
    """Run without a shell or unbounded in-memory tool logs."""
    if not math.isfinite(timeout) or timeout <= 0:
        raise MediaError("Media subprocess timeout must be finite and positive")
    with _interrupt_signals(), tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        kwargs = {"start_new_session": True} if os.name == "posix" else {
            "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP,
        }
        try:
            process = subprocess.Popen(argv, stdin=subprocess.DEVNULL,
                                       stdout=stdout, stderr=stderr, **kwargs)
        except OSError as error:
            raise MediaError(_safe_error(error)) from error
        try:
            _wait(process, timeout)
        except BaseException as error:
            _terminate(process)
            if isinstance(error, subprocess.TimeoutExpired):
                raise MediaError("{} exceeded its {} second deadline".format(Path(argv[0]).name, timeout)) from error
            raise
        if process.returncode:
            stderr.seek(0, os.SEEK_END)
            size = stderr.tell()
            stderr.seek(max(0, size - 6000))
            detail = stderr.read().decode("utf-8", "replace").strip()
            raise MediaError(_safe_error("{} failed: {}".format(Path(argv[0]).name, detail or "exit {}".format(process.returncode))))
        stdout.seek(0)
        data = stdout.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise MediaError("Media tool returned an oversized response")
        return data.decode("utf-8", "replace")


def _ytdlp_command() -> list[str]:
    executable = shutil.which("yt-dlp")
    if executable:
        return [executable]
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    raise MediaError("Install the media extra (python -m pip install -e '.[media]') or put a current yt-dlp executable on PATH")


def _js_runtime() -> str:
    for executable, runtime in (("deno", "deno"), ("node", "node"), ("bun", "bun"), ("qjs", "quickjs")):
        path = shutil.which(executable)
        if path:
            return runtime + ":" + path
    raise MediaError("YouTube downloads need a JavaScript runtime supported by yt-dlp; install Deno and put it on PATH")


def _check_download_dependencies() -> None:
    command = _ytdlp_command()
    version = _run(command + ["--ignore-config", "--version"], timeout=15).strip()
    match = re.fullmatch(r"(\d{4})\.(\d{1,2})\.(\d{1,2})(?:[.+-][A-Za-z0-9._+-]+)?", version)
    if not match or tuple(map(int, match.groups())) < MIN_YTDLP_VERSION:
        raise MediaError("yt-dlp 2025.11.12 or newer is required; found {}. Upgrade the media extra or standalone yt-dlp before searching.".format(_safe_error(version or "an unknown version")))
    _js_runtime()


def check_dependencies(*, needs_download: bool = True) -> None:
    """Check working tools/encoders without contacting media or API services."""
    missing = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]
    if missing:
        raise MediaError("Install the FFmpeg binaries and put {} on PATH".format(" and ".join(missing)))
    listing = _run(["ffmpeg", "-hide_banner", "-encoders"], timeout=15)
    encoders = {fields[1] for line in listing.splitlines() if len(fields := line.split()) >= 2}
    missing_encoders = {"libx264", "aac"} - encoders
    if missing_encoders:
        raise MediaError("FFmpeg must include libx264 and AAC encoders; missing: {}".format(", ".join(sorted(missing_encoders))))
    _run(["ffprobe", "-version"], timeout=15)
    if needs_download:
        _check_download_dependencies()


def _digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise MediaError("Expected a regular media file: {}".format(path))
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _key(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: dict) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=".filmot-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _directory(path: Path) -> None:
    if path.is_symlink():
        raise MediaError("Compilation work directories cannot be symlinks: {}".format(path))
    path.mkdir(parents=True, exist_ok=True)


@contextmanager
def _lock(work: Path):
    lock = work / "render.lock"
    try:
        descriptor = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise MediaError("Compilation is locked at {}. If a prior process was forcibly stopped, remove this lock only after confirming no render is running.".format(lock)) from error
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
        yield
    finally:
        lock.unlink(missing_ok=True)


def _probe(path: Path) -> dict:
    data = _run(["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-show_entries",
                 "format=duration:stream=codec_type,codec_name,width,height,pix_fmt,sample_rate,channels,r_frame_rate",
                 "-of", "json", str(path)], timeout=30)
    try:
        info = json.loads(data)
        duration = float(info["format"]["duration"])
        streams = info["streams"]
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("invalid duration")
        video = next(stream for stream in streams if stream["codec_type"] == "video")
        audio = next((stream for stream in streams if stream["codec_type"] == "audio"), None)
    except (ValueError, TypeError, KeyError, StopIteration) as error:
        raise MediaError("Media has no usable video stream or finite positive duration: {}".format(path.name)) from error
    return {"duration": duration, "video": video, "audio": audio}


def _normalized(info: dict) -> bool:
    video, audio = info["video"], info["audio"]
    return bool(video.get("codec_name") == "h264" and video.get("width") == 1280
                and video.get("height") == 720 and video.get("pix_fmt") == "yuv420p"
                and video.get("r_frame_rate") == "30/1" and audio
                and audio.get("codec_name") == "aac" and str(audio.get("sample_rate")) == "48000"
                and audio.get("channels") == 2)


def _load_state(path: Path, output: Path) -> dict:
    if path.is_symlink():
        raise MediaError("Compilation state cannot be a symlink")
    if path.exists():
        try:
            if path.stat().st_size > 5 * 1024 * 1024:
                raise ValueError("oversized state")
            state = json.loads(path.read_text(encoding="utf-8"))
            if (state.get("schema_version") != 1 or state.get("owner") != "filmot.compile"
                    or state.get("output") != str(output)
                    or not isinstance(state.get("clips"), dict)
                    or not isinstance(state.get("sources"), dict)):
                raise ValueError("incompatible state")
            return state
        except (ValueError, TypeError, AttributeError) as error:
            raise MediaError("Compilation state is invalid; use a new output path or restore its state file") from error
    return {"schema_version": 1, "owner": "filmot.compile", "output": str(output), "sources": {}, "clips": {}}


def _check_owned_output(output: Path, sidecar: Path, state: dict) -> None:
    receipts = [state.get(name, {}) for name in ("published", "publishing")]
    receipts = [receipt for receipt in receipts if isinstance(receipt, dict)]
    for path, field in ((output, "output_sha256"), (sidecar, "sources_sha256")):
        if path.exists() or path.is_symlink():
            digest = _digest(path)
            if not any(digest == receipt.get(field) for receipt in receipts):
                raise MediaError("Refusing to overwrite an existing or externally changed file: {}. Choose another --output.".format(path))


def _source(clip: dict, work: Path, state: dict, state_path: Path) -> tuple[Path, str]:
    if clip.get("source_path"):
        path = Path(clip["source_path"]).expanduser().resolve()
        return path, _digest(path)
    video_id = clip["video_id"]
    path = work / "sources" / (video_id + ".mkv")
    receipt = state["sources"].get(video_id, {})
    if path.exists() and isinstance(receipt, dict):
        digest = _digest(path)
        if digest == receipt.get("sha256"):
            try:
                _probe(path)
                return path, digest
            except MediaError:
                pass
    _check_download_dependencies()
    if path.is_symlink():
        raise MediaError("Cached source cannot be a symlink")
    # Invalid complete sources must not fool yt-dlp's existing-file shortcut.
    path.unlink(missing_ok=True)
    command = _ytdlp_command() + [
        "--ignore-config", "--no-plugin-dirs", "--no-playlist", "--no-progress",
        "--no-warnings", "--js-runtimes", _js_runtime(), "--socket-timeout", "30",
        "--retries", "3", "--fragment-retries", "3", "--continue",
        "--merge-output-format", "mkv", "--remux-video", "mkv",
        "-f", "bv*[height<=720]+ba/b[height<=720]/b", "-o",
        str(work / "sources" / (video_id + ".%(ext)s")),
        "--", "https://www.youtube.com/watch?v=" + video_id,
    ]
    try:
        _run(command, timeout=DOWNLOAD_TIMEOUT)
    except MediaError as error:
        raise MediaError("Video download failed; check access and use a current yt-dlp installation. " + _safe_error(error)) from error
    _probe(path)
    digest = _digest(path)
    state["sources"][video_id] = {"sha256": digest}
    _atomic_json(state_path, state)
    return path, digest


def _render_clip(source: Path, target: Path, start: float, end: float, info: dict) -> None:
    pending = target.with_suffix(".pending.mp4")
    if pending.is_symlink():
        raise MediaError("Temporary clip cannot be a symlink")
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
               "-ss", format(start, ".9f"), "-protocol_whitelist", "file,pipe", "-i", str(source)]
    if not info["audio"]:
        command += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    command += [
        "-t", format(end - start, ".9f"), "-map", "0:v:0", "-map", "0:a:0" if info["audio"] else "1:a:0",
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30",
        "-af", "aresample=48000,apad", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
        "-video_track_timescale", "90000", "-map_metadata", "-1", "-movflags", "+faststart", str(pending),
    ]
    try:
        _run(command)
        rendered = _probe(pending)
        if not _normalized(rendered) or abs(rendered["duration"] - (end - start)) > 0.15:
            raise MediaError("Rendered clip does not match the requested duration/media profile")
        os.replace(pending, target)
    finally:
        pending.unlink(missing_ok=True)


def _clip(clip: dict, source: Path, source_hash: str, work: Path, state: dict, state_path: Path) -> tuple[Path, dict]:
    info = _probe(source)
    start = float(clip["start_seconds"])
    end = min(float(clip["end_seconds"]), info["duration"])
    if end <= start:
        raise MediaError("Requested clip starts at or beyond the media's end")
    key = _key({"source": source_hash, "start": start, "end": end, "profile": PROFILE})
    target = work / "clips" / (key + ".mp4")
    receipt = state["clips"].get(key, {})
    reused = False
    if target.exists() and isinstance(receipt, dict):
        try:
            actual = _probe(target)
            reused = (_digest(target) == receipt.get("sha256") and _normalized(actual)
                      and abs(actual["duration"] - (end - start)) <= 0.15)
        except MediaError:
            reused = False
    if not reused:
        if target.is_symlink():
            raise MediaError("Cached clip cannot be a symlink")
        _render_clip(source, target, start, end, info)
        actual = _probe(target)
        state["clips"][key] = {"sha256": _digest(target), "duration_seconds": actual["duration"]}
        _atomic_json(state_path, state)
    return target, {"clip_id": clip["id"], "video_id": clip["video_id"],
                    "url": "https://www.youtube.com/watch?v=" + clip["video_id"],
                    "title": clip.get("title", ""), "channel": clip.get("channel", ""),
                    "matches": clip.get("matches", []), "source_start_seconds": start,
                    "source_end_seconds": end, "duration_seconds": actual["duration"],
                    "cache_reused": reused}


def _metadata_text(value: str) -> str:
    value = " ".join(value.splitlines())
    return value.replace("\\", "\\\\").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#")


def _assemble(paths: list[Path], timeline: list[dict], work: Path, pending: Path, query: str) -> None:
    concat = work / "concat.txt"
    chapters = work / "chapters.ffmetadata"
    if any(path.is_symlink() for path in (concat, chapters, pending)):
        raise MediaError("Temporary compilation files cannot be symlinks")
    concat.write_text("".join("file 'clips/{}'\n".format(path.name) for path in paths), encoding="utf-8")
    lines = [";FFMETADATA1", "title=" + _metadata_text(query), "comment=Sources and original timestamps are in the companion sources.json file."]
    for item in timeline:
        title = "{} — {} [{} @ {:.3f}s]".format(item["title"] or item["video_id"], item["channel"], item["video_id"], item["source_start_seconds"])
        lines.extend(["[CHAPTER]", "TIMEBASE=1/1000", "START={}".format(round(item["output_start_seconds"] * 1000)),
                      "END={}".format(round(item["output_end_seconds"] * 1000)), "title=" + _metadata_text(title)])
    chapters.write_text("\n".join(lines) + "\n", encoding="utf-8")
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "concat", "-safe", "1",
               "-i", str(concat), "-f", "ffmetadata", "-i", str(chapters), "-map", "0:v:0", "-map", "0:a:0",
               "-map_metadata", "1", "-map_chapters", "1"]
    _run(command + ["-c", "copy", "-movflags", "+faststart", str(pending)])
    result = _probe(pending)
    if not _normalized(result):
        # Fractional clip lengths can leave packet gaps at joins even when
        # every input is 30 fps. Keep the fast path for compatible timelines,
        # but normalize the assembled cadence when a stream copy produces VFR.
        _run(command + ["-vf", "fps=30", "-af", "aresample=48000:async=1:first_pts=0",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
                        "-video_track_timescale", "90000", "-movflags", "+faststart", str(pending)])
        result = _probe(pending)
    if not _normalized(result) or abs(result["duration"] - timeline[-1]["output_end_seconds"]) > _FINAL_DURATION_TOLERANCE:
        raise MediaError("Compilation duration or media profile failed validation")


def render_plan(plan: dict, output: Path, *, progress: Optional[Callable[[str], None]] = None) -> dict:
    """Render a validated plan; preserve reusable clips after errors/interruption.

    Ordinary clip failures produce an explicit partial result. Infrastructure,
    output ownership, and assembly failures raise ``MediaError``. Existing
    outputs are replaced only when their hashes match this workspace's receipt.
    """
    from .compilation import validate_plan

    plan = validate_plan(plan)
    output = Path(output).expanduser().absolute()
    if output.suffix.lower() != ".mp4":
        raise MediaError("Compilation output must have an .mp4 extension")
    if output.is_symlink():
        raise MediaError("Compilation output cannot be a symlink")
    output = output.resolve()
    sidecar = output.with_suffix(".sources.json")
    work = output.with_suffix(".filmot-work")
    for clip in plan["clips"]:
        if clip.get("source_path"):
            source = Path(clip["source_path"]).expanduser().resolve()
            if source in (output, sidecar) or work == source or work in source.parents:
                raise MediaError("Local source media must be outside compilation output/work paths")
    check_dependencies(needs_download=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    _directory(work)
    with _interrupt_signals(), _lock(work):
        _directory(work / "sources")
        _directory(work / "clips")
        state_path = work / "state.json"
        state = _load_state(state_path, output)
        _check_owned_output(output, sidecar, state)
        _atomic_json(state_path, state)
        paths, timeline, errors = [], [], []
        sources = {}
        offset = 0.0
        for index, clip in enumerate(plan["clips"], 1):
            if progress:
                progress("Preparing clip {}/{}: {}".format(index, len(plan["clips"]), clip["video_id"]))
            try:
                source_key = clip.get("source_path") or clip["video_id"]
                if source_key not in sources:
                    try:
                        sources[source_key] = _source(clip, work, state, state_path)
                    except (MediaError, OSError) as error:
                        # One unavailable video can supply many occurrences;
                        # do not repeat a costly failing download for each one.
                        sources[source_key] = MediaError(_safe_error(error))
                if isinstance(sources[source_key], MediaError):
                    raise sources[source_key]
                source, digest = sources[source_key]
                path, record = _clip(clip, source, digest, work, state, state_path)
                record["output_start_seconds"] = offset
                offset += record["duration_seconds"]
                record["output_end_seconds"] = offset
                paths.append(path)
                timeline.append(record)
            except (MediaError, OSError) as error:
                errors.append({"clip_id": clip["id"], "message": _safe_error(error)})
                if progress:
                    progress("Skipped {}: {}".format(clip["video_id"], _safe_error(error)))
        incomplete_search = bool(plan.get("search_scope", {}).get("partial"))
        status = "failed" if not paths else ("partial" if errors or incomplete_search else "completed")
        result = {"status": status, "output": None, "sources_file": None,
                  "total_clips": len(plan["clips"]), "rendered_clips": len(paths), "failed_clips": len(errors),
                  "errors": errors, "clips": timeline, "duration_seconds": offset, "work_dir": str(work)}
        if not paths:
            return result
        pending = work / "compilation.pending.mp4"
        if progress:
            progress("Joining {} clips".format(len(paths)))
        try:
            _assemble(paths, timeline, work, pending, plan["query"])
            provenance = {"schema_version": 1, "query": plan["query"], "output": output.name,
                          "status": status, "search_scope": plan.get("search_scope", {}),
                          "warnings": plan.get("warnings", []), "clips": timeline, "errors": errors}
            pending_sources = work / "sources.pending.json"
            _atomic_json(pending_sources, provenance)
            _check_owned_output(output, sidecar, state)
            # Save expected hashes first so interruption between renames remains
            # recoverable. Existing owned files remain accepted during recovery.
            state["publishing"] = {"output_sha256": _digest(pending), "sources_sha256": _digest(pending_sources)}
            _atomic_json(state_path, state)
            os.replace(pending, output)
            os.replace(pending_sources, sidecar)
            state["published"] = state.pop("publishing")
            _atomic_json(state_path, state)
        finally:
            pending.unlink(missing_ok=True)
        result.update(output=str(output), sources_file=str(sidecar))
        return result
