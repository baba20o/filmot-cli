# Video compilations

[Quick start](../README.md#quick-start) · [CLI reference](CLI_REFERENCE.md#video-compilations) · [Media setup](CONFIGURATION.md#video-compilation-tools)

`filmot compile` finds an exact phrase in indexed subtitles and assembles
video clips around the matches. It saves the selection as an editable JSON
plan and keeps source URLs and timestamps with the rendered MP4.

## Install the media tools

From the repository root:

```bash
python -m pip install -e '.[media]'
```

Install FFmpeg and ffprobe separately and make them available on `PATH`.
Rendering needs H.264 (`libx264`) and AAC encoding. Current yt-dlp also needs
its YouTube support components and a JavaScript runtime. Follow
[video compilation tools](CONFIGURATION.md#video-compilation-tools) for
Python-version requirements and upstream installation links.

Searching needs a Filmot API key. Rendering a saved plan makes no Filmot
requests. Local footage needs no downloader; planning with `--dry-run` needs
none of the media tools. For a new search-and-render invocation, compilation
checks its media dependencies before making paid Filmot requests: yt-dlp
2025.11.12 or newer, an available JavaScript runtime, working ffprobe, and
FFmpeg's required encoders.

## Search and compile

```bash
filmot compile "there is no silver bullet" --before 60 --after 60 --max-clips 10 --output exports/compilation.mp4
```

The phrase is automatically quoted for Filmot's exact-phrase search. Ordinary
shell quotes around the argument are sufficient; you do not need nested quote
escaping. This argument is a phrase, not the query-operator interface used by
`filmot search`.

By default, the command searches one page of automatic subtitles and selects
at most 20 merged clips. Use `--lang en` to narrow the language or
`--manual-subs` to search manual captions instead. Those caption modes are
separate requests; one run does not search both.

Selected videos are downloaded **in full**, once per source in the work
directory, before trimming. A two-minute clip from a long video can therefore
require downloading the whole video. Cached footage is reused for additional
clips and later renders. This version does not download only the selected
time ranges.

FFmpeg normalizes clips to 1280×720 at 30 frames per second with H.264 video
and stereo AAC audio. Aspect ratio is preserved with padding. A source with no
audio receives silence so it can join the same timeline. Cuts are direct;
there are no transition effects or burned-in title overlays. MP4 chapters
retain source titles and start times; the source index retains full ranges.

## Preview, edit, and resume

```bash
# Search and save the clip plan; no video download or rendering
filmot compile "there is no silver bullet" --max-clips 10 --dry-run --output exports/preview.mp4

# Inspect or edit exports/preview.plan.json, then render it
filmot compile --resume exports/preview.plan.json --output exports/preview.mp4
```

The preview lists the planned clips and saves the plan. It is a timestamp
preview, not a video player. `--dry-run` still spends the bounded Filmot search
budget unless you also use saved input. `--resume` reads the existing plan and
does not repeat the search; it reuses valid media cache entries and retries
missing or failed work.

A new invocation refuses to overwrite an existing plan, output, or source
index. Use `--resume` for that selection, or choose fresh paths for a new
search. Combine `--resume` and `--dry-run` to preview an existing plan without
any media work:

```bash
filmot compile --resume exports/preview.plan.json --dry-run
```

For a new plan, the default output is `compilation.mp4`. For `--resume` without
`--output`, it is derived from the plan filename: `name.plan.json` and
`name.json` both map to `name.mp4`. Supply `--output` explicitly when a custom
plan path should render elsewhere; the printed continuation command includes
the actual output path.

Creating a new plan requires a filesystem with hard-link support, such as
NTFS or ext4, so publication can refuse concurrent overwrites. For FAT/exFAT
destinations, use `--plan` on a supported volume and `--output` on the desired
destination. Rendering an existing plan does not need this plan-creation step.

The plan's `clips` array defines playback order. You can:

- Remove a clip or reorder the array.
- Adjust `start_seconds` and `end_seconds`, retaining fractional seconds.
- Add `source_path` to use a local video for that clip.

Keep the schema version, unique clip IDs, video IDs, and match provenance.
Bounds must be finite, nonnegative, and increasing. When resuming, edit the
plan to change timing or selection; search/timing options cannot be combined
with `--resume`. The renderer probes the actual footage duration and clamps
the final end time. A window entirely beyond the footage fails explicitly.

For example, add this field to a selected clip to use an existing file:

```json
"source_path": "footage/original.mp4"
```

Relative source paths resolve from the plan file's directory. With a plan in
`exports/preview.plan.json`, that example reads
`exports/footage/original.mp4`. Use an absolute path to select footage
elsewhere. Every clip using local footage must have its own `source_path`.
The original `video_id` and URL remain the clip's attribution; supplying a
local file does not verify that attribution.

## Use a saved search

Save the full raw response when you want to select from an earlier search:

```bash
filmot search '"there is no silver bullet"' --pages 2 --raw > matches.json
filmot compile "there is no silver bullet" --from-search matches.json --dry-run --output exports/from-search.mp4
```

`--from-search` reads a JSON search response with a `result` or `videos` array.
The existing hits are used without a new API request. Current `search --raw`
exports include the requested and effective queries; the effective query must
match the requested exact phrase. Older exports and raw API responses without
a recorded query are accepted with an explicit warning that the query was not
verified. This checks the saved metadata, not the spoken words.

`--from-search` cannot be combined with `--pages`, `--lang`, or
`--manual-subs`: those options cannot refilter an existing response. The saved
pagination/selection counts, language, and subtitle mode are retained where
recorded. Keep the original search artifact for other filters such as channel,
title, or date. Compilation cannot recover hits removed by the earlier
search's `--limit` or `--max-hits`. Use raw search JSON rather than the detailed
CSV export, which discards duration fields and flattens subtitle lines. Saved
search input is limited to 32 MiB; plans are limited to 16 MiB and 200 clips.

## Timing and selection

The planner preserves each raw match's fractional start time. It extends the
window backward by `--before` and forward by `--after`. When the hit supplies a
valid duration, the forward extension starts at the hit's end. Otherwise the
planner can infer an end from subtitle lines, or use the match start when no
end is available. The match's `timing_basis` records which case was used, and
warnings identify missing timing information.

If both context values are zero and a match has no usable end, its window has
zero length and is skipped. Increase `--before` or `--after` to retain it.

All subtitle timings are approximate speech locations, including hits with a
provider-supplied duration. Every plan retains a baseline warning that spoken
word boundaries have not been verified. An inferred line end is not a verified
word boundary, and precise video trimming does not improve the underlying
subtitle alignment. Review the footage when exact spoken-word boundaries
matter.

Overlapping or touching windows from the same video merge before `--max-clips`
is applied. Their original matches remain attached to the merged clip.
Sources retain their first encounter order, and windows within each source
are chronological. Duplicate content across different video IDs is not
detected or removed.

Search scope is bounded: `--pages` limits API pages, while `--max-clips` limits
the merged selection. It is not a request budget. Filmot only covers its
index, and subtitle types, language, returned hits, partial failures and
selection limits can narrow the results further. Neither the plan nor the
finished video proves that every YouTube occurrence was found.

## Artifacts and failures

For `--output exports/compilation.mp4`, the workflow uses:

| Artifact | Purpose |
| --- | --- |
| `exports/compilation.plan.json` | Editable source selection and requested clip windows; override with `--plan`. |
| `exports/compilation.mp4` | Assembled video with one chapter per rendered clip. |
| `exports/compilation.sources.json` | Original URLs, titles, match provenance, source times, and output timeline positions. |
| `exports/compilation.filmot-work/` | Downloaded sources, normalized clip cache, resumable state, and render lock. |

Keep the source index with the video when sharing or reviewing a compilation.
Keep the work directory to resume without downloading and processing every
source again. Removing it discards the cache and publication receipt.

An unavailable source or invalid media window is recorded as a clip failure.
When other clips succeed, the renderer creates a **partial** compilation
from those clips and identifies the omitted items. If every clip fails, no
new compilation is published. A pre-existing file is not evidence that the
latest run succeeded.

On resume, an existing MP4 or source sidecar is replaced only when its current
contents match the publication receipt in that work directory. Use a different
output name for unrelated existing files. The work directory also prevents two
renderers from writing the same output concurrently. Normal failures, Ctrl-C,
and ordinary POSIX `SIGTERM`/`SIGHUP` stop supervised media processes and
release the lock. `SIGKILL` or a power loss cannot run cleanup. After such a
forced termination, confirm no renderer is active before removing the leftover
`render.lock` from the work directory and resuming.

Use `--raw` for a single structured JSON result. Inspect `_filmot.status`,
warnings, and per-clip failures before treating an output as complete.
Completed, empty, and partial outcomes exit with code 0; failed or interrupted
runs exit with code 1. An empty plan produces no video. Exit code 0 alone does
not establish that every clip made it into the video. Resume the saved plan
with the same output path to retry failures while reusing successful work.
Use `--session NAME` to route the command's activity to a named investigation.

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `QUOTE` | Required for new plans | Exact phrase to search; query label with `--from-search`. |
| `--before` | `60` | Context seconds before the match; range 0–3600. |
| `--after` | `60` | Context seconds after the available match end or start fallback; range 0–3600. |
| `--max-clips` | `20` | Maximum merged windows selected; range 1–200. |
| `--pages` | `1` | Maximum search pages; range 1–50. |
| `--lang` | No language filter | Filmot subtitle language code. |
| `--manual-subs` | Off | Search manual subtitles instead of automatic subtitles. |
| `--output` | `compilation.mp4` for new plans | MP4 destination and base path for default artifacts; derived from the plan filename on resume. |
| `--plan` | Output stem + `.plan.json` | Destination for a newly generated editable plan. |
| `--dry-run` | Off | Show and save a new plan, or preview a resumed plan, without downloading or rendering. |
| `--from-search` | None | Use saved raw search JSON without an API request. |
| `--resume` | None | Load an existing plan; skip search and reuse compatible media work. |
| `--session` | Existing session routing | Route command activity to a named investigation. |
| `--raw` | Off | Emit one JSON result using Filmot's command-result contract. |

Run `filmot compile --help` for the installed command's complete option set.
