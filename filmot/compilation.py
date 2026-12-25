"""Bounded, editable clip plans derived from Filmot subtitle matches.

This module only handles data and local JSON files. It never searches, downloads,
or launches media tools. Subtitle timings describe evidence rather than verified
word boundaries; the plan retains that distinction for downstream rendering.
"""

from __future__ import annotations

from bisect import bisect_right
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Dict, Optional

from .redaction import redact_sensitive_text


SCHEMA_VERSION = 1
MAX_CLIPS = 200
MAX_PLAN_BYTES = 16 * 1024 * 1024
MAX_TIMESTAMP = 31_536_000
TIMING_WARNING = "All timings are subtitle-derived estimates; spoken-word boundaries have not been verified."
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CLIP_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TIMING_BASES = {"hit_duration", "subtitle_lines", "start_only"}
_SCOPE_INTS = {
    "pages_requested", "pages_fetched", "page", "max_pages", "api_total",
    "candidates_fetched", "results_returned", "duplicates_skipped",
    "output_count", "post_filter_count", "max_hits", "candidate_pool",
    "clips_available", "clips_selected", "matches_skipped",
}
_SCOPE_BOOLS = {"partial", "truncated", "manual_subs", "indexed_only", "exhaustive"}
_SCOPE_STRINGS = {"api_query", "provider", "api_provider", "source", "lang", "language"}


def _number(value: Any, label: str, minimum: float = 0,
            maximum: float = MAX_TIMESTAMP) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("{} must be a finite number".format(label))
    try:
        number = float(value)
    except (OverflowError, ValueError):
        raise ValueError("{} must be a finite number".format(label)) from None
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError("{} must be between {} and {}".format(label, minimum, maximum))
    return number


def _integer(value: Any, label: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError("{} must be an integer between {} and {}".format(label, minimum, maximum))
    return value


def _text(value: Any, label: str, maximum: int = 2000, *, empty: bool = True) -> str:
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError("{} must be text of at most {} characters".format(label, maximum))
    if not empty and not value.strip():
        raise ValueError("{} must not be empty".format(label))
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("{} must not contain control characters".format(label))
    return value


def exact_query(quote: str) -> str:
    """Wrap a plain phrase for Filmot, without interpreting query operators."""
    _text(quote, "Quote", maximum=1000, empty=False)
    phrase = quote.strip()
    if phrase.startswith('"') and phrase.endswith('"') and len(phrase) >= 2:
        phrase = phrase[1:-1].strip()
    if not phrase or '"' in phrase:
        raise ValueError("Quote must be a nonempty phrase without embedded double quotes")
    return '"{}"'.format(phrase)


def _metadata_text(value: Any, maximum: int = 2000) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join("".join(
        char if ord(char) >= 32 and ord(char) != 127 else " " for char in value
    ).split())[:maximum]
    return redact_sensitive_text(text)


def _scope(value: Any) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("search_scope must be an object")
    result: Dict[str, Any] = {}
    for key, item in value.items():
        if key in _SCOPE_INTS:
            if item is None:
                result[key] = None
            else:
                result[key] = _integer(item, "search_scope." + key, 0, 1_000_000_000)
        elif key in _SCOPE_BOOLS:
            if not isinstance(item, bool):
                raise ValueError("search_scope.{} must be a boolean".format(key))
            result[key] = item
        elif key in _SCOPE_STRINGS:
            if item is None:
                result[key] = None
            else:
                result[key] = _text(item, "search_scope." + key)
    # Neither an API total nor a full page establishes exhaustive coverage.
    result["indexed_only"] = True
    result["exhaustive"] = False
    return result


def _optional_number(value: Any, minimum: float = 0) -> Optional[float]:
    try:
        return _number(value, "timestamp", minimum)
    except ValueError:
        return None


def _hit_end(hit: dict, start: float) -> tuple[Optional[float], str]:
    duration = _optional_number(hit.get("dur"))
    if duration is not None and duration > 0 and start + duration <= MAX_TIMESTAMP:
        return start + duration, "hit_duration"

    lines = hit.get("lines")
    if not isinstance(lines, list):
        return None, "start_only"
    valid_lines = []
    for line in lines[:1000]:
        if not isinstance(line, dict):
            continue
        line_start = _optional_number(line.get("start"))
        line_duration = _optional_number(line.get("dur"))
        if line_start is None or line_duration is None or line_duration <= 0:
            continue
        end = line_start + line_duration
        if end <= MAX_TIMESTAMP:
            valid_lines.append((line_start, end, _metadata_text(line.get("text"), 8192)))

    # Locate the matched text across lines when possible. Otherwise the line
    # covering the raw hit anchor is the best available subtitle envelope.
    needle = _metadata_text(hit.get("token"), 8192).casefold()
    joined = " ".join(item[2].casefold() for item in valid_lines)
    if needle and valid_lines:
        line_offsets = []
        cursor = 0
        for _, _, text in valid_lines:
            line_offsets.append(cursor)
            cursor += len(text.casefold()) + 1
        nearest = None
        checked_spans = set()
        for occurrence in re.finditer("(?={})".format(re.escape(needle)), joined):
            first = bisect_right(line_offsets, occurrence.start()) - 1
            last = bisect_right(line_offsets, occurrence.start() + len(needle) - 1) - 1
            span = (first, last)
            if span in checked_spans:
                continue
            checked_spans.add(span)
            line_end = max(item[1] for item in valid_lines[first:last + 1])
            if line_end <= start:
                continue
            candidate = (abs(valid_lines[first][0] - start), first, line_end)
            if nearest is None or candidate < nearest:
                nearest = candidate
        if nearest is not None:
            return nearest[2], "subtitle_lines"
    ends = [end for line_start, end, _ in valid_lines if line_start <= start < end]
    return (max(ends), "subtitle_lines") if ends else (None, "start_only")


def build_plan(response: dict, quote: str, *, before: float = 60,
               after: float = 60, max_clips: int = 20,
               search_scope: Optional[dict] = None) -> dict:
    """Plan clips from raw search JSON, merging overlap before applying the cap."""
    query = exact_query(quote)
    before = _number(before, "before", maximum=3600)
    after = _number(after, "after", maximum=3600)
    max_clips = _integer(max_clips, "max_clips", 1, MAX_CLIPS)
    if not isinstance(response, dict):
        raise ValueError("Search response must be an object")
    if "result" not in response and "videos" not in response:
        if response.get("error"):
            raise ValueError("Search failed: {}".format(_metadata_text(response["error"], 500)))
        raise ValueError("Search response must contain a result or videos list")
    videos = response.get("result", response.get("videos"))
    if not isinstance(videos, list):
        raise ValueError("Search results must be a list")
    if response.get("error") and not videos:
        raise ValueError("Search failed: {}".format(_metadata_text(response["error"], 500)))
    metadata = response.get("_filmot")
    status = metadata.get("status") if isinstance(metadata, dict) else None
    if isinstance(status, str) and status in {"failed", "interrupted"} and not videos:
        raise ValueError("Search response has status {}".format(status))
    if len(videos) > 10_000:
        raise ValueError("Search response exceeds the 10000-video planning limit")

    warnings = [TIMING_WARNING]
    inherited = response.get("scope", {})
    scope = _scope(inherited if isinstance(inherited, dict) else {})
    if search_scope is not None:
        scope.update(_scope(search_scope))
    scope["api_query"] = query
    scope.setdefault("candidates_fetched", len(videos))
    for source, target in (("totalresultcount", "api_total"),
                           ("pages_fetched", "pages_fetched"),
                           ("duplicates_skipped", "duplicates_skipped")):
        value = response.get(source)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            scope[target] = min(value, 1_000_000_000)
    scope["partial"] = bool(scope.get("partial") or response.get("partial")
                            or response.get("error") or (isinstance(status, str) and status in {"partial", "interrupted", "failed"}))
    if scope["partial"]:
        warnings.append("Search returned partial results; the plan contains only available matches.")
    if scope.get("max_hits") is not None:
        warnings.append("Input search used a per-video hit limit; additional occurrences may be omitted.")

    grouped: Dict[str, dict] = {}
    skipped = 0
    hit_count = 0
    inferred = False
    unknown = False
    for video in videos:
        if not isinstance(video, dict):
            skipped += 1
            continue
        video_id = video.get("id", video.get("videoid"))
        if not isinstance(video_id, str) or not _VIDEO_ID.fullmatch(video_id):
            skipped += 1
            continue
        hits = video.get("hits", [])
        if not isinstance(hits, list):
            skipped += 1
            continue
        hit_count += len(hits)
        if hit_count > 50_000:
            raise ValueError("Search response exceeds the 50000-hit planning limit")
        group = grouped.setdefault(video_id, {
            "video_id": video_id,
            "url": "https://www.youtube.com/watch?v=" + video_id,
            "title": _metadata_text(video.get("title")),
            "channel": _metadata_text(video.get("channelname", video.get("channel"))),
            "windows": [],
            "seen_matches": set(),
        })
        duration_hint = _optional_number(video.get("duration"))
        if duration_hint == 0:
            duration_hint = None
        for hit in hits:
            if not isinstance(hit, dict):
                skipped += 1
                continue
            start = _optional_number(hit.get("start"))
            if start is None or (duration_hint is not None and start >= duration_hint):
                skipped += 1
                continue
            end, basis = _hit_end(hit, start)
            clip_start = max(0.0, start - before)
            clip_end = min(MAX_TIMESTAMP, (end if end is not None else start) + after)
            if duration_hint is not None:
                clip_end = min(duration_hint, clip_end)
            if clip_end <= clip_start:
                skipped += 1
                continue
            inferred |= basis == "subtitle_lines"
            unknown |= basis == "start_only"
            match = {
                "start_seconds": start, "end_seconds": end,
                "timing_basis": basis,
                "text": _metadata_text(hit.get("token"), 8192) or query[1:-1],
            }
            match_key = (start, end, basis, match["text"])
            if match_key in group["seen_matches"]:
                continue
            group["seen_matches"].add(match_key)
            group["windows"].append({
                "start_seconds": clip_start, "end_seconds": clip_end,
                "matches": [match],
            })

    clips = []
    for group in grouped.values():
        group.pop("seen_matches")
        windows = sorted(group.pop("windows"), key=lambda item: (item["start_seconds"], item["end_seconds"]))
        merged = []
        for window in windows:
            if merged and window["start_seconds"] <= merged[-1]["end_seconds"]:
                previous = merged[-1]
                previous["end_seconds"] = max(previous["end_seconds"], window["end_seconds"])
                previous["matches"].extend(window["matches"])
            else:
                merged.append(window)
        for window in merged:
            key = json.dumps([group["video_id"], window["start_seconds"], window["end_seconds"]], separators=(",", ":"))
            clips.append(dict(group, id=hashlib.sha256(key.encode("utf-8")).hexdigest()[:20], **window))
    scope["clips_available"] = len(clips)
    scope["clips_selected"] = min(len(clips), max_clips)
    scope["matches_skipped"] = skipped
    scope["truncated"] = bool(scope.get("truncated") or len(clips) > max_clips
                              or scope.get("max_hits") is not None
                              or (scope.get("api_total") or 0) > len(videos)
                              or (scope.get("candidates_fetched") or 0) > len(videos))
    if len(clips) > max_clips:
        warnings.append("Clip budget selected {} of {} merged windows.".format(max_clips, len(clips)))
    if (scope.get("api_total") or 0) > len(videos):
        warnings.append("Retrieved videos cover only part of the reported search results.")
    if skipped:
        warnings.append("Skipped {} invalid video or hit records without usable timing.".format(skipped))
    if inferred:
        warnings.append("Some quote ends use subtitle-line envelopes, not exact spoken-word boundaries.")
    if unknown:
        warnings.append("Some quote ends are unknown; their after window is measured from the match start.")
    plan = {
        "schema_version": SCHEMA_VERSION, "query": query[1:-1],
        "search_scope": scope,
        "settings": {"before_seconds": before, "after_seconds": after, "max_clips": max_clips},
        "clips": clips[:max_clips], "warnings": warnings,
    }
    return validate_plan(plan)


def _local_path(value: Any) -> str:
    path = _text(value, "source_path", maximum=4096, empty=False)
    drive = bool(re.match(r"^[A-Za-z]:[\\/]", path))
    if path.startswith(("//", "\\\\")) or (re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", path) and not drive):
        raise ValueError("source_path must name a local file, not a URL or network share")
    return path


def validate_plan(plan: dict) -> dict:
    """Validate an editable plan and return a whitelisted, independent copy."""
    if not isinstance(plan, dict) or type(plan.get("schema_version")) is not int or plan.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported compilation plan schema_version; expected 1")
    query = exact_query(plan.get("query"))[1:-1]
    settings = plan.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("Plan settings must be an object")
    settings = {
        "before_seconds": _number(settings.get("before_seconds"), "before_seconds", maximum=3600),
        "after_seconds": _number(settings.get("after_seconds"), "after_seconds", maximum=3600),
        "max_clips": _integer(settings.get("max_clips"), "max_clips", 1, MAX_CLIPS),
    }
    clips = plan.get("clips")
    if not isinstance(clips, list) or len(clips) > min(MAX_CLIPS, settings["max_clips"]):
        raise ValueError("Plan clips must be a list within the configured max_clips budget")
    result_clips = []
    seen_ids = set()
    for clip in clips:
        if not isinstance(clip, dict):
            raise ValueError("Each clip must be an object")
        clip_id = clip.get("id")
        if not isinstance(clip_id, str) or not _CLIP_ID.fullmatch(clip_id) or clip_id in seen_ids:
            raise ValueError("Clip IDs must be unique safe identifiers of at most 64 characters")
        seen_ids.add(clip_id)
        video_id = clip.get("video_id")
        if not isinstance(video_id, str) or not _VIDEO_ID.fullmatch(video_id):
            raise ValueError("Each video_id must be an 11-character YouTube video ID")
        start = _number(clip.get("start_seconds"), "clip start_seconds")
        end = _number(clip.get("end_seconds"), "clip end_seconds")
        if end <= start:
            raise ValueError("Clip end_seconds must be greater than start_seconds")
        matches = clip.get("matches")
        if not isinstance(matches, list) or not matches or len(matches) > 50_000:
            raise ValueError("Clip matches must be a nonempty bounded list")
        clean_matches = []
        for match in matches:
            if not isinstance(match, dict):
                raise ValueError("Each match must be an object")
            match_start = _number(match.get("start_seconds"), "match start_seconds")
            match_end = match.get("end_seconds")
            if match_end is not None:
                match_end = _number(match_end, "match end_seconds")
                if match_end <= match_start:
                    raise ValueError("Match end_seconds must be greater than start_seconds")
            basis = match.get("timing_basis")
            if not isinstance(basis, str) or basis not in _TIMING_BASES:
                raise ValueError("Unknown match timing_basis")
            if (basis == "start_only") != (match_end is None):
                raise ValueError("Only start_only matches may have an unknown end_seconds")
            clean_matches.append({
                "start_seconds": match_start, "end_seconds": match_end,
                "timing_basis": basis, "text": _text(match.get("text"), "match text", 8192),
            })
        canonical_url = "https://www.youtube.com/watch?v=" + video_id
        if clip.get("url", canonical_url) != canonical_url:
            raise ValueError("Clip url must be the canonical YouTube URL for video_id")
        clean_clip = {
            "id": clip_id, "video_id": video_id, "url": canonical_url,
            "title": _text(clip.get("title", ""), "title"),
            "channel": _text(clip.get("channel", ""), "channel"),
            "start_seconds": start, "end_seconds": end, "matches": clean_matches,
        }
        if "source_path" in clip:
            clean_clip["source_path"] = _local_path(clip["source_path"])
        result_clips.append(clean_clip)
    warnings = plan.get("warnings", [])
    if not isinstance(warnings, list) or len(warnings) > 1000:
        raise ValueError("Plan warnings must be a bounded list")
    warnings = [_text(item, "warning") for item in warnings]
    if TIMING_WARNING not in warnings:
        if len(warnings) == 1000:
            raise ValueError("Plan warnings must leave room for the baseline timing notice")
        warnings.insert(0, TIMING_WARNING)
    return {
        "schema_version": SCHEMA_VERSION, "query": query,
        "search_scope": _scope(plan.get("search_scope", {})),
        "settings": settings, "clips": result_clips,
        "warnings": warnings,
    }


def load_plan(path: os.PathLike) -> dict:
    """Load a local plan, resolving source paths against the plan directory."""
    plan_path = Path(path)
    if not plan_path.is_file():
        raise ValueError("Compilation plan must be a regular JSON file")
    with plan_path.open("rb") as stream:
        content = stream.read(MAX_PLAN_BYTES + 1)
    if len(content) > MAX_PLAN_BYTES:
        raise ValueError("Compilation plan exceeds the 16 MiB limit")
    try:
        plan = validate_plan(json.loads(content))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Compilation plan is not valid JSON") from error
    for clip in plan["clips"]:
        if "source_path" in clip:
            source = Path(clip["source_path"]).expanduser()
            if not source.is_absolute():
                source = plan_path.resolve().parent / source
            clip["source_path"] = str(source.resolve())
    return plan


def save_plan(plan: dict, path: os.PathLike, *, overwrite: bool = True) -> None:
    """Atomically save a valid plan; a failed write preserves the prior file.

    New CLI plans use ``overwrite=False``. Linking the completed temporary
    file publishes it only if the destination is still absent, including when
    another process creates that destination after the initial path check.
    """
    valid = validate_plan(plan)
    content = (json.dumps(valid, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    if len(content) > MAX_PLAN_BYTES:
        raise ValueError("Compilation plan exceeds the 16 MiB limit")
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=destination.parent,
                                         prefix=".filmot-plan-", suffix=".tmp", delete=False) as stream:
            name = stream.name
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(name, destination)
        else:
            # Both names live in the same directory/filesystem. Never fall
            # back to replace: a platform without hard links must fail safely.
            os.link(name, destination)
    finally:
        if name is not None:
            try:
                os.unlink(name)
            except FileNotFoundError:
                pass
