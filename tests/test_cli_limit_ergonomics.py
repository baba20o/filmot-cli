"""Focused regressions for bounded CLI aliases and YouTube date feedback."""

from contextlib import contextmanager
import json
from unittest.mock import patch

import click
from click.testing import CliRunner
import pytest

from filmot.cli import cli
from filmot.commands.search import _yt_search_period_label


def _option(command_name, parameter_name):
    command = cli.commands[command_name]
    return next(
        parameter
        for parameter in command.params
        if parameter.name == parameter_name
    )


def _youtube_provider(videos, *, published_after, published_before):
    return {
        "provider": "youtube-data-api-v3",
        "videos": videos,
        "request": {
            "query": "alpha",
            "published_after": published_after,
            "published_before": published_before,
            "days": 7,
            "max_results": 25,
            "max_pages": 1,
        },
        "coverage": {
            "pages_fetched": 1,
            "candidates_fetched": len(videos),
            "returned": len(videos),
            "stopping_reason": "exhausted",
            "partial": False,
        },
        "enrichment": {
            "status": "completed",
            "requested": len(videos),
            "returned": len(videos),
            "partial": False,
        },
        "warnings": [],
        "errors": [],
    }


def test_search_short_limit_alias_preserves_the_existing_contract():
    option = _option("search", "limit")

    assert option.opts == ["--limit", "--top", "-n"]
    assert option.default is None
    assert option.type.min == 0
    assert option.type.max is None


@pytest.mark.parametrize(
    ("command_name", "expected_max"),
    [
        ("yt-search", 500),
        ("yt-playlist", 5000),
        ("yt-playlists", 5000),
        ("yt-comments", 500),
        ("yt-replies", 500),
    ],
)
def test_youtube_limit_alias_preserves_each_existing_count_contract(
    command_name,
    expected_max,
):
    option = _option(command_name, "max_results")

    assert option.opts == ["--max-results", "--limit", "-n"]
    assert option.default == 25
    assert option.type.min == 1
    assert option.type.max == expected_max


@pytest.mark.parametrize(
    ("command_name", "argument", "parameter_name", "aliases", "invalid"),
    [
        ("search", "alpha", "limit", ("--limit", "--top", "-n"), "-1"),
        ("yt-search", "alpha", "max_results", ("--max-results", "--limit", "-n"), "0"),
        ("yt-playlist", "PLexample", "max_results", ("--max-results", "--limit", "-n"), "5001"),
        ("yt-playlists", "@example", "max_results", ("--max-results", "--limit", "-n"), "5001"),
        ("yt-comments", "dQw4w9WgXcQ", "max_results", ("--max-results", "--limit", "-n"), "501"),
        ("yt-replies", "comment-id", "max_results", ("--max-results", "--limit", "-n"), "501"),
    ],
)
def test_count_aliases_parse_identically_and_keep_range_validation(
    command_name, argument, parameter_name, aliases, invalid,
):
    command = cli.commands[command_name]
    for alias in aliases:
        with command.make_context(command_name, [argument, alias, "3"]) as context:
            assert context.params[parameter_name] == 3
        with pytest.raises(click.BadParameter):
            command.make_context(command_name, [argument, alias, invalid])


@pytest.mark.parametrize(
    "videos",
    [
        [],
        [{"video_id": "video-id", "title": "Bounded result"}],
    ],
    ids=["empty", "nonempty"],
)
def test_yt_search_human_feedback_uses_effective_explicit_utc_bounds(videos):
    published_after = "2026-07-20T00:00:00Z"
    published_before = "2026-07-26T00:00:00Z"
    status_messages = []

    @contextmanager
    def capture_status(message, *, raw=False):
        status_messages.append((message, raw))
        yield

    with (
        patch("filmot.youtube_search.validate_youtube_api"),
        patch(
            "filmot.youtube_search.search_recent_detailed",
            return_value=_youtube_provider(
                videos,
                published_after=published_after,
                published_before=published_before,
            ),
        ),
        patch("filmot.ledger.log_result"),
        patch(
            "filmot.commands.search._search_status",
            side_effect=capture_status,
        ),
    ):
        result = CliRunner().invoke(
            cli,
            [
                "yt-search",
                "alpha",
                "--published-after",
                "2026-07-20",
                "--published-before",
                "2026-07-25",
            ],
            terminal_width=180,
        )

    assert result.exit_code == 0, result.output
    assert len(status_messages) == 1
    progress_message, progress_raw = status_messages[0]
    assert progress_raw is False
    assert published_after in progress_message
    assert published_before in progress_message
    assert "last 7 days" not in progress_message.lower()
    assert published_after in result.output
    assert published_before in result.output
    assert "default last-7-days window" not in result.output


def test_yt_search_implicit_default_empty_has_helpful_human_guidance():
    with (
        patch("filmot.youtube_search.validate_youtube_api"),
        patch("filmot.youtube_search.search_recent_detailed", return_value=[]),
        patch("filmot.ledger.log_result"),
    ):
        result = CliRunner().invoke(cli, ["yt-search", "alpha"], terminal_width=180)

    assert result.exit_code == 0, result.output
    assert "No videos found" in result.output
    assert "default last-7-days window" in result.output
    assert "--days 30" in result.output
    assert "--published-after/--published-before" in result.output


def test_yt_search_implicit_default_empty_raw_warning_stays_structured():
    with (
        patch("filmot.youtube_search.validate_youtube_api"),
        patch(
            "filmot.youtube_search.search_recent_detailed",
            return_value=[],
        ) as search_recent,
        patch("filmot.ledger.log_result"),
    ):
        result = CliRunner().invoke(
            cli,
            ["yt-search", "alpha", "--limit", "13", "--raw"],
        )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["videos"] == []
    assert payload["max_results"] == 13
    assert payload["_filmot"]["status"] == "empty"
    assert payload["_filmot"]["errors"] == []
    assert any(
        "default last-7-days window" in warning
        for warning in payload["_filmot"]["warnings"]
    )
    assert "No videos found" not in result.stdout
    assert "Searching YouTube" not in result.stdout
    assert search_recent.call_args.kwargs["max_results"] == 13


def test_yt_search_explicit_seven_day_window_does_not_claim_it_was_implicit():
    with (
        patch("filmot.youtube_search.validate_youtube_api"),
        patch("filmot.youtube_search.search_recent_detailed", return_value=[]),
        patch("filmot.ledger.log_result"),
    ):
        result = CliRunner().invoke(
            cli,
            ["yt-search", "alpha", "--days", "7", "--raw"],
        )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert not any(
        "default last-7-days window" in warning
        for warning in payload["_filmot"]["warnings"]
    )


@pytest.mark.parametrize(
    ("partial", "page_token", "expected_status", "expected_hint"),
    [(False, None, "empty", True), (True, None, "partial", False),
     (False, "resume-token", "empty", False)],
)
def test_default_window_hint_only_describes_clean_initial_empty_results(
    partial, page_token, expected_status, expected_hint,
):
    provider = _youtube_provider(
        [], published_after="2026-07-20T00:00:00Z", published_before=None,
    )
    provider["coverage"]["partial"] = partial
    provider["warnings"] = ["Existing provider diagnostic"]
    args = ["yt-search", "alpha", "--raw"]
    if page_token:
        args.extend(["--page-token", page_token])
    with (
        patch("filmot.youtube_search.validate_youtube_api"),
        patch("filmot.youtube_search.search_recent_detailed", return_value=provider),
        patch("filmot.ledger.log_result"),
    ):
        result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["_filmot"]["status"] == expected_status
    assert "Existing provider diagnostic" in payload["_filmot"]["warnings"]
    assert any(
        "default last-7-days window" in warning
        for warning in payload["_filmot"]["warnings"]
    ) is expected_hint


def test_pending_upper_only_bound_keeps_the_relative_lower_bound_visible():
    assert _yt_search_period_label(
        {"published_before": "2026-07-26T00:00:00Z"}, 7, pending=True,
    ) == "relative last 7 days .. 2026-07-26T00:00:00Z"


def test_search_short_limit_alias_bounds_raw_results():
    with (
        patch("filmot.commands.search.FilmotClient") as client_type,
        patch("filmot.ledger.log_result"),
    ):
        client = client_type.return_value
        client.last_cache_hit = False
        client.last_query_rewrite = None
        response = {
            "result": [{"id": "abc12345678", "hits": []},
                       {"id": "def12345678", "hits": []}],
            "totalresultcount": 2,
            "pages_fetched": 1,
        }
        client.search_subtitles.return_value = response
        client.search_subtitles_all.return_value = response
        result = CliRunner().invoke(cli, ["search", "alpha", "-n", "1", "--raw"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["_filmot"]["status"] == "completed"
    assert len(payload["result"]) == 1
    assert payload["scope"]["output_count"] == 1
