"""Compilation behavior at the filesystem/process boundary, with no downloads."""

import copy
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import pytest

from filmot.compilation import build_plan
from filmot import compilation_media as media


VIDEO_A = "abc12345678"
VIDEO_B = "def12345678"


def make_plan(tmp_path, *, two=False, local=True):
    videos = [{"id": VIDEO_A, "title": "First source", "channelname": "Channel", "duration": 8,
               "hits": [{"start": 1, "dur": 1, "token": "hello world"}]}]
    if two:
        videos.append({"id": VIDEO_B, "title": "Second source", "duration": 8,
                       "hits": [{"start": 2, "dur": 1, "token": "hello world"}]})
    plan = build_plan({"result": videos}, "hello world", before=0, after=0)
    if local:
        for clip in plan["clips"]:
            source = tmp_path / (clip["video_id"] + ".mkv")
            source.write_bytes(b"source " + clip["video_id"].encode())
            clip["source_path"] = str(source)
    return plan


@pytest.fixture
def engine(monkeypatch):
    calls = []
    durations = {}
    silent = set()

    def probe(path):
        path = Path(path)
        if not path.exists() or path.read_bytes().startswith(b"corrupt"):
            raise media.MediaError("Unusable test media")
        return {"duration": durations.get(str(path), 8.0),
                "video": {"codec_name": "h264", "width": 1280, "height": 720,
                          "pix_fmt": "yuv420p", "r_frame_rate": "30/1"},
                "audio": None if str(path) in silent else {"codec_name": "aac", "sample_rate": "48000", "channels": 2}}

    def run(argv, **kwargs):
        calls.append(argv)
        if argv[0] == "yt-dlp":
            target = Path(argv[argv.index("-o") + 1].replace("%(ext)s", "mkv"))
            target.write_bytes(b"downloaded test source")
            return ""
        target = Path(argv[-1])
        target.write_bytes(" ".join(argv).encode())
        if "concat" in argv:
            metadata_path = Path(argv[argv.index("ffmetadata") + 2])
            ends = [int(line[4:]) for line in metadata_path.read_text().splitlines() if line.startswith("END=")]
            durations[str(target)] = max(ends) / 1000
        else:
            durations[str(target)] = float(argv[argv.index("-t") + 1])
            # The tested code atomically renames pending clips after probing.
            durations[str(target).replace(".pending.mp4", ".mp4")] = durations[str(target)]
        return ""

    monkeypatch.setattr(media, "check_dependencies", lambda **kw: None)
    monkeypatch.setattr(media, "_check_download_dependencies", lambda: None)
    monkeypatch.setattr(media, "_probe", probe)
    monkeypatch.setattr(media, "_run", run)
    monkeypatch.setattr(media, "_ytdlp_command", lambda: ["yt-dlp"])
    monkeypatch.setattr(media, "_js_runtime", lambda: "node")
    return calls, durations, silent


def test_local_render_saves_chapters_sources_and_resumes_without_reencoding(tmp_path, engine):
    calls, _, _ = engine
    plan = make_plan(tmp_path, two=True)
    output = tmp_path / "reel.mp4"
    result = media.render_plan(plan, output)
    assert result["status"] == "completed"
    assert result["duration_seconds"] == 2
    assert result["rendered_clips"] == 2
    provenance = json.loads(output.with_suffix(".sources.json").read_text())
    assert provenance["output"] == "reel.mp4"
    assert str(tmp_path) not in json.dumps(provenance)
    assert provenance["clips"][0]["source_start_seconds"] == 1
    assert provenance["clips"][1]["output_start_seconds"] == 1
    chapters = (output.with_suffix(".filmot-work") / "chapters.ffmetadata").read_text()
    assert "START=1000" in chapters
    assert "First source" in chapters
    calls.clear()
    again = media.render_plan(plan, output)
    assert all(clip["cache_reused"] for clip in again["clips"])
    assert len(calls) == 1  # Only the final concatenation runs again.
    assert not (output.with_suffix(".filmot-work") / "render.lock").exists()


def test_changed_interval_rebuilds_only_edited_clip_and_corrupt_cache_is_repaired(tmp_path, engine):
    calls, _, _ = engine
    plan = make_plan(tmp_path, two=True)
    output = tmp_path / "reel.mp4"
    media.render_plan(plan, output)
    plan["clips"][0]["end_seconds"] += 1
    calls.clear()
    result = media.render_plan(plan, output)
    assert [item["cache_reused"] for item in result["clips"]] == [False, True]
    assert len(calls) == 2
    for path in output.with_suffix(".filmot-work").joinpath("clips").glob("*.mp4"):
        path.write_bytes(b"corrupt")
    calls.clear()
    repaired = media.render_plan(plan, output)
    assert not any(item["cache_reused"] for item in repaired["clips"])
    assert len(calls) == 3


def test_source_content_change_invalidates_clip_even_when_path_unchanged(tmp_path, engine):
    plan = make_plan(tmp_path)
    output = tmp_path / "reel.mp4"
    media.render_plan(plan, output)
    Path(plan["clips"][0]["source_path"]).write_bytes(b"new source bytes")
    result = media.render_plan(plan, output)
    assert result["clips"][0]["cache_reused"] is False


def test_missing_source_is_partial_and_all_failed_never_reports_old_output(tmp_path, engine):
    plan = make_plan(tmp_path, two=True)
    output = tmp_path / "reel.mp4"
    first = media.render_plan(plan, output)
    Path(plan["clips"][0]["source_path"]).unlink()
    partial = media.render_plan(plan, output)
    assert partial["status"] == "partial"
    assert partial["failed_clips"] == 1
    assert partial["clips"][0]["video_id"] == VIDEO_B
    Path(plan["clips"][1]["source_path"]).unlink()
    failed = media.render_plan(plan, output)
    assert failed["status"] == "failed"
    assert failed["output"] is None and failed["sources_file"] is None
    assert output.exists()  # Last good output is preserved, not claimed current.


def test_existing_or_modified_output_and_source_collision_are_protected(tmp_path, engine):
    plan = make_plan(tmp_path)
    output = tmp_path / "reel.mp4"
    output.write_bytes(b"someone else's movie")
    with pytest.raises(media.MediaError, match="Refusing to overwrite"):
        media.render_plan(plan, output)
    assert output.read_bytes() == b"someone else's movie"
    output.unlink()
    media.render_plan(plan, output)
    output.write_bytes(b"modified after publication")
    with pytest.raises(media.MediaError, match="Refusing to overwrite"):
        media.render_plan(plan, output)
    plan["clips"][0]["source_path"] = str(output)
    with pytest.raises(media.MediaError, match="Local source media"):
        media.render_plan(plan, output)


def test_output_lock_prevents_concurrent_work_and_releases_after_interrupt(tmp_path, engine, monkeypatch):
    plan = make_plan(tmp_path)
    output = tmp_path / "reel.mp4"
    work = output.with_suffix(".filmot-work")
    work.mkdir()
    lock = work / "render.lock"
    lock.write_text("other process")
    with pytest.raises(media.MediaError, match="locked"):
        media.render_plan(plan, output)
    lock.unlink()
    monkeypatch.setattr(media, "_render_clip", lambda *args: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        media.render_plan(plan, output)
    assert not lock.exists()
    assert not output.exists()


def test_silent_video_gets_audio_and_clip_is_clamped_to_actual_media_duration(tmp_path, engine):
    calls, durations, silent = engine
    plan = make_plan(tmp_path)
    clip = plan["clips"][0]
    clip["end_seconds"] = 20
    durations[clip["source_path"]] = 4
    silent.add(clip["source_path"])
    result = media.render_plan(plan, tmp_path / "reel.mp4")
    assert result["clips"][0]["source_end_seconds"] == 4
    assert result["duration_seconds"] == 3
    render_command = calls[0]
    assert "anullsrc=channel_layout=stereo:sample_rate=48000" in render_command
    assert "1:a:0" in render_command
    assert render_command[render_command.index("-t") + 1] == "3.000000000"


def test_download_is_canonical_isolated_and_reused_for_multiple_clips(tmp_path, engine):
    calls, _, _ = engine
    plan = make_plan(tmp_path, local=False)
    second = copy.deepcopy(plan["clips"][0])
    second.update(id="second", start_seconds=4, end_seconds=5)
    plan["clips"].append(second)
    output = tmp_path / "reel.mp4"
    media.render_plan(plan, output)
    downloads = [call for call in calls if call[0] == "yt-dlp"]
    assert len(downloads) == 1
    assert downloads[0][-1] == "https://www.youtube.com/watch?v=" + VIDEO_A
    assert "--ignore-config" in downloads[0] and "--no-plugin-dirs" in downloads[0]
    assert "--no-playlist" in downloads[0]
    calls.clear()
    media.render_plan(plan, output)
    assert not any(call[0] == "yt-dlp" for call in calls)


def test_partial_publication_is_recoverable(tmp_path, engine, monkeypatch):
    plan = make_plan(tmp_path)
    output = tmp_path / "reel.mp4"
    real_replace = os.replace
    interrupted = False

    def replace(source, target):
        nonlocal interrupted
        if str(target).endswith(".sources.json") and not interrupted:
            interrupted = True
            raise KeyboardInterrupt()
        real_replace(source, target)

    monkeypatch.setattr(media.os, "replace", replace)
    with pytest.raises(KeyboardInterrupt):
        media.render_plan(plan, output)
    assert output.exists()
    assert not output.with_suffix(".sources.json").exists()
    result = media.render_plan(plan, output)
    assert result["status"] == "completed"
    assert output.with_suffix(".sources.json").exists()


def test_corrupt_state_and_symlink_work_directory_fail_closed(tmp_path, engine):
    plan = make_plan(tmp_path)
    output = tmp_path / "reel.mp4"
    work = output.with_suffix(".filmot-work")
    work.mkdir()
    (work / "state.json").write_text("not json")
    with pytest.raises(media.MediaError, match="state is invalid"):
        media.render_plan(plan, output)
    assert not (work / "render.lock").exists()
    if os.name != "nt":
        shutil.rmtree(work)
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        work.symlink_to(elsewhere, target_is_directory=True)
        with pytest.raises(media.MediaError, match="symlinks"):
            media.render_plan(plan, output)


def test_dependencies_are_actionable_and_local_use_does_not_require_downloader(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: "/bin/" + name if name in ("ffmpeg", "ffprobe") else None)
    monkeypatch.setattr(media.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(media, "_run", lambda *args, **kwargs: " V..... libx264 H.264\n A..... aac AAC\n")
    media.check_dependencies(needs_download=False)
    with pytest.raises(media.MediaError, match="media extra"):
        media.check_dependencies(needs_download=True)
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    with pytest.raises(media.MediaError, match="FFmpeg binaries"):
        media.check_dependencies(needs_download=False)


def test_subprocess_failure_is_redacted(monkeypatch):
    monkeypatch.setenv("FILMOT_API_KEY", "a-private-key")
    monkeypatch.setenv("WEBSHARE_PROXY_USERNAME", "a-private-user")
    with pytest.raises(media.MediaError) as error:
        media._run([os.sys.executable, "-c", "import sys;sys.stderr.write('a-private-key a-private-user https://user:pass@example.com/x?token=secret');sys.exit(2)"])
    assert "a-private-key" not in str(error.value)
    assert "a-private-user" not in str(error.value)
    assert "user:pass" not in str(error.value)
    assert "token=secret" not in str(error.value)


def test_process_wait_uses_bounded_slices_and_monotonic_deadline(monkeypatch):
    ticks = iter([10, 10, 10.2, 10.4, 10.5])
    monkeypatch.setattr(media.time, "monotonic", lambda: next(ticks))
    waits = []

    class Process:
        args = ["fake-tool"]

        def wait(self, timeout):
            waits.append(timeout)
            raise subprocess.TimeoutExpired(self.args, timeout)

    with pytest.raises(subprocess.TimeoutExpired):
        media._wait(Process(), 0.5)
    assert waits == pytest.approx([0.2, 0.2, 0.1])


def test_process_timeout_and_interrupt_both_cleanup(monkeypatch):
    class Process:
        args = ["fake-tool"]
        returncode = None

    process = Process()
    monkeypatch.setattr(media.subprocess, "Popen", lambda *args, **kwargs: process)
    terminated = []
    monkeypatch.setattr(media, "_terminate", lambda child: terminated.append(child))
    monkeypatch.setattr(media, "_wait", lambda *args: (_ for _ in ()).throw(subprocess.TimeoutExpired(process.args, 5)))
    with pytest.raises(media.MediaError, match="deadline"):
        media._run(["fake-tool"], timeout=5)
    monkeypatch.setattr(media, "_wait", lambda *args: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        media._run(["fake-tool"], timeout=5)
    assert terminated == [process, process]


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg binaries are optional")
def test_real_local_render_keeps_audio_video_and_chapters(tmp_path):
    plan = make_plan(tmp_path, two=True)
    for index, clip in enumerate(plan["clips"]):
        command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "lavfi", "-i",
                   "color=c={}:s={}:r=24".format("red" if index == 0 else "blue", "320x240" if index == 0 else "240x320")]
        if index == 0:
            command += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-c:a", "aac"]
        command += ["-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", clip["source_path"]]
        subprocess.run(command, check=True, timeout=30, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    output = tmp_path / "real reel.mp4"
    result = media.render_plan(plan, output)
    assert result["status"] == "completed"
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-show_chapters", "-of", "json", str(output)],
                                     check=True, capture_output=True, text=True, timeout=10).stdout)
    assert abs(float(info["format"]["duration"]) - 2) < 0.2
    assert len(info["chapters"]) == 2
    assert {stream["codec_type"] for stream in info["streams"]} >= {"video", "audio"}
    again = media.render_plan(plan, output)
    assert all(clip["cache_reused"] for clip in again["clips"])


def test_incomplete_search_is_partial_in_media_result_and_source_manifest(tmp_path, engine):
    plan = make_plan(tmp_path)
    plan["search_scope"]["partial"] = True
    result = media.render_plan(plan, tmp_path / "reel.mp4")
    assert result["status"] == "partial"
    assert result["failed_clips"] == 0
    assert json.loads(Path(result["sources_file"]).read_text())["status"] == "partial"


def test_quickjs_runtime_uses_upstream_name_and_explicit_executable(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: "/tools/qjs" if name == "qjs" else None)
    assert media._js_runtime() == "quickjs:/tools/qjs"


def test_failed_source_is_not_downloaded_again_for_every_occurrence(tmp_path, engine, monkeypatch):
    plan = make_plan(tmp_path, local=False)
    second = copy.deepcopy(plan["clips"][0])
    second.update(id="second", start_seconds=4, end_seconds=5)
    plan["clips"].append(second)
    attempted = []

    def unavailable(*args):
        attempted.append(args[0]["video_id"])
        raise media.MediaError("Video unavailable")

    monkeypatch.setattr(media, "_source", unavailable)
    result = media.render_plan(plan, tmp_path / "reel.mp4")
    assert attempted == [VIDEO_A]
    assert result["status"] == "failed" and result["failed_clips"] == 2


def test_assembly_failure_preserves_published_output_and_releases_lock(tmp_path, engine, monkeypatch):
    plan = make_plan(tmp_path)
    output = tmp_path / "reel.mp4"
    media.render_plan(plan, output)
    previous = output.read_bytes()
    monkeypatch.setattr(media, "_assemble", lambda *args: (_ for _ in ()).throw(media.MediaError("Render failed")))
    with pytest.raises(media.MediaError, match="Render failed"):
        media.render_plan(plan, output)
    assert output.read_bytes() == previous
    assert not (output.with_suffix(".filmot-work") / "render.lock").exists()


def test_local_input_commands_cannot_fetch_referenced_network_playlists(tmp_path, engine):
    calls, _, _ = engine
    media.render_plan(make_plan(tmp_path), tmp_path / "reel.mp4")
    render = calls[0]
    assert render[render.index("-protocol_whitelist") + 1] == "file,pipe"


@pytest.mark.parametrize("version", ["2023.01.06", "2025.11.11", "unknown"])
def test_old_or_unknown_downloader_fails_dependency_check_before_network(monkeypatch, version):
    monkeypatch.setattr(media, "_ytdlp_command", lambda: ["yt-dlp"])
    monkeypatch.setattr(media, "_run", lambda *args, **kwargs: version)
    monkeypatch.setattr(media, "_js_runtime", lambda: "deno")
    with pytest.raises(media.MediaError, match="2025.11.12 or newer"):
        media._check_download_dependencies()


@pytest.mark.parametrize("version", ["2025.11.12", "2026.10.28", "2026.10.28.001234"])
def test_current_stable_or_nightly_downloader_passes_dependency_check(monkeypatch, version):
    monkeypatch.setattr(media, "_ytdlp_command", lambda: ["yt-dlp"])
    calls = []
    monkeypatch.setattr(media, "_run", lambda argv, **kwargs: calls.append(argv) or version)
    monkeypatch.setattr(media, "_js_runtime", lambda: "deno")
    media._check_download_dependencies()
    assert calls == [["yt-dlp", "--ignore-config", "--version"]]


def test_missing_required_encoder_is_reported_before_render(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setattr(media, "_run", lambda *args, **kwargs: " A..... aac AAC\n")
    with pytest.raises(media.MediaError, match="missing: libx264"):
        media.check_dependencies(needs_download=False)


@pytest.mark.skipif(os.name != "posix", reason="POSIX signal semantics")
def test_signal_handlers_are_scoped_and_restored():
    before = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGHUP)}
    with pytest.raises(KeyboardInterrupt):
        with media._interrupt_signals():
            os.kill(os.getpid(), signal.SIGTERM)
    assert {number: signal.getsignal(number) for number in before} == before


@pytest.mark.skipif(os.name != "posix", reason="POSIX signal/process-group semantics")
def test_sigterm_stops_real_child_tree_and_releases_render_lock(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "cached-clip.mp4").write_bytes(b"previous completed work")
    worker_pid = tmp_path / "worker.pid"
    child_pid = tmp_path / "child.pid"
    root = Path(__file__).resolve().parents[1]
    descendant = "import os,time;from pathlib import Path;Path({!r}).write_text(str(os.getpid()));time.sleep(120)".format(str(child_pid))
    worker = "import os,subprocess,sys,time;from pathlib import Path;subprocess.Popen([sys.executable,'-I','-c',{!r}]);Path({!r}).write_text(str(os.getpid()));time.sleep(120)".format(descendant, str(worker_pid))
    owner = """import sys
from pathlib import Path
sys.path.insert(0, {!r})
from filmot.compilation_media import _lock, _run
try:
    with _lock(Path({!r})):
        _run([sys.executable, '-I', '-c', {!r}], timeout=120)
except KeyboardInterrupt:
    raise SystemExit(42)
""".format(str(root), str(work), worker)
    parent = subprocess.Popen([sys.executable, "-I", "-c", owner], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pids = []
    try:
        # Readiness, not elapsed execution speed, determines when to signal.
        deadline = time.monotonic() + 20
        while not (worker_pid.exists() and child_pid.exists()):
            if parent.poll() is not None or time.monotonic() >= deadline:
                pytest.fail("Media helper tree did not become ready")
            time.sleep(0.02)
        pids = [int(path.read_text()) for path in (worker_pid, child_pid)]
        parent.send_signal(signal.SIGTERM)
        assert parent.wait(timeout=10) == 42
        assert not (work / "render.lock").exists()
        assert (work / "cached-clip.mp4").read_bytes() == b"previous completed work"
        for pid in pids:
            # A killed grandchild can briefly remain a zombie before init
            # reaps it; zombies cannot continue encoding/downloading.
            status = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()
            assert not status or status.startswith("Z")
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait(timeout=5)
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg binaries are optional")
def test_many_real_clips_have_bounded_timeline_drift(tmp_path):
    plan = make_plan(tmp_path)
    source = plan["clips"][0]["source_path"]
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "lavfi", "-i",
                    "color=c=green:s=160x90:r=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                    "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", source],
                   check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    clip = plan["clips"][0]
    clip.update(start_seconds=0.4, end_seconds=0.77)
    plan["clips"] = [dict(clip, id="repeat_{}".format(index)) for index in range(100)]
    plan["settings"]["max_clips"] = 100
    result = media.render_plan(plan, tmp_path / "many.mp4")
    assert result["status"] == "completed"
    encoded_duration = media._probe(Path(result["output"]))["duration"]
    assert abs(encoded_duration - result["clips"][-1]["output_end_seconds"]) <= 0.3
    chapters = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", result["output"]],
                                         check=True, capture_output=True, text=True, timeout=10).stdout)["chapters"]
    assert len(chapters) == 100
    assert abs(float(chapters[-1]["end_time"]) - encoded_duration) <= 0.3
