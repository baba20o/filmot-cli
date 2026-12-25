"""Offline contracts for compilation planning and editable plan files."""

import copy
import json
from pathlib import Path

import pytest

from filmot.compilation import build_plan, exact_query, load_plan, save_plan, validate_plan


FIRST = "abc12345678"
SECOND = "def12345678"


def hit(start=117.25, duration=4, text="a little knowledge"):
    return {"start": start, "dur": duration, "token": text}


def video(video_id=FIRST, hits=None, duration=642):
    return {"id": video_id, "title": "Source title", "channelname": "Source channel",
            "duration": duration, "hits": [hit()] if hits is None else hits}


def plan(**kwargs):
    return build_plan({"result": [video()]}, "a little knowledge", **kwargs)


@pytest.mark.parametrize("value,expected", [
    ("a little knowledge", '"a little knowledge"'),
    ('  "a little knowledge"  ', '"a little knowledge"'),
    ("AND OR NEAR/5", '"AND OR NEAR/5"'),
    ("日本語", '"日本語"'),
])
def test_exact_phrase_construction(value, expected):
    assert exact_query(value) == expected


@pytest.mark.parametrize("value", [None, 3, "", "   ", '""', 'a "little" knowledge',
                                        "one\ntwo", "one\x00two", "x" * 1001])
def test_invalid_quote_rejected(value):
    with pytest.raises(ValueError):
        exact_query(value)


def test_fractional_anchor_and_hit_duration_are_preserved():
    result = plan()
    clip = result["clips"][0]
    assert (clip["start_seconds"], clip["end_seconds"]) == (57.25, 181.25)
    assert clip["matches"] == [{"start_seconds": 117.25, "end_seconds": 121.25,
                                "timing_basis": "hit_duration", "text": "a little knowledge"}]
    assert result["search_scope"]["indexed_only"] is True
    assert result["search_scope"]["exhaustive"] is False
    assert any("subtitle-derived estimates" in warning for warning in result["warnings"])
    assert result == plan()


def test_overlap_merge_precedes_budget_and_keeps_occurrences():
    response = {"result": [video(hits=[hit(200), hit(100), hit(100), hit(500)]), video(SECOND)]}
    result = build_plan(response, "a little knowledge", max_clips=2)
    assert [(clip["start_seconds"], clip["end_seconds"]) for clip in result["clips"]] == [(40, 264), (440, 564)]
    assert [item["start_seconds"] for item in result["clips"][0]["matches"]] == [100, 200]
    assert result["search_scope"]["clips_available"] == 3
    assert result["search_scope"]["clips_selected"] == 2
    assert result["search_scope"]["truncated"] is True
    assert any("budget" in warning for warning in result["warnings"])


def test_order_is_first_video_seen_then_time_with_adjacent_windows_merged():
    response = {"videos": [video(SECOND, [hit(25, 5), hit(10, 5)]),
                           video(FIRST, [hit(1, 1)]), video(SECOND, [hit(15, 10)])]}
    result = build_plan(response, "phrase", before=0, after=0)
    assert [clip["video_id"] for clip in result["clips"]] == [SECOND, FIRST]
    assert [(clip["start_seconds"], clip["end_seconds"]) for clip in result["clips"]] == [(10, 30), (1, 2)]


def test_clip_windows_are_clamped_to_source_hint():
    result = build_plan({"result": [video(hits=[hit(5)], duration=20)]}, "phrase")
    assert (result["clips"][0]["start_seconds"], result["clips"][0]["end_seconds"]) == (0, 20)


def test_line_envelope_refines_end_without_moving_hit_start():
    match = {"start": 117.25, "token": "a little knowledge", "lines": [
        {"start": 100, "dur": 10, "text": "before"},
        {"start": 116.8, "dur": 4, "text": "a little"},
        {"start": 120.8, "dur": 3, "text": "knowledge"},
        {"start": 124, "dur": 10, "text": "after"},
    ]}
    result = build_plan({"result": [video(hits=[match])]}, "a little knowledge")
    clip = result["clips"][0]
    assert clip["start_seconds"] == 57.25
    assert clip["end_seconds"] == 183.8
    assert clip["matches"][0]["timing_basis"] == "subtitle_lines"
    assert any("subtitle-line" in warning for warning in result["warnings"])


def test_line_envelope_uses_the_occurrence_nearest_the_hit_anchor():
    match = {"start": 110, "token": "one more thing", "lines": [
        {"start": 100, "dur": 12, "text": "one more thing he said"},
        {"start": 112, "dur": 3, "text": "one more thing"},
    ]}
    result = build_plan({"result": [video(hits=[match])]}, "one more thing")
    inferred = result["clips"][0]["matches"][0]
    assert inferred["start_seconds"] == 110
    assert inferred["end_seconds"] == 115
    assert inferred["timing_basis"] == "subtitle_lines"
    assert result["clips"][0]["end_seconds"] == 175


def test_missing_end_is_explicit_and_uses_anchor_for_after():
    result = build_plan({"result": [video(hits=[{"start": 117.25, "token": "phrase"}])]}, "phrase")
    assert result["clips"][0]["end_seconds"] == 177.25
    assert result["clips"][0]["matches"][0]["end_seconds"] is None
    assert result["clips"][0]["matches"][0]["timing_basis"] == "start_only"
    assert any("unknown" in warning for warning in result["warnings"])


def test_bad_records_are_skipped_without_inventing_zero_timestamps():
    response = {"result": [None, video("../bad/path"), video(hits=[
        {}, hit(-1), hit(float("nan")), hit(True), hit(float("inf")), hit(642), hit(10),
    ])]}
    result = build_plan(response, "phrase")
    assert len(result["clips"]) == 1
    assert result["clips"][0]["matches"][0]["start_seconds"] == 10
    assert result["search_scope"]["matches_skipped"] == 8


def test_raw_search_scope_and_partial_failure_are_retained_safely():
    response = {"result": [video()], "totalresultcount": 100,
                "pages_fetched": 1, "page_error": "https://name:password@example.test/",
                "_filmot": {"status": "partial"},
                "scope": {"max_hits": 3, "output_count": 1, "api_key": "secret"}}
    result = build_plan(response, "phrase", search_scope={"pages_requested": 2, "lang": "en"})
    assert result["search_scope"]["partial"] is True
    assert result["search_scope"]["truncated"] is True
    assert result["search_scope"]["pages_requested"] == 2
    assert result["search_scope"]["pages_fetched"] == 1
    assert result["search_scope"]["lang"] == "en"
    serialized = json.dumps(result)
    assert "secret" not in serialized and "password" not in serialized
    assert any("hit limit" in warning for warning in result["warnings"])


@pytest.mark.parametrize("response", [[], {}, {"foo": "bar"}, {"clips": []},
                                       {"result": {}}, {"error": "upstream unavailable"},
                                       {"_filmot": {"status": "failed"}}])
def test_failed_or_invalid_responses_raise(response):
    with pytest.raises(ValueError):
        build_plan(response, "phrase")


def test_successful_empty_search_is_an_empty_plan():
    assert build_plan({"result": [], "totalresultcount": 0}, "phrase")["clips"] == []


@pytest.mark.parametrize("kwargs", [{"before": -1}, {"after": float("inf")}, {"before": True},
                                    {"before": 3601}, {"max_clips": 0}, {"max_clips": 201},
                                    {"max_clips": 2.5}])
def test_invalid_budgets_fail(kwargs):
    with pytest.raises(ValueError):
        plan(**kwargs)


def test_editable_plan_reorder_bounds_local_files_and_unknown_fields(tmp_path):
    data = build_plan({"result": [video(), video(SECOND)]}, "phrase")
    data["clips"].reverse()
    data["clips"][0]["start_seconds"] = 110.5
    data["clips"][0]["end_seconds"] = 120
    data["clips"][0]["source_path"] = "media/local.mp4"
    data["clips"][0]["untrusted_command"] = "never persist"
    target = tmp_path / "plans" / "edit.plan.json"
    save_plan(data, target)
    loaded = load_plan(target)
    assert loaded["clips"][0]["video_id"] == SECOND
    assert loaded["clips"][0]["start_seconds"] == 110.5
    assert loaded["clips"][0]["source_path"] == str(target.parent / "media" / "local.mp4")
    assert "untrusted_command" not in loaded["clips"][0]
    # Validation must not reorder or mutate the caller's object.
    assert data["clips"][0]["source_path"] == "media/local.mp4"


def test_source_path_home_expansion_precedes_plan_relative_resolution(monkeypatch, tmp_path):
    fake_home = tmp_path / "fake-home"
    monkeypatch.setattr(
        Path, "expanduser",
        lambda path: fake_home / path.as_posix()[2:] if path.as_posix().startswith("~/") else path,
    )
    data = plan()
    data["clips"][0]["source_path"] = "~/media/local.mp4"
    target = tmp_path / "plans" / "compilation.plan.json"
    save_plan(data, target)
    assert load_plan(target)["clips"][0]["source_path"] == str(fake_home / "media" / "local.mp4")


def test_validated_existing_plan_retains_baseline_timing_uncertainty():
    data = plan()
    data["warnings"] = []
    validated = validate_plan(data)
    assert any("subtitle-derived estimates" in warning for warning in validated["warnings"])
    assert data["warnings"] == []


@pytest.mark.parametrize("path", ["https://example.test/v.mp4", "file:///tmp/v.mp4", "pipe:0",
                                  "//server/share/video.mp4", "\\\\server\\share\\video.mp4", "x\x00.mp4"])
def test_plan_source_paths_must_be_local_files(path):
    data = plan()
    data["clips"][0]["source_path"] = path
    with pytest.raises(ValueError):
        validate_plan(data)


@pytest.mark.parametrize("field,value", [
    ("id", "../outside"), ("video_id", "bad"), ("start_seconds", -1),
    ("end_seconds", float("nan")), ("end_seconds", 10), ("matches", []),
    ("title", ["not text"]), ("url", "https://other.example/video"),
])
def test_invalid_clip_edits_are_rejected(field, value):
    data = plan()
    data["clips"][0][field] = value
    with pytest.raises(ValueError):
        validate_plan(data)


def test_duplicate_clip_ids_and_schema_types_are_rejected():
    data = plan()
    data["clips"].append(copy.deepcopy(data["clips"][0]))
    with pytest.raises(ValueError, match="unique"):
        validate_plan(data)
    data = plan()
    data["schema_version"] = True
    with pytest.raises(ValueError, match="schema"):
        validate_plan(data)


@pytest.mark.parametrize("change", [{"end_seconds": None}, {"timing_basis": []},
                                    {"end_seconds": 100}, {"start_seconds": False}])
def test_invalid_match_metadata_rejected(change):
    data = plan()
    data["clips"][0]["matches"][0].update(change)
    with pytest.raises(ValueError):
        validate_plan(data)


def test_atomic_write_failure_preserves_prior_file(monkeypatch, tmp_path):
    target = tmp_path / "compilation.plan.json"
    save_plan(plan(), target)
    original = target.read_bytes()

    def fail_replace(*args):
        raise OSError("simulated replacement failure")

    monkeypatch.setattr("filmot.compilation.os.replace", fail_replace)
    with pytest.raises(OSError):
        save_plan(plan(before=10), target)
    assert target.read_bytes() == original
    assert not list(tmp_path.glob(".filmot-plan-*"))


def test_no_clobber_save_publishes_complete_plan_and_preserves_existing_file(tmp_path):
    target = tmp_path / "compilation.plan.json"
    save_plan(plan(), target, overwrite=False)
    original = target.read_bytes()
    assert load_plan(target)["query"] == "a little knowledge"
    with pytest.raises(FileExistsError):
        save_plan(plan(before=10), target, overwrite=False)
    assert target.read_bytes() == original
    assert not list(tmp_path.glob(".filmot-plan-*"))


def test_no_clobber_save_cannot_overwrite_destination_created_during_publication(monkeypatch, tmp_path):
    import os

    target = tmp_path / "compilation.plan.json"
    real_link = os.link

    def concurrent_creation(source, destination):
        Path(destination).write_bytes(b"another process owns this plan")
        real_link(source, destination)

    monkeypatch.setattr("filmot.compilation.os.link", concurrent_creation)
    with pytest.raises(FileExistsError):
        save_plan(plan(), target, overwrite=False)
    assert target.read_bytes() == b"another process owns this plan"
    assert not list(tmp_path.glob(".filmot-plan-*"))


def test_no_clobber_save_never_falls_back_to_overwriting_without_link_support(monkeypatch, tmp_path):
    target = tmp_path / "compilation.plan.json"

    def unsupported_link(*args):
        raise OSError("hard links unavailable")

    monkeypatch.setattr("filmot.compilation.os.link", unsupported_link)
    with pytest.raises(OSError, match="hard links unavailable"):
        save_plan(plan(), target, overwrite=False)
    assert not target.exists()
    assert not list(tmp_path.glob(".filmot-plan-*"))


def test_invalid_json_and_oversized_plan_rejected(monkeypatch, tmp_path):
    target = tmp_path / "broken.plan.json"
    target.write_text("{not json}", encoding="utf-8")
    with pytest.raises(ValueError, match="valid JSON"):
        load_plan(target)
    monkeypatch.setattr("filmot.compilation.MAX_PLAN_BYTES", 8)
    with pytest.raises(ValueError, match="16 MiB"):
        load_plan(target)
