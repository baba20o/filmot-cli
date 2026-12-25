"""Compilation orchestration must be bounded, resumable, and honest in JSON."""

import json
from pathlib import Path
import shutil
import subprocess
from unittest.mock import MagicMock

import pytest

from filmot.cli import cli
from filmot.commands import compilation as command
from filmot.compilation import build_plan, save_plan


@pytest.fixture
def response():
    return {"result": [{"id": "abc12345678", "title": "A source", "channelname": "Channel",
                        "duration": 300, "hits": [{"start": 100.25, "dur": 2,
                                                   "token": "one more thing"}]}],
            "totalresultcount": 1, "pages_fetched": 1, "partial": False}


@pytest.fixture
def client(monkeypatch, response):
    factory = MagicMock()
    factory.return_value.search_subtitles_all.return_value = response
    monkeypatch.setattr(command, "FilmotClient", factory)
    return factory


def invoke(runner, *args):
    result = runner.invoke(cli, ["compile", *args, "--raw"])
    return result, json.loads(result.stdout)


def saved_plan(tmp_path, response, name="compilation.plan.json"):
    path = tmp_path / name
    save_plan(build_plan(response, "one more thing"), path)
    return path


def test_dry_run_searches_exact_phrase_saves_plan_without_media(stream_runner, client, monkeypatch, tmp_path):
    deps, render = MagicMock(), MagicMock()
    monkeypatch.setattr(command, "check_dependencies", deps)
    monkeypatch.setattr(command, "render_plan", render)
    result, data = invoke(stream_runner, "one more thing", "--dry-run", "--pages", "2", "--lang", "en")
    assert result.exit_code == 0, result.output
    client.return_value.search_subtitles_all.assert_called_once_with(
        '"one more thing"', max_pages=2, lang="en", search_manual_subs=0, hit_format=0)
    assert type(client.return_value.search_subtitles_all.call_args.kwargs["search_manual_subs"]) is int
    assert Path(data["plan_file"]).exists()
    assert data["plan"]["clips"][0]["start_seconds"] == 40.25
    assert data["plan"]["clips"][0]["end_seconds"] == 162.25
    assert data["output"] is None
    assert data["_filmot"]["status"] == "completed"
    assert data["resume_argv"][-2:] == ["--output", str(tmp_path / "compilation.mp4")]
    deps.assert_not_called()
    render.assert_not_called()


def test_existing_plan_refused_before_search(stream_runner, client, tmp_path, response):
    path = saved_plan(tmp_path, response)
    original = path.read_bytes()
    result, data = invoke(stream_runner, "one more thing", "--dry-run")
    assert result.exit_code == 1
    assert "--resume" in data["_filmot"]["errors"][0]["message"]
    assert path.read_bytes() == original
    client.assert_not_called()


def test_plan_created_during_search_is_not_overwritten(stream_runner, client, tmp_path, response):
    path = tmp_path / "compilation.plan.json"

    def concurrent_creation(*args, **kwargs):
        path.write_text("another run owns this plan")
        return response

    client.return_value.search_subtitles_all.side_effect = concurrent_creation
    result, data = invoke(stream_runner, "one more thing", "--dry-run")
    assert result.exit_code == 1
    assert data["_filmot"]["status"] == "failed"
    assert path.read_text() == "another run owns this plan"


@pytest.mark.parametrize("filename", ["compilation.mp4", "compilation.sources.json"])
def test_existing_output_refused_before_search(stream_runner, client, tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(b"keep me")
    result, data = invoke(stream_runner, "one more thing", "--dry-run")
    assert result.exit_code == 1
    assert path.read_bytes() == b"keep me"
    client.assert_not_called()


def test_resume_edited_plan_never_searches_and_uses_plan_directory(stream_runner, client, tmp_path, response, monkeypatch):
    path = saved_plan(tmp_path, response, "edited.plan.json")
    plan = json.loads(path.read_text())
    plan["clips"][0].update(start_seconds=90, end_seconds=110, source_path="local.mp4")
    path.write_text(json.dumps(plan))
    render = MagicMock(return_value={"status": "completed", "output": str(tmp_path / "edited.mp4"),
                                    "sources_file": str(tmp_path / "edited.sources.json"),
                                    "total_clips": 1, "rendered_clips": 1, "failed_clips": 0, "errors": []})
    monkeypatch.setattr(command, "render_plan", render)
    deps = MagicMock()
    monkeypatch.setattr(command, "check_dependencies", deps)
    result, data = invoke(stream_runner, "--resume", str(path))
    assert result.exit_code == 0, result.output
    client.assert_not_called()
    deps.assert_not_called()
    actual_plan, actual_output = render.call_args.args
    assert actual_plan["clips"][0]["start_seconds"] == 90
    assert actual_plan["clips"][0]["source_path"] == str(tmp_path / "local.mp4")
    assert actual_output == tmp_path / "edited.mp4"
    assert data["_filmot"]["status"] == "completed"


def test_resume_dry_run_is_read_only_and_requires_no_media(stream_runner, client, tmp_path, response, monkeypatch):
    path = saved_plan(tmp_path, response)
    original = path.read_bytes()
    render = MagicMock()
    monkeypatch.setattr(command, "render_plan", render)
    result, data = invoke(stream_runner, "--resume", str(path), "--dry-run")
    assert result.exit_code == 0, result.output
    assert path.read_bytes() == original
    client.assert_not_called()
    render.assert_not_called()


@pytest.mark.parametrize("args", [["other quote"], ["--before", "60"], ["--pages", "1"],
                                 ["--max-clips", "20"], ["--lang", "en"], ["--manual-subs"],
                                 ["--plan", "new.json"]])
def test_resume_rejects_conflicting_options_even_default_values(stream_runner, client, tmp_path, response, args):
    path = saved_plan(tmp_path, response)
    result, data = invoke(stream_runner, "--resume", str(path), *args)
    assert result.exit_code == 1
    assert "cannot be combined" in data["_filmot"]["errors"][0]["message"]
    client.assert_not_called()


@pytest.mark.parametrize("args", [[], ["x", "--before", "nan"], ["x", "--after", "nan"],
                                 ["x", "--output", "movie.mkv"], ["bad\"quote"],
                                 ["x", "--plan", "compilation.mp4"],
                                 ["x", "--plan", "compilation.sources.json"],
                                 ["x", "--plan", "compilation.filmot-work/plan.json"]])
def test_invalid_intent_fails_before_search(stream_runner, client, args):
    result, data = invoke(stream_runner, *args, "--dry-run")
    assert result.exit_code == 1
    assert data["_filmot"]["status"] == "failed"
    client.assert_not_called()


def test_missing_media_dependency_fails_before_paid_search(stream_runner, client, monkeypatch):
    monkeypatch.setattr(command, "check_dependencies", MagicMock(side_effect=ValueError("Install FFmpeg")))
    result, data = invoke(stream_runner, "one more thing")
    assert result.exit_code == 1
    assert data["_filmot"]["errors"][0]["stage"] == "dependencies"
    assert "plan_file" not in data and "resume_argv" not in data
    client.assert_not_called()


@pytest.mark.parametrize("canonical", [False, True])
def test_saved_search_partial_propagates_without_api(stream_runner, client, tmp_path, response, canonical):
    source = tmp_path / "search.json"
    if canonical:
        payload = {"schema": "filmot.result/v1", "status": "partial", "data": response}
    else:
        payload = dict(response, _filmot={"schema": "filmot.result/v1", "status": "partial"})
    source.write_text(json.dumps(payload))
    result, data = invoke(stream_runner, "one more thing", "--from-search", str(source), "--dry-run")
    assert result.exit_code == 0, result.output
    assert data["_filmot"]["status"] == "partial"
    assert data["plan"]["search_scope"]["partial"] is True
    client.assert_not_called()


def test_failed_search_is_not_saved_as_empty_success(stream_runner, client, tmp_path):
    client.return_value.search_subtitles_all.return_value = {"error": "Provider unavailable"}
    result, data = invoke(stream_runner, "one more thing", "--dry-run")
    assert result.exit_code == 1
    assert data["_filmot"]["status"] == "failed"
    assert not (tmp_path / "compilation.plan.json").exists()


@pytest.mark.parametrize("options", [["--pages", "2"], ["--lang", "fr"], ["--manual-subs"]])
def test_saved_search_cannot_claim_a_new_scope(stream_runner, client, tmp_path, response, options):
    source = tmp_path / "search.json"
    source.write_text(json.dumps(response))
    result, data = invoke(stream_runner, "one more thing", "--from-search", str(source), "--dry-run", *options)
    assert result.exit_code == 1
    assert "cannot refilter" in data["_filmot"]["errors"][0]["message"]
    client.assert_not_called()


@pytest.mark.parametrize("query", ['"different quote"', "one more thing"])
def test_saved_search_query_must_match_exact_phrase(stream_runner, client, tmp_path, response, query):
    source = tmp_path / "search.json"
    source.write_text(json.dumps(dict(response, effective_query=query)))
    result, data = invoke(stream_runner, "one more thing", "--from-search", str(source), "--dry-run")
    assert result.exit_code == 1
    assert "does not match" in data["_filmot"]["errors"][0]["message"]
    client.assert_not_called()


@pytest.mark.parametrize("search_query,expected_exit", [('"one more thing"', 0), ("one more thing", 1), ('"another quote"', 1)])
def test_actual_search_raw_output_round_trips_query_provenance(stream_runner, client, tmp_path, response,
                                                            monkeypatch, search_query, expected_exit):
    from filmot.commands import search as search_command

    search_client = MagicMock()
    search_client.return_value.last_cache_hit = False
    search_client.return_value.last_query_rewrite = None
    search_client.return_value.search_subtitles.return_value = response
    monkeypatch.setattr(search_command, "FilmotClient", search_client)
    searched = stream_runner.invoke(cli, ["search", search_query, "--lang", "en", "--manual-subs", "--raw"])
    assert searched.exit_code == 0, searched.output
    raw = json.loads(searched.stdout)
    assert raw["query"] == search_query
    assert raw["effective_query"] == search_query
    path = tmp_path / "actual-search.json"
    path.write_text(searched.stdout)
    result, data = invoke(stream_runner, "one more thing", "--from-search", str(path), "--dry-run")
    assert result.exit_code == expected_exit, result.output
    if expected_exit == 0:
        assert data["plan"]["search_scope"]["lang"] == "en"
        assert data["plan"]["search_scope"]["manual_subs"] is True
        assert not any("no recorded query" in warning for warning in data["_filmot"]["warnings"])
    client.assert_not_called()


def test_saved_search_special_file_is_rejected_before_read():
    path = MagicMock()
    path.is_file.return_value = False
    with pytest.raises(ValueError, match="regular JSON file"):
        command._search_file(path)
    path.open.assert_not_called()


def test_saved_search_without_query_is_honest_about_unverified_phrase(stream_runner, client, tmp_path, response):
    source = tmp_path / "search.json"
    source.write_text(json.dumps(response))
    result, data = invoke(stream_runner, "one more thing", "--from-search", str(source), "--dry-run")
    assert result.exit_code == 0
    assert any("no recorded query" in warning for warning in data["_filmot"]["warnings"])
    assert "pages_requested" not in data["plan"]["search_scope"]


@pytest.mark.parametrize("payload", [{"foo": "bar"}, {"_filmot": {"command": "compile"}, "result": []},
                                     {"schema": "filmot.result/v1", "data": {"status": "completed"}}])
def test_wrong_saved_artifact_is_not_an_empty_success(stream_runner, client, tmp_path, payload):
    source = tmp_path / "wrong.json"
    source.write_text(json.dumps(payload))
    result, data = invoke(stream_runner, "one more thing", "--from-search", str(source), "--dry-run")
    assert result.exit_code == 1
    assert data["_filmot"]["status"] == "failed"
    client.assert_not_called()


@pytest.mark.parametrize("option", ["--output", "--plan"])
def test_invalid_output_parent_fails_before_paid_search(stream_runner, client, tmp_path, option):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("preserve")
    result, data = invoke(stream_runner, "one more thing", option, str(blocker / "file.mp4"))
    assert result.exit_code == 1
    assert "not a directory" in data["_filmot"]["errors"][0]["message"]
    assert blocker.read_text() == "preserve"
    client.assert_not_called()


def test_empty_search_creates_plan_and_skips_render(stream_runner, client, monkeypatch):
    client.return_value.search_subtitles_all.return_value = {"result": [], "totalresultcount": 0}
    render = MagicMock()
    monkeypatch.setattr(command, "render_plan", render)
    result, data = invoke(stream_runner, "one more thing", "--dry-run")
    assert result.exit_code == 0, result.output
    assert data["_filmot"]["status"] == "empty"
    assert data["output"] is None
    render.assert_not_called()


def test_partial_render_has_sources_and_error_details(stream_runner, client, tmp_path, response, monkeypatch):
    path = saved_plan(tmp_path, response)
    monkeypatch.setattr(command, "render_plan", MagicMock(return_value={
        "status": "partial", "output": str(tmp_path / "compilation.mp4"), "sources_file": "sources.json",
        "total_clips": 2, "rendered_clips": 1, "failed_clips": 1,
        "errors": [{"clip_id": "missing", "message": "Video is unavailable"}],
    }))
    result, data = invoke(stream_runner, "--resume", str(path))
    assert result.exit_code == 0
    assert data["_filmot"]["status"] == "partial"
    assert data["_filmot"]["errors"][0]["details"]["clip_id"] == "missing"


def test_render_interrupt_preserves_plan_and_reports_no_video(stream_runner, client, tmp_path, response, monkeypatch):
    path = saved_plan(tmp_path, response)
    monkeypatch.setattr(command, "render_plan", MagicMock(side_effect=KeyboardInterrupt))
    result, data = invoke(stream_runner, "--resume", str(path))
    assert result.exit_code == 1
    assert data["_filmot"]["status"] == "interrupted"
    assert data["output"] is None
    assert path.exists()


def test_resume_argv_retains_session(stream_runner, client):
    result, data = invoke(stream_runner, "one more thing", "--dry-run", "--session", "quotes")
    assert result.exit_code == 0
    assert data["resume_argv"][:4] == ["filmot", "--session", "quotes", "compile"]


def test_raw_failure_redacts_proxy_credentials(stream_runner, client, monkeypatch):
    monkeypatch.setattr(command, "check_dependencies", MagicMock(side_effect=ValueError(
        "Failed https://user:secret@example.invalid/api?key=abcdef")))
    result, data = invoke(stream_runner, "one more thing")
    assert result.exit_code == 1
    assert "secret" not in result.stdout
    assert "abcdef" not in result.stdout


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg binaries are optional")
def test_real_cli_plan_edit_render_and_resume_preserve_cut_and_order(stream_runner, tmp_path, client):
    """The first selected second must be green, followed by blue, with audio."""
    green_source = tmp_path / "red then green.mp4"
    blue_source = tmp_path / "blue with audio.mp4"
    prefix = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    subprocess.run(prefix + [
        "-f", "lavfi", "-i", "color=c=red:s=320x240:r=24:d=1",
        "-f", "lavfi", "-i", "color=c=green:s=320x240:r=24:d=2",
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(green_source),
    ], check=True, capture_output=True, timeout=30)
    subprocess.run(prefix + [
        "-f", "lavfi", "-i", "color=c=blue:s=240x320:r=24:d=2",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(blue_source),
    ], check=True, capture_output=True, timeout=30)
    artifact = tmp_path / "search.json"
    artifact.write_text(json.dumps({"query": '"synthetic quote"', "result": [
        {"id": "abc12345678", "title": "Green clip", "duration": 3,
         "hits": [{"start": 1.1, "dur": 0.3, "token": "synthetic quote"}]},
        {"id": "def12345678", "title": "Blue clip", "duration": 2,
         "hits": [{"start": 0.1, "dur": 0.3, "token": "synthetic quote"}]},
    ]}))
    result, preview = invoke(stream_runner, "synthetic quote", "--from-search", str(artifact),
                             "--before", "0.1", "--after", "0.6", "--dry-run")
    assert result.exit_code == 0, result.output
    path = Path(preview["plan_file"])
    plan = json.loads(path.read_text())
    for clip, source in zip(plan["clips"], (green_source, blue_source)):
        clip["source_path"] = source.name
    path.write_text(json.dumps(plan))
    result, rendered = invoke(stream_runner, "--resume", str(path))
    assert result.exit_code == 0, result.output
    assert rendered["_filmot"]["status"] == "completed"
    output = Path(rendered["output"])
    sources = json.loads(Path(rendered["sources_file"]).read_text())
    assert [clip["video_id"] for clip in sources["clips"]] == ["abc12345678", "def12345678"]
    assert sources["clips"][0]["source_start_seconds"] == pytest.approx(1)
    for timestamp, expected_channel in ((0.3, 1), (1.3, 2)):
        pixel = subprocess.run(prefix + ["-ss", str(timestamp), "-i", str(output),
                                        "-frames:v", "1", "-vf", "scale=1:1", "-pix_fmt", "rgb24",
                                        "-f", "rawvideo", "pipe:1"],
                               check=True, capture_output=True, timeout=10).stdout
        assert len(pixel) == 3
        assert pixel[expected_channel] > max(value for index, value in enumerate(pixel) if index != expected_channel) + 20
    result, resumed = invoke(stream_runner, "--resume", str(path))
    assert result.exit_code == 0, result.output
    assert all(clip["cache_reused"] for clip in resumed["clips"])
    client.assert_not_called()
