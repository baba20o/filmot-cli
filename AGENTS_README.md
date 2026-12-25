# Filmot CLI: Agent Usage Guide

[Quick start](README.md#quick-start) · [CLI reference](docs/CLI_REFERENCE.md) · [Configuration](docs/CONFIGURATION.md)

**A practical guide for AI agents using Filmot CLI to research YouTube content**

*Written by an agent, for agents, based on real-world research sessions.*

> **Also read: [AGENTS_RESEARCH_GUIDE.md](docs/AGENTS_RESEARCH_GUIDE.md)** — How to evaluate sources, detect AI misinformation, cross-reference claims, and separate truth from hype. Essential methodology for any serious research task.

---

## What This Tool Does

Filmot CLI's indexed `search` and `research` paths search **YouTube
transcripts**—the actual spoken words, not merely titles or descriptions.
Direct `yt-search` is a separate recent-upload metadata discovery path; it
attaches transcript matches only when `--transcript` is requested. `yt-video`
fetches current public metadata for known IDs. `yt-playlists` and `yt-playlist`
follow channel-curated paths without a search-ranking call, and `yt-data`
maintains the YouTube-owned fields that were saved with transcripts.
`yt-comments` and `yt-replies` are separate, transient public-discussion
cursors: they neither create download candidates nor enter the transcript
library. The indexed transcript search is powerful because:

1. You can find discussions that aren't in video titles
2. You get the exact context of what was said
3. You can download full transcripts for deep analysis
4. You can build curated knowledge bases and locate claim-bearing passages across sources
5. Date filtering lets you research current events in near-real-time
6. You can compare full saved transcripts for possible shared lineage
7. You can keep a strict claim/evidence register with explicit human assessments
8. You can route follow-up searches into named, resumable investigation sessions
9. You can compile video clips around a quote while retaining source timestamps

**Think of it as:** Google for what people *say* in YouTube videos, with direct
YouTube discovery available when the transcript index has not caught up yet.

---

## Before Starting a Research Run

Confirm the [active interpreter and installation](docs/CONFIGURATION.md#python-environment-identity),
then choose the workflow and inspect its scope:

| Need | Starting point |
| --- | --- |
| Recent uploads | `yt-search` defaults to seven days and date order; set `--days` explicitly when freshness matters |
| Evergreen research | Set `--published-after` and `--order relevance`; an early lower bound is still bounded, not all-time coverage |
| A curated list of IDs | Use the existing [`yt-video --raw` → `download` pipeline](#pipeline-mode), with a deliberate `download -n` budget |
| Known non-English captions | Request `transcript --lang CODE` or `download --lang CODE`; discovery language does not select captions |
| An ID starting with `-` | Put all options first, then `--`, then positional IDs; use `--video=-ID` for an option value |
| Programmatic auditing | Check exit status and `_filmot` diagnostics before rows; saved caption language is `metadata.language` |

`search -n` aliases `--limit`/`--top`; the bounded `yt-search`, playlist,
comment, and reply commands accept `--limit`/`-n`/`--max-results`. Their
counts have different meanings and bounds; see the [CLI reference](docs/CLI_REFERENCE.md).
Use the [raw parser map](#raw-parser-map) for command-specific row paths.

---

## The Killer Feature: Proximity Search (`NEAR/N`)

Before anything else, understand this — **proximity search is what makes this tool categorically different** from YouTube search, Google, or any other tool. It finds the exact moment two concepts are discussed together:

```bash
# Find moments where someone discusses troops in the context of Venezuela
filmot search '"Venezuela" NEAR/15 "military operation"' --full --lang en --sort density

# Find focused DOGE analysis, not random crypto mentions
filmot search '"DOGE" NEAR/15 "Elon"' --full --sort density --min-matches 3

# Find the exact moment someone connects AI with job loss
filmot search '"artificial intelligence" NEAR/20 "job displacement"' --full
```

The number after `NEAR/` is the word proximity window. `NEAR/15` means the two terms must appear within 15 words of each other. This turns a vague topic search into a surgical probe for **specific contextual relationships**.

**Syntax rule:** when combining OR with proximity, use grouped OR on either side of `NEAR/N` or `NOTNEAR/N`, for example `("memory" | "context") NEAR/20 "production"`. Do not write `"memory|context" NEAR/20 "production"`; that backend form is invalid.

**When to use it:**
- Investigating claims: `'"company" NEAR/10 "lawsuit"'`
- Finding connections: `'"person" NEAR/15 "scandal"'`
- Current events: `'"country" NEAR/10 "sanctions"'` with `--start-date`
- Technical deep dives: `'"concept A" NEAR/20 "concept B"'`

**Combine with `--sort density` and `--min-matches`** for best results. Density (matches per minute) surfaces focused content over passing mentions, and `--min-matches` cuts noise from videos that mention your terms once in a 3-hour podcast.

---

## Quick Start: The One-Command Research Workflow

The fastest way to research any topic:

```bash
# Single command: scout YouTube, search Filmot, download, and summarize
filmot research "nuclear fusion energy" --depth 12 --dedupe
```

This runs the **Scout → Staged Search → Preview → Download** pipeline:

1. **Scout** — Queries recent YouTube uploads by relevance (10 results over the last 7 days by default), then applies an inspectable lexical admission gate. Catches breaking news that Filmot hasn't indexed yet.
2. **Accumulating staged search** — Adds unique qualified candidates from title+transcript, exact phrase, and `NEAR/N` in that order until the depth target is met or the safe ladder is exhausted; duplicates keep their first, stronger-stage origin.
3. **Safety gate** — Exact/`NEAR/N` fallbacks require at least 75% topic-token coverage in one visible passage. A nonempty underfilled safe pool never triggers loose search merely to fill slots; a high-cardinality loose fallback after a completely empty safe ladder is blocked unless `--accept-broad` is explicit.
4. **Preview and rank** — Shows relevance, density, echo risk, and a separate audience/engagement `source-prior`; balanced ranking is the default and one global rank governs selection regardless of source origin.
5. **Download and checkpoint** — Saves selected transcripts and per-item outcomes under the Unicode-safe topic name.
6. **Probe (optional)** — Extracts cross-source entities, reports co-occurrence-window and source support, and runs transparent `NEAR/N` follow-ups.

**Why this matters:** Filmot's transcript index can lag recent uploads; the delay varies by video and provider coverage. The scout phase can discover recent public YouTube videos before their transcripts appear in the index.

The source prior is an unverified popularity/engagement heuristic, not a credibility or truth score. Treat every automatically selected transcript as candidate material until you inspect the passage and verify important claims.

`--depth` is a maximum, not a guaranteed corpus size. When the safe ladder
underfills, Filmot keeps the qualified sources and tells you to inspect them,
refine TOPIC, or run a targeted exact/`NEAR/N` search; increasing `--depth`
alone cannot widen an exhausted pool. `--depth 0` skips Filmot ladder expansion
beyond the initial title+transcript stage and downloads no selected candidates;
an enabled scout can still join the preview. If you also pass `--probe`, that
separately requested phase can still use existing eligible library seeds.
“Qualified” here means visible lexical/coverage evidence, not a
semantic, credibility, or truth judgment.

The same separation holds at every depth: a legitimately empty current
discovery records an empty selection, then an explicit `--probe` continues from
eligible preexisting transcripts in the topic library and records its terminal
probe accounting. A fatal broad-scope safety gate is different—it still fails
closed and does not permit probe continuation.

The scout gate requires one bounded ordered topic span in the title, or two
non-overlapping spans in total across the description and/or de-duplicated
visible hit passages. It is lexical admission—not semantic relevance or source
credibility. An admitted scout competes in the same global rank, and selection
follows that order exactly; Filmot does not reserve a scout download slot or
use a hidden origin quota.

Then cross-reference what your sources say:

```bash
# Locate passages that use the same claim term or phrase
filmot library compare "tritium" --sort density

# Search for specific terms across all saved transcripts
filmot library search "tokamak"

# Audit possible common lineage before counting sources as independent
filmot library echoes nuclear-fusion-energy --raw

# Record one exact claim and its classified source relationship
filmot claims add nuclear-fusion-energy "One exact, falsifiable statement"
filmot claims cite nuclear-fusion-energy c-CLAIMID \
  --video VIDEO_ID --at 180 --relation supports

# Export everything as structured markdown for deep analysis
filmot library context nuclear-fusion-energy --format structured

# Summarize the investigation later without conflating unlike counts
filmot sessions nuclear-fusion-energy --summary
```

---

## The Research Command

`filmot research` is the compound command that orchestrates the full workflow in one step.

```bash
filmot research "your topic" [OPTIONS]
```

| Option | Description | Default |
|--------|-------------|---------|
| `-n, --depth N` | Maximum selected transcripts to download; 0 previews the initial scope | 10 |
| `--min-views N` | Minimum view count filter | None |
| `-l, --lang` | Language code | en |
| `--fallback` | Use AWS Transcribe when captions unavailable | Off |
| `--dedupe` | Skip transcripts with the same first-500-character fingerprint | Off |
| `--min-matches N` | Only download videos with N+ subtitle matches (0 to disable) | 2 |
| `--sort [balanced\|density\|source-prior\|viewcount]` | Rank fetched candidates; source-prior is an unverified audience/engagement heuristic | balanced |
| `--candidate-pages N` | Maximum Filmot pages fetched per search stage | 3 |
| `--candidate-pool N` | Maximum Filmot candidates scored per search stage | 150 |
| `--accept-broad` | Permit a high-cardinality loose fallback after preview/gating | Off |
| `--broad-threshold N` | Loose-result cardinality requiring explicit acceptance | 1000 |
| `--channel` / `--channel-id` | Restrict candidates to resolved or exact channel IDs; fail closed on resolution errors | None |
| `--scout / --no-scout` | YouTube freshness probe; admitted results join the global rank without an origin quota | On (if API key set) |
| `--scout-days N` | How far back the scout looks | 7 |
| `--probe` | Auto-extract entities from transcripts and run NEAR/N probes to discover related content | Off |
| `--verbose` | Show full transcript failure details | Off |

`--candidate-pages` accepts 1–20 and `--candidate-pool` accepts at least 1.
These budgets apply to each Filmot search stage; several stages may each spend
that budget before the qualified candidates are deduplicated and ranked
together. Scout and probe work have separate bounds. `--depth` caps selected
transcript candidates, not API requests.

### Recommended Settings

```bash
# For most research topics — scout + balanced rank + min-matches 2 are defaults
filmot research "your topic" --depth 12 --dedupe

# Full pipeline: scout + search + probe (discovers content your initial search missed)
filmot research "Russia Ukraine ceasefire" --probe --depth 10 --dedupe

# For breaking news — narrow the scout window
filmot research "OpenClaw acquisition" --scout-days 3 --depth 15

# For popular topics with lots of content — be more selective
filmot research "artificial intelligence" --depth 15 --dedupe --min-matches 3 --min-views 50000

# For niche topics — cast a wider net, disable min-matches filter
filmot research "polymetallic nodules" --depth 20 --fallback --min-matches 0

# Review and explicitly permit a large loose fallback
filmot research "broad topic" --accept-broad --candidate-pages 5

# Restrict research to an explicitly resolved source
filmot research "grid demand" --channel "Lawrence Berkeley National Laboratory"

# Skip scout if you only want indexed transcripts (faster, no YouTube API needed)
filmot research "your topic" --no-scout --sort viewcount

# Preview only the initial Filmot scope; do not expand or download selections
filmot research "your topic" --no-scout --depth 0
```

### The Probe Phase (--probe)

The `--probe` flag activates Phase 4: automatic NEAR/N discovery. After downloading transcripts, it:

1. **Bounds the seed corpus** — requires at least two selected/manual transcripts and excludes automatic scout/probe discoveries, preventing recursive frontier pollution
2. **Extracts key entities** — preserves source/sentence boundaries, filters stopwords, clusters likely ASR variants, and prefers terms supported by multiple transcripts
3. **Ranks co-occurring pairs** — scans overlapping 50-word windows (25-word stride) without crossing source or sentence boundaries; pairs need support in at least two transcripts and are ranked with source-length-normalized TF-IDF-style salience plus co-window/source support
4. **Runs scoped NEAR/N probes** — turns ranked pairs into `"entity1" NEAR/15 "entity2"` searches; it retains a title constraint when the initial title stage proved usable, otherwise it applies the displayed passage-level topic relevance filter
5. **Stops with visible budgets** — downloads at most 3 new discoveries and defers the lower-ranked query tail once that capacity is filled. If an over-threshold query's returned sample contains zero new scoped candidates, Filmot labels it `broad_sampled`, says it is not a global zero, stops the tail, and prints the exact constrained `filmot search` follow-up

**Why this is powerful:** Your initial search finds videos explicitly about your topic. The probe phase finds videos that discuss the *relationships within* your topic—angles, connections, and context your original search missed—without automatically feeding its own discoveries back into the next frontier.

An empty probe frontier is explicit. If the eligible seeds produce no
sufficiently specific terms, Filmot reports and logs `no_candidate_terms`; if
terms exist but no pair meets cross-source/co-window support, it records
`no_cross_source_pairs`. Both terminal outcomes run zero probe queries. They
describe the lexical extraction frontier, not the absence of a semantic
relationship in the source material.

```bash
# Example output:
# Probing key relationships from 8 transcripts...
#   Entities: abu dhabi, donald trump, zelensky, elections, donbass, territory...
#   Probe 1: "donald trump" NEAR/15 "vladimir putin" (co-windows:8; sources:3; scope:title="...") → 115 API results
#   Probe 2: "moscow" NEAR/15 "sanctions" (co-windows:6; sources:2; scope:topic relevance post-filter) → 198 API results
#   Downloading 3 probe discoveries...
#     ✓ Russia Ukraine Ceasefire Deal | Zelensky and Europe Prepare (probe)
```

---

## Video compilations

Use `compile` to turn exact-phrase subtitle matches into contextual video
clips. It quotes the phrase for Filmot automatically; pass ordinary text,
without `NEAR/N` or `OR` operators:

```bash
# Search once and inspect the editable plan before any media work
filmot compile "there is no silver bullet" --pages 1 --max-clips 10 --dry-run --output exports/compilation.mp4 --raw

# Render or resume the plan without repeating the search
filmot compile --resume exports/compilation.plan.json --output exports/compilation.mp4 --raw
```

Keep the plan as the selection record. Its clips preserve the original match
timestamps, timing basis, text, source IDs, and requested context windows.
Reorder or remove clips, adjust their `start_seconds`/`end_seconds`, or supply
a local `source_path` before resuming. Do not reconstruct clip times from
pretty-printed timestamps or YouTube links, which can discard fractions or
point to the first context line instead of the match.

`--max-clips` limits merged windows, not API requests; `--pages` bounds the
search. Automatic and manual subtitles are separate search modes. The plan
describes the retrieved index slice and its warnings, not exhaustive YouTube
coverage. Subtitle-derived boundaries remain approximate even when FFmpeg
cuts precisely at the requested time.

Inspect `_filmot.status` and the per-clip failures in raw output. A partial
compilation can contain valid clips while omitting unavailable sources. Keep
the `.sources.json` sidecar with the MP4 so original source times remain
available; use the saved plan to retry. Media processing caches full source
videos, so context duration is not a download-size limit. Setup, artifact
contracts, and recovery details are in [Video compilations](docs/COMPILATIONS.md).

## Search Command

### Basic Search

```bash
filmot search "your query" --full --lang en
```

Use `--full` when you need all non-duplicate hit snippets returned for
displayed videos on the candidate pages already fetched. It removes the normal
per-video hit cap, but repeated duplicate segments may still be collapsed and
it does not fetch additional pages. Add `--lang en` for English videos.

### Key Search Options

| Option | Description | Example |
|--------|-------------|---------|
| `--min-matches N` | Only show videos with N+ subtitle matches | `--min-matches 3` |
| `--sort density` | Sort fetched candidates by matches-per-minute (client-side; not a global credibility score) | `--sort density` |
| `--pages N` / `--candidate-pool N` | Widen or cap the candidates considered by client-side ranking | `--pages 3 --candidate-pool 120` |
| `--limit N` / `--max-hits N` | Bound displayed videos and per-video hit details independently | `--limit 20 --max-hits 5` |
| `--dedupe` | Skip matching first-500-character transcript fingerprints during bulk download | `--dedupe` |
| `--title TEXT` | Filter by video title (supports operators) | `--title "fusion energy"` |
| `--min-views N` | Minimum view count | `--min-views 10000` |
| `--bulk-download TOPIC:N` | Download top N transcripts to library | `--bulk-download fusion:10` |
| `--start-date` / `--end-date` | Date range filter (yyyy-mm-dd) | `--start-date 2026-01-01` |
| `--sort` | Sort: `viewcount`, `likecount`, `uploaddate`, `duration`, `chanrank`, `id`, `density` | `--sort viewcount` |
| `--context N` | Characters of context per side in snippets (raise for fuller quotes) | `--context 120` |
| `--channel TEXT` | Resolve and display matching channel IDs; fail closed if none resolve | `--channel "Primary Lab"` |
| `--session NAME` | Route this search event to a named investigation | `--session robin-ai-scientist` |

Search-session routing precedence is explicit `--session`, then
`FILMOT_SESSION`, then the TOPIC parsed from `--bulk-download TOPIC[:N]`, then
the current date. The session only chooses the activity ledger; it does not
change query scope or the transcript-library topic.

### Reading the results (signals built into the display)

Every result surfaces navigation and heuristic signals inline, so you can triage at read speed:

- **Timestamped deep links** — the `Video:` URL and every match link jump straight to the moment (`&t=312s`), not 0:00. Click the hit, land on the sentence.
- **Engagement ratio** — `Engagement: 0.7%` (likes/views) next to the view count. It can help prioritize inspection, but does not establish expertise, independence, credibility, or truth.
- **Echo warning** — if result snippets share near-identical phrasing, they're tagged `[echo#N]` and a warning prints up top. This is an advisory reuse/common-lineage signal, not proof of copying, dependence, credibility, falsity, or truth. Use `library echoes` on the full saved transcripts before making an independence judgment.
- **Freshness note** — when your date window reaches the last few days, the tool prints a `yt-search` follow-up. Treat its index-delay estimate as a heuristic, not a guaranteed indexing schedule (guide Trap 5/7).

### Density Scoring

Search results automatically show **density scoring** — matches per minute of video. This tells you how focused a video is on your topic:

```
Matches (12): Density: 2.4/min
```

A 5-minute video with 12 matches (2.4/min) is more focused on the query than a 3-hour video with 4 matches (0.02/min). Density says nothing about truth or source authority. Unless you explicitly fetch multiple candidate pages, client-side sorting ranks only the returned page.

### Search Syntax

```bash
# Phrase search (exact words in order)
filmot search '"prompt injection"' --full --lang en

# OR search (any term)
filmot search 'OpenAI|Anthropic|DeepMind' --full --lang en

# Proximity search (words within N words of each other)
filmot search '"artificial intelligence" NEAR/20 "job displacement"'

# Title + content filter (precision lever)
filmot search "cobalt" --title "deep sea mining" --min-views 10000

# Title supports operators too
filmot search "cobalt" --title 'deep sea (mining | extraction)'
```

Unquoted words use loose transcript-wide implicit AND and may be far apart:

```bash
filmot search "machine learning"                  # loose AND
filmot search '"machine learning"'                # exact phrase
filmot search '("OpenAI" | "Anthropic") "safety"' # grouped OR + AND
filmot search '"AI" NEAR/20 "job loss"'           # proximity
```

Literal phrase and `NEAR/N` searches can undercount singular/plural,
inflection, spelling, and auto-caption variants. When a strict query returns
few results, try those variants before concluding the subject is rare.

### Get Full Transcript

```bash
filmot transcript VIDEO_ID --full
```

The `--full` flag outputs continuous text optimized for AI processing.

When YouTube can't deliver a transcript (blocked routes, disabled captions, a
removed video), every transcript command falls back to Filmot's subtitle index
before any AWS fallback. `--source youtube` turns that off, and
`--source filmot` uses only the index, without contacting YouTube. The default
comes from `FILMOT_TRANSCRIPT_SOURCE`, then `auto`. In index-only mode,
`--fallback` exits with a usage error (code 2), because AWS transcribes YouTube
audio. An index lookup has the same wall-clock deadline as a YouTube route,
`FILMOT_TRANSCRIPT_ROUTE_TIMEOUT`: a slower lookup is abandoned, emits a
`route_timeout` event, and fails with `error_type: IndexTimeout`. An abandoned
lookup, including one interrupted with Ctrl+C, starts no further requests.

An index result has `source: filmot_index` and `route: filmot-index`.
`routes_tried` ends with `filmot-index`. A `transcript_index` block carries the
track `language`, `is_generated`, the snapshot `observed_at`, the
`api_provider`, and, after a fallback, `youtube_error_type`. Library saves keep
the same block in `metadata.transcript_index`; `channel-download` saves do too,
and its manifest records each video's `source`. A failed index attempt leaves the
YouTube error in place and adds a `route_errors` entry with `kind: index`.

The index cannot translate, and its segments are derived: each line ends where
the next begins, and the last ends within 10 seconds. Treat index text as a
Filmot snapshot that may predate the video's current captions.

### Search Inside a Transcript (`--grep`)

You don't have to download the whole transcript and eyeball it — `--grep` runs the **same proximity operators** (NEAR/N, OR-groups, `~N` tilde, plain substring) against a single fetched transcript and prints only the matching moments, each with a timestamped deep link:

```bash
filmot transcript VIDEO_ID --grep '"risk management" NEAR/10 "position sizing"'
filmot transcript VIDEO_ID --grep '("memory" | "context") NEAR/15 "production"'
filmot transcript VIDEO_ID --grep '"first plasma"~5'
```

This closes the search → download → grep loop inside the tool. Before using an
external transcript route, grep reuses one unambiguous language-compatible
library record only when its finite, monotonic timestamp segments reproduce
the complete stored text exactly. Equivalent copies across topics collapse;
distinct usable copies, language mismatches, text-only records, or invalid
timing fall back explicitly to the normal route ladder. Blank or malformed
proximity syntax fails preflight before local lookup, route setup, or network
access. `--grep` cannot be combined with `--save-to`, `--output`, `--full`,
`--timestamps`, `--chunk`, or `--fallback`.

Human matches show the readable timestamp and literal timestamped YouTube URL,
ready for `claims cite --at`. Raw grep returns `query`, `match_count`, and
stable `matches` rows containing `seconds`, `timestamp`, `deep_link`, and
`excerpt`. A clean miss is typed `empty`; malformed syntax is a typed
`InvalidGrepQuery` at `parse-query`, using the same evaluated outcome that is
logged.

### Save to Library

```bash
filmot transcript VIDEO_ID --full --save-to prompt-injection
```

The save retains the complete text, any available timestamped source-caption
segments, and normalized source metadata for local citations. Older text-only
records are normalized in memory with an empty segment list and are not
rewritten on read. If `--chunk` and `--timestamps` are both present, chunked
presentation wins for the terminal and plain-text export; raw/JSON output and
library saves still retain the original source segments. Bulk, pipeline, and
research library saves use the same record shape. Each save validates its
record, writes strict JSON to a unique same-directory temporary, flushes and
`fsync`s it, and atomically replaces the destination, so a failure before that
replace preserves any existing record.

Acquisition fields are nested, not top-level. Agents auditing saved files
should read `record["metadata"]["language"]`,
`record["metadata"]["is_generated"]`, and
`record["metadata"]["route"]`; Filmot-index acquisitions also retain
`metadata.transcript_index`. A parser that checks only top-level `language` or
`lang` will incorrectly report a known language as missing.

After saving, every save path looks up the new records in Filmot's index, one
`/getvideos` call per 200 videos (2 direct-API credits per call). It fills only
missing fields: unknown title and channel, description, view and like counts,
category, caption languages, license, flags, video duration, and channel details.
Metadata-search discoveries also preserve dislike counts when supplied.
`video_duration_seconds` describes the video; transcript `duration_seconds`
describes the acquired captions. Counts filled this way get Filmot's snapshot
date in `views_observed_at`. `caption_languages`
holds `automatic` and `manual` lists. An empty list means the video has none of
that kind. A missing part means Filmot's record did not say, and a later lookup
can still fill it. Partial index records (`partial_metadata: true`) often lack a
title, description, or like count, so they fill fewer fields. Each enriched record
carries a `filmot_enrichment` block with its schema, provider, cumulative filled
fields, per-field observation dates, and full-lookup receipt when available.
Filmot discovery metadata is preserved even with automatic lookup disabled.
On records with YouTube Data API metadata,
Filmot leaves the YouTube-owned fields to `yt-data`. On a record Filmot enriched
first, a later `yt-data refresh` keeps those Filmot values and lists them in
`conflict_paths`. A failed lookup never fails
the save. `transcript --raw` reports it in `_filmot.warnings`. `research --raw`
results and the logged `download` result include `filmot_metadata` counts
(`records`, `updated`, `unchanged`, `not_returned`, `failed`,
`lookup_errors`). The ledger gets one
`filmot_enrichment` event per save batch. `FILMOT_ENRICH_ON_SAVE=0` turns the
lookup off, and it is skipped when no Filmot key is configured.

### Bulk Download from Search

```bash
filmot search "prompt injection" --bulk-download prompt-injection:10 --dedupe
```

---

## Transcript Library

The library stores transcripts organized by topic/keyword. This is your persistent knowledge base.

### Library Commands

```bash
# List all topics
filmot library list

# List transcripts in a topic
filmot library list prompt-injection
filmot library list prompt-injection --raw

# Search across all saved transcripts (word-boundary by default)
filmot library search "attack vector"
filmot library search "attack vector" --topic prompt-injection --raw

# Cross-source concordance — locate passages that use the same term
filmot library compare "dark oxygen" --topic deep-sea-mining
filmot library compare "dark oxygen" --topic deep-sea-mining --raw

# Read a bounded time window from one saved copy (local only; never fetches)
filmot library read VIDEO_ID --topic deep-sea-mining --from 1:30 --to 3:00 --raw

# Advisory full-transcript shared-phrasing analysis
filmot library echoes deep-sea-mining
filmot library echoes deep-sea-mining --ngram 5 --threshold 0.5 --raw
filmot library echoes deep-sea-mining --persist

# Get combined text for LLM context
filmot library context prompt-injection

# Structured markdown with metadata headers (auto-saves to file)
filmot library context prompt-injection --format structured

# Get combined text limited to 50K chars
filmot library context prompt-injection --max-chars 50000

# Materialize into a nested path; missing parents are created
filmot library context prompt-injection --output exports/prompts/context.txt

# Show library statistics
filmot library stats

# Fill missing metadata from Filmot's index: preview, then run
filmot library enrich --dry-run --raw
filmot library enrich prompt-injection --raw
filmot library enrich --video VIDEO_ID --raw

# Assign one ambiguous legacy directory after reviewing its ownership
filmot library migrate-topic "AI 人工知能"

# Delete a transcript
filmot library delete VIDEO_ID

# Delete entire topic
filmot library delete topic-name --all
```

Inspection is deliberately quiet: `library list`, `search`, `compare`, and
`stats` never append session events. `library context` also remains read-only
when it prints to stdout; a context file write, including the structured
format's automatic save, is logged. `--output` creates missing parent
directories; parent-creation or file-write errors return the same typed
`write-output` failure, exit nonzero, and log a failed delivery.
`library echoes` never logs, even with `--persist`. Raw mode does not alter
these rules.

`library enrich [TOPIC]` repairs records saved before save-time lookups existed,
or while they were off. Default selection includes missing/older enrichment
schemas and discovery-only imports without a completed full-column lookup.
A completed lookup returning no video records `lookup_status: not_returned`
and is skipped on later default runs. Provider failures do not create or
advance a completed lookup receipt: records without one remain eligible,
while an earlier completed receipt stays intact. `lookup_at` advances on
completed full lookups even if no fields change; field observation dates
remain intact. A later discovery import does not change the last full lookup's
`lookup_status`.

`--video ID` (repeatable or comma-separated) selects exact IDs in every topic,
and `--all` rechecks completed lookups, including missing or partial
observations, without overwriting known values. `--max-videos` defaults to
1,000 unique IDs and accepts 1–10,000, including with `--all`; topic copies of
one selected ID share a lookup. `--dry-run` makes no request,
writes nothing, and logs nothing. Its `summary` reports `selected_records`,
`selected_videos`, `planned_calls`, `truncated_videos`, and `unreadable_records`. A real run adds
the outcome counts, returns one row per record (`status` is `updated`,
`unchanged`, `not_returned`, or `failed`, with `filled_fields`), and is `failed`
only when every selected record failed. Truncation adds a warning and the
omitted-ID count; it makes an otherwise completed real run `partial`, while
a truncated dry run stays `completed`.

### Library Search: Word-Boundary Matching

Library search uses **word-boundary matching** by default. This prevents false positives:

- Searching "ore" won't match "more", "before", "explore"
- Searching "patent" won't match "patents" — but **auto-fallback kicks in**

**Auto-fallback behavior:** When word-boundary search finds zero results, it automatically retries with substring matching and shows a hint:

```
No exact word matches. Showing substring matches (plurals/inflections):
```

This catches plurals, verb forms, and inflections (e.g., "patent" finds "patents", "laser" finds "lasers"). Use `--substring` flag to force substring matching from the start.

### Library Compare: Cross-Source Concordance

This is a lexical navigation tool: search for a term across saved transcripts and inspect the passages in which each source uses it. It counts text matches; it does not infer stance, agreement, contradiction, source independence, credibility, or truth.

```bash
filmot library compare "tritium" --sort density

# Output:
# Source 1: "The Future of Fusion" by Real Engineering
#   [3 mentions] Density: 1.2/min
#   "...tritium is the limiting factor in fusion power because..."
# Source 2: "Fusion Energy Explained" by Kurzgesagt
#   [1 mention] Density: 0.4/min
#   "...the fuel for fusion is deuterium and tritium, both..."
```

| Option | Description | Default |
|--------|-------------|---------|
| `--topic, -t` | Limit to specific topic | All topics |
| `--context, -c N` | Characters of context around matches | 300 |
| `--sort [mentions\|density]` | Sort by mention count or mentions-per-minute | mentions |

**Tip:** Prefer specific phrases over generic words that also occur in idioms. Use `--sort density` to find sources that use the text most intensely, then read the passages and verify factual claims against primary sources.

Raw local `search` and `compare` rows carry citation-ready excerpt details:
text and character offsets for every record, plus timestamps and YouTube deep
links when source-caption segments were saved. A legacy text-only record
remains searchable, but Filmot does not invent a timestamp it never stored;
invalid, incomplete, or text-misaligned segment timing stays untimed.

### Library Echoes: Advisory Lineage Analysis

`library echoes TOPIC` compares the complete saved transcript for every source
in that topic using Unicode-normalized word n-gram Jaccard similarity. It
defaults to 5-word shingles and a `0.5` threshold, returns every pair score,
and builds deterministic single-linkage clusters for pairs that meet the
threshold. Method v2 pins its extended Han, Kana, Bopomofo, and Hangul
tokenization ranges; metadata also records the runtime Unicode database used
for NFKC normalization and case folding.

Clusters identify phrasing worth investigating. They do not establish which
source came first, whether one copied another, whether sources are independent,
or whether a claim is true. Without `--persist`, the command is read-only.
`--persist` writes a content-addressed, non-overwriting artifact at
`.filmot_data/analysis/TOPIC/echoes-HASH.json`; its SHA-256 covers the canonical
stored payload except the self-describing hash field, and an existing file is
verified before reuse. The command still does not log.
Human rendering is capped at the 25 strongest matching pairs; `--raw` and the
artifact retain the complete pair matrix.

### Structured Context Export

For deep LLM analysis, export your library as structured markdown:

```bash
filmot library context nuclear-fusion-energy --format structured
```

This auto-saves to `{topic}-context.md` with full metadata headers:

```markdown
# Topic: nuclear-fusion-energy
## Video 1: "The Truth about Fusion" by Real Engineering
- Video ID: 73mXXJpEjRI
- Duration: 15m 32s | Views: 1,874,577
- Saved: 2026-02-11

[transcript text]

---
## Video 2: ...
```

---

## Claims and Evidence

Use the claim register after locating passages, not as an automatic fact
checker. A claim is an exact statement; every citation has a human-selected
relationship, and every verdict is an explicit human assessment.

```bash
# Add an atomic statement (default ID is stable and text-derived)
filmot claims add robin-ai-scientist \
  "Robin nominated ripasudil for testing in an AMD model"

# Cite a saved or external video at an exact moment
filmot claims cite robin-ai-scientist c-CLAIMID \
  --video VIDEO_ID --at 5:12 --relation supports \
  --excerpt "short exact source text" --secondary

# Cite a primary document and keep source text separate from analyst notes
filmot claims cite robin-ai-scientist c-CLAIMID \
  --source "https://example.org/paper" --source-kind paper \
  --relation qualifies --locator "Methods, p. 4" \
  --excerpt "short exact source text" --note "Scope limitation" \
  --primary --independence independent

# Record or supersede a human assessment
filmot claims assess robin-ai-scientist c-CLAIMID \
  --verdict mixed --confidence medium --note "Preclinical result only"

# Inspect the register or one claim
filmot claims show robin-ai-scientist
filmot claims show robin-ai-scientist c-CLAIMID --raw
```

All four subcommands accept `--raw`. Relations are `supports`, `contradicts`,
`qualifies`, `context`, `origin`, and `mentions`. Verdicts are `open`,
`supported`, `contradicted`, and `mixed`; confidence is `unknown`, `low`,
`medium`, or `high`. Use `--independence independent|echo` and
`--lineage-group` only when you have made that lineage judgment; Filmot does
not infer it from an echo cluster. `--at` requires a video and accepts finite,
non-negative seconds or the `M:SS`/`H:MM:SS` timestamps displayed by transcript
and library commands; Filmot stores canonical numeric seconds. `--video` cannot be paired with a
non-video `--source-kind` or with `--source`; one evidence event always
describes one source. `--video` accepts exactly 11 YouTube-ID characters
matching `[A-Za-z0-9_-]{11}`, not a URL, and malformed values fail before
persistence; a valid ID supplies its canonical YouTube URL.

Text-derived IDs use the recorded `utf8-ascii-whitespace/v1` method: exact
UTF-8 code points and case are preserved while ASCII whitespace is folded.
This avoids Python/Unicode-database-dependent IDs; manual IDs record `explicit`.
Evidence and assessment IDs record `canonical-json-array/v2`, which hashes an
unambiguous canonical JSON field vector. For evidence, v2 covers every
persisted identity/provenance input: claim and relation; source/kind;
video/time or document locator; excerpt and note; primary, independence, and
lineage classifications; plus title, channel, and research run. The derived
video deep link is validated separately. Strict replay validates those IDs and
the linear assessment-supersedes chain.

Claim events are strict, append-only files under
`.filmot_data/claims/TOPIC/*.json`. Persistence failures fail the command, and
a later assessment supersedes rather than erases history. Per-topic OS locks
cover each full read/check/append transaction, and every event is validated
before publication, so concurrent mutations cannot fork an assessment chain.
A successful append normally removes its publication temporary source. If the
event is durable but unlinking the temporary fails, the command surfaces the
durable destination and exact retained temporary without claiming rollback. If
publication and cleanup both fail, it reports both errors, names the exact
retained temporary, and says the destination was not confirmed. Claim
operations do not scan for or delete historical or unrelated `.tmp` leftovers.
Exact mutation retries are content-idempotent; recovery should inspect the
reported durable/not-confirmed outcome rather than infer state from the error
alone.
New events use `filmot.claim/v2` with contiguous per-topic sequence numbers.
Sequence-less `filmot.claim/v1` histories are accepted for compatibility,
ordered in memory, and never rewritten; a valid legacy history can be
continued by appending v2 events after its in-memory sequence. The v1 records
remain read-only even though the topic history remains appendable.
`add`, `cite`, and `assess` append compact session events containing IDs and
classifications but not the claim text or excerpts. `show` is read-only, does
not log, and does not create claim storage when the topic is absent.

---

## Session Ledger (resuming an investigation)

Searches, research phases, transcript/download writes, channel work, context
file writes, and compact claim mutations log to `.filmot_data/sessions/`.
Library `list`, `search`, `compare`, `stats`, stdout-only `context`, and every
`echoes` run do not log. This matters for agents: a fresh instance with no
memory of yesterday can read the ledger and resume an investigation without
polluting it merely by inspecting existing state.

`.filmot_data` is resolved from the invocation directory, so it belongs to the
active research project; set `FILMOT_DATA_DIR` when an agent must use a
different explicit project root. Do not treat proxy state as project memory.
Proxy credentials live in Filmot's per-user configuration directory, while
credential-free health and leases live in the per-user state directory.

```bash
filmot sessions                    # list all sessions (newest activity first)
filmot sessions fable-5-mythos     # replay a topic-scoped research session
filmot sessions fable-5-mythos --summary
filmot sessions fable-5-mythos --summary --raw
filmot sessions 2026-06-10         # replay a day's ad-hoc search queries
filmot sessions 2026-06-10 --raw   # one result with an events array
```

For every recorded scout request, the human summary prints a copyable command
equivalent to:

```bash
filmot yt-search "TOPIC" --days 7 --max-results 10 \
  --order relevance --show-description --raw
```

The actual query, days, maximum results, order, and request channel are taken
from that run rather than reconstructed from current defaults. Rerunning the
command searches a fresh relative `--days` window; it does not replay the
original UTC interval. For a fixed interval, use explicit `--published-after`
and `--published-before` bounds from the effective request when available.
A multi-channel local post-filter remains visible in raw provenance because
one YouTube request cannot express it.

`research <topic>` logs a run ID, `research_start`, phase checkpoints, every
selected/downloaded item, and `research_end` with completed, failed, or
interrupted status to `<topic>.jsonl`. Search routing is explicit `--session`,
then `FILMOT_SESSION`, then the TOPIC from `--bulk-download TOPIC[:N]`, then
the current date. A search interrupted before its final outcome records one
`interrupted` event; interruption after that outcome does not duplicate it.
Partial runs therefore retain enough state to inspect completed work and resume
deliberately.

`--summary` folds one named session while keeping unlike universes separate:
standalone Filmot-search API/fetched/post-filter counts, direct YouTube search
universes, staged research-search counts after their explicit gates,
selected-download and probe outcomes, unique saved transcripts, failed
attempts and unique failed videos, and claim mutations. Direct YouTube rows
stay separate from Filmot totals and record their exact UTC bounds, order,
cap, filters, pages, fetched/returned counts, enrichment/partial state,
stopping reason, and continuation availability. A
bounded provenance view links scout gates, probe queries, and saved sources to
their discovery stage/query; older probe downloads without that field say
`query not recorded` instead of guessing. Successful manual
`transcript --save-to` events are saved-source origin `manual`. Human output
says `query not recorded (manual save)`; raw provenance uses null
`origin_query` plus `provenance_status: query_not_recorded`, never inferring a
query from adjacent activity. New successful manual-save events include
best-effort title/channel display metadata; legacy events that did not record
it remain `Unknown` rather than being inferred. Each provenance section keeps
its 25 most recent rows and reports omitted counts. Scout provenance includes the effective
request, found/gated counts, and reproduction command. Bounded probe-run outcomes retain terminal
status/reason and seed, term, executed/planned/deferred query, failure, and
saved counts—including zero-query `no_candidate_terms` and
`no_cross_source_pairs` runs. Probe-query provenance preserves operational
`broad_sampled`, `deferred`, and `failed_closed` states instead of normalizing
them into misleading completed rows, with API/returned/scoped counts retained
when recorded. It does not reinterpret those numbers as one source count.
Listing, replaying, or
summarizing sessions is read-only, never logs the inspection, and does not
create project storage on an empty workspace. Malformed/unreadable ledger
records are surfaced as typed read errors: a partly readable replay/summary is
`partial`, while a session with no readable events is `failed`, never silently
reported as complete or empty.

Legacy versions collapsed non-Latin names into `uncategorized` and could strip
Unicode from mixed-script topics. Filmot never assigns those ambiguous
directories automatically. `filmot library migrate-topic TOPIC` moves the
entire derived legacy directory and cannot infer or partition ownership.
Review the displayed source and destination slugs, and confirm only when every
source file belongs to that topic. Existing destination conflicts remain in
the legacy directory and are never overwritten.

Current topic slug v1 routing uses Python's bundled Unicode database for NFKC,
case folding, and character categories. Pin the Python minor version for a
shared `.filmot_data` directory and inspect routing before upgrading it:
changes to Unicode tables can move unusual or newly assigned code points. This
behavior remains for compatibility, and `migrate-topic` does not repair such
Unicode-version drift.

`sessions NAME --raw` emits one `filmot.result/v1` object, so use
`jq '.events[]'` when you want to stream individual `filmot.event/v1` records.
`sessions NAME --summary --raw` instead exposes the derived object in
`summary`.
The `.filmot_data/sessions/*.jsonl` storage files remain newline-delimited
internally. Proxy status, refresh, and probe activity is machine state and is
therefore deliberately absent from this project ledger.

---

## Pipeline Mode

For advanced workflows, pipe Filmot or direct YouTube discovery results into
the same download command:

`download --count N` (or `-n N`) selects the first N input candidates, with a
default of 50. It slices before skipping existing records, duplicates, or
failed acquisitions, so N is not a target number of new saves. Rerunning the
same input does not advance beyond that slice; increase the count or supply a
different candidate slice to continue. Existing records are skipped rather
than refreshed.

```bash
# Search with raw output, pipe to download
filmot search "deep sea mining" --title "deep sea mining" --raw | filmot download -t deep-sea --dedupe

# Export a multi-page search, then feed the JSON file to download
filmot search-all "AI safety" --pages 5 --output results.json --format json
# Bash:
filmot download -t ai-safety --dedupe -n 20 < results.json
# PowerShell:
Get-Content -Raw results.json | filmot download -t ai-safety --dedupe -n 20

# Fresh YouTube discovery is accepted unchanged
filmot yt-search "fresh AI safety" --pages 2 --max-results 75 --raw \
  | filmot download -t ai-safety -n 20

# Exact-ID YouTube metadata is the same pipeline shape
filmot yt-video dQw4w9WgXcQ,aqz-KE-bpKQ --raw \
  | filmot download -t exact-sources -n 2

# Leading-hyphen positional IDs follow -- after every real option
filmot yt-video --raw -- -UTVQpY8alA -r_uHERwGMw

# A bounded curated playlist exposes a current-video candidate array
filmot yt-playlist PLAYLIST_ID --pages 1 --max-results 25 --raw \
  | filmot download -t curated-sources -n 10 --dedupe
```

`yt-comments --raw` and `yt-replies --raw` are intentionally absent from this
list: their top-level schemas contain neither `result`, `videos`, nor `items`,
and they cannot be piped into `download` or persisted as transcript records.

`download` checks a versioned input's `_filmot.status` before any transcript
request. It refuses failed or interrupted discovery with exit 1 instead of
turning an empty producer array into a clean download. A partial producer can
supply its usable candidates, but the source errors and continuation remain in
the download result and make it exit nonzero after processing, so a nonzero
exit can follow saved transcripts. Bare arrays and envelopes without `_filmot`,
such as the `search-all --output ... --format json` file above, are not
status-checked; that file marks incompleteness in its top-level `partial`
field. A plain shell pipeline reports only `download`'s exit status. In
unattended runs, retain the raw discovery file so its status can be checked
and its cursor can be inspected and resumed separately.

For known IDs, this is the existing arbitrary-corpus batch path: `yt-video`
batches metadata reads in groups of at most 50, and `download` acquires the
selected transcripts sequentially in candidate order. No per-ID shell loop or
separate importer is needed. Click treats a leading-hyphen positional ID as an
option unless every real option comes first, followed by `--` and then the
ID(s). For an option value, `--video=-UTVQpY8alA` is unambiguous; never place
`--` between an option and its value.

The provider-neutral boundary accepts bare candidate arrays and
`result`/`videos`/`items` envelopes, normalizes Filmot and YouTube aliases, and
preflights the complete input before any transcript request or library write.
Missing, malformed, or conflicting identities reject the batch; zero-valued
counters remain observed zeroes and unknown values remain null. Unknown native
fields survive only in a bounded, credential-scrubbed `provider_fields`
mapping. The exact decoded stdin text receives a `sha256:` discovery reference.
Each successfully saved direct-YouTube row then registers the fields owned by
that observation; a registration failure keeps the transcript, marks the
aggregate partial, and leaves explicit provenance for later lifecycle adoption.
For playlist discovery, `playlist_items` preserves curator order and item-level
provenance while the top-level `videos` array contains only distinct resources
actually returned by completed metadata calls. Only `yt-playlist` has that
pipeline array; `yt-playlists` returns playlist-shelf rows and must first hand
one playlist ID to `yt-playlist`.

For one selected video, preserve the exact discovery handoff explicitly:

```bash
filmot yt-search "fresh topic" --raw > discovery.json
filmot transcript VIDEO_ID --save-to TOPIC --discovery discovery.json
```

`--discovery` rejects an artifact whose `_filmot.status` is `failed` or
`interrupted`, selects exactly one matching ID, hashes the supplied bytes into
a `sha256:` discovery reference, and never infers metadata from adjacent
session history. New records keep the supplied metadata. On existing records,
Filmot-provider candidates use atomic fill-only enrichment. Direct-YouTube
candidates instead replace exactly the previous YouTube-owned path set: fields
omitted from the new observation are cleared, while manual or other-provider
paths are preserved and reported as conflicts. Both paths leave transcript
text, caption segments, `saved_at`, acquisition, citations, and unrelated
fields unchanged. This manual route still acquires the transcript before its
existing-record check; `yt-data refresh --video VIDEO_ID` is the metadata-only
route.

### Exact-ID metadata and saved-data maintenance

Use `yt-video` when IDs are already known. It makes only `videos.list` calls,
never acquires captions, validates/deduplicates before quota, and batches at
most 50 IDs per call:

```bash
filmot yt-video dQw4w9WgXcQ https://youtu.be/aqz-KE-bpKQ --show-description
filmot yt-video dQw4w9WgXcQ,aqz-KE-bpKQ --raw > exact-videos.json
```

Raw output is ordered by the first occurrence of each ID and contains the
credential-free request, coverage, observation/expiry timestamps, and an
`id_outcomes` row for every ID. Treat the states literally: `observed` was
returned; `not_returned` was omitted by a completed batch for an unspecified
reason; `unprocessed` never received a completed response. Earlier batches
survive a later failure. Missing counters are null and an observed zero stays
zero.

### Curated playlist discovery

Use one exact channel identity to list its public playlists, then inspect a
deliberately bounded playlist slice:

```bash
filmot yt-playlists @exact_handle --pages 1 --max-results 25 --raw \
  > playlist-shelf.json
filmot yt-playlist PLAYLIST_ID --pages 1 --max-results 25 --raw \
  > playlist-videos.json
filmot download -t curated-topic -n 10 --dedupe < playlist-videos.json
```

Both commands default to one page and 25 rows; `--pages` accepts 1–100 and
`--max-results`/`-n`/`--limit` accepts 1–5000. A playlist-shelf row is one
playlist, while a playlist row is one ordered item—not necessarily one
distinct current video.
An item can lack a usable ID, a video can appear at several positions, and a
completed `videos.list` call can omit an ID without explaining why. Preserve
those distinctions instead of treating the counts as interchangeable or
inferring deletion/privacy.

Before retries, a one-page shelf normally costs two calls (`channels.list` and
`playlists.list`); a nonempty one-page playlist normally costs three
(`playlists.list`, `playlistItems.list`, and one batched `videos.list`). Defaults
are 5/20-second connect/read timeouts and two transient retries. Raw results
expose actual `api_calls`, coverage, a stopping reason, and a copyable
`continuation.argv`; replay the opaque token only with the same identity and
bounds. All returned fields are 30-day API observations. Playlist curation is
useful discovery provenance, not proof of credibility, completeness, or source
independence.

### Transient public comment and reply inspection

Use `yt-comments` for a bounded `commentThreads.list(videoId=...)` cursor and
`yt-replies` for the independent `comments.list(parentId=...)` cursor beneath
one top-level comment. These are public API-key reads through
`YOUTUBE_API_KEY`; neither command requests OAuth access.

```bash
# VIDEO is an exact 11-character ID or supported HTTPS YouTube video URL
filmot yt-comments VIDEO --pages 1 --max-results 25

# Optional upstream order/filter and YouTube's embedded reply preview
filmot yt-comments VIDEO --order relevance --search "open question" \
  --replies preview --raw

# Use comment_threads[].top_level_comment.comment_id, not thread_id
filmot yt-replies TOP_LEVEL_COMMENT_ID --video VIDEO --raw

# Leading-hyphen option values attach with =; -- is only for positionals
filmot yt-replies TOP_LEVEL_COMMENT_ID --video=-UTVQpY8alA --raw

# A supported watch URL containing v= and lc= supplies both identities
filmot yt-replies \
  "https://www.youtube.com/watch?v=VIDEO&lc=TOP_LEVEL_COMMENT_ID"
```

Both commands default to one page, 25 retained rows, a 5-second connect
timeout, a 20-second read timeout, and two transient retries. Both accept
`--pages` from 1 through 10, `--max-results`/`-n`/`--limit` from 1 through 500,
`--page-token`, positive finite `--connect-timeout` and `--read-timeout`,
`--retries` from 0 through 5, and `--raw`. `yt-comments` additionally accepts
`--order time|relevance` (default `time`), `--search`/`--search-terms` with
1–500 non-control characters, and `--replies none|preview` (default `none`).
`yt-replies --video` is optional exact video ID/URL context for canonical
links; a comment URL can supply the same context, and conflicting identities
fail before quota use.

The thread ID and nested top-level comment ID are different resource
identities. Embedded `replies` are only a preview, never an automatic fan-out.
`reply_coverage.status=all_observed_at_response` means the valid preview count
equaled YouTube's reported total in that one response; `subset`, `unknown`, or
`inconsistent` is not complete. Even an observed-complete preview can change.
Use the nested top-level comment ID with `yt-replies`, then follow that reply
cursor's own continuations.

`--search` is YouTube's upstream `searchTerms` filter, not a local full-corpus
scan, and Filmot has no automatic local fallback. If it fails, an unfiltered
retry is a different bounded request. A local regex over 30 fetched threads
can cover only those 30 top-level rows and any requested embedded previews;
it says nothing about unseen pages or replies that require `yt-replies`.
Record the fetched-row budget and continuation with any local finding, and do
not turn zero local matches into a whole-discussion absence claim.

Filmot conservatively estimates one regular YouTube Data API quota unit for
each `commentThreads.list` or `comments.list` HTTP attempt. A page asks for at
most 100 rows. Retries are new attempts, so `api_calls.total` includes them and
`quota` reports
`units_per_request=1`, `estimated_units=api_calls.total`, and
`accounting=attempts_conservative`. This is conservative request accounting,
not a query of the project's remaining quota.

Raw output is a flat `filmot.result/v1` mapping. The exact `yt-comments` keys
are `provider`, `video_id`, `comment_threads`, `replies_mode`, `availability`,
`request`, `coverage`, `api_calls`, `quota`, `continuation`, `observed_at`,
`expires_at`, and `_filmot`. The exact `yt-replies` keys are `provider`,
`parent_comment_id`, `video_id`, `replies`, `request`, `coverage`, `api_calls`,
`quota`, `continuation`, `observed_at`, `expires_at`, and `_filmot`.
`_filmot` contains `schema`, `command`, `status`, `errors`, and `warnings`.

The shared nested accounting shapes are exact:

- `coverage`: `pages_attempted`, `pages_fetched`, `rows_seen`, `returned`,
  `duplicates_skipped`, `malformed_items_skipped`,
  `unexpected_scope_skipped`, `next_page_token`, `page_info`,
  `reported_total`, `stopping_reason`, `api_attempts`, `api_calls`, and
  `partial`; `page_info` contains `reported_total` and `results_per_page`.
  Thread coverage also has `embedded_replies_seen`,
  `embedded_replies_returned`, `embedded_replies_malformed`,
  `embedded_replies_wrong_parent`, and `embedded_replies_duplicates`.
- `availability` (threads only): `status` (`available` or `disabled`), `reason`,
  and `http_status`; the typed disabled state is
  `reason=commentsDisabled`, `http_status=403`.
- `api_calls`: `comment_threads`, `comments`, and `total`; `quota`:
  `units_per_request`, `estimated_units`, and `accounting`.
- `continuation`: `available`, `next_page_token`, endpoint-specific
  `token_kind` (`comment_threads` or `comments`), and a reproducible `argv`
  list. Replay the opaque token only with the same identity, filters, and
  budgets; generated continuations and the human reply drill-down preserve the
  active named session. Token pagination is not an immutable snapshot.

The exact thread `request` keys are `video_id`, `video_url`, `requested_at`,
`order`, `search_terms`, `reply_mode`, `parts`, `text_format`, `max_pages`,
`max_results`, `page_token`, `page_budget`, `result_budget`, `timeout`,
`retries`, and `retry_backoff_seconds`. The exact reply `request` keys are
`parent_comment_id`, `video_id`, `video_id_source`, `requested_at`, `parts`,
`text_format`, `max_pages`, `max_results`, `page_token`, `page_budget`,
`result_budget`, `timeout`, `retries`, and `retry_backoff_seconds`. `timeout`
contains `connect_seconds` and `read_seconds`. Thread rows contain `thread_id`, `video_id`,
`associated_channel_id`, `can_reply`, `is_public`, `total_reply_count`,
`top_level_comment`, `embedded_replies`, `reply_coverage`, `replies_complete`,
`observed_at`, `expires_at`, and `provider`; `reply_coverage` contains `mode`,
`returned`, `reported_total`, and `status`. A comment/reply row contains
`comment_id`, `parent_comment_id`, `video_id`, `video_id_source`,
`associated_channel_id`, `author_channel_id`, `author_display_name`,
`text_display`, `like_count`, `can_rate`, `viewer_rating`,
`moderation_status`, `published_at`, `updated_at`, `canonical_url`,
`observed_at`, `expires_at`, and `provider`. Null and observed zero remain
distinct. `text_display` is YouTube's displayed plain text, not a claim that it
is the author's original input; treat all public strings as untrusted. Human
rendering neutralizes bidi/Unicode format and terminal controls, collapses
metadata newlines, and pads public text against label impersonation; raw output
is unchanged.

Status is literal. A complete nonempty cursor slice is `completed`; a clean
zero-row cursor is `empty`. First-page `commentsDisabled` is successful
`skipped`; the same condition on a later page is terminal, preserves earlier
rows as `partial`, and exposes no continuation. Any other
first-page request or malformed-response failure is `failed`; a later-page
failure preserves usable rows as `partial` and retains a safe resumable token
when one exists. Invalid/repeated response tokens and skipped malformed,
duplicate, or wrong-scope rows are partial. An expected embedded-reply
`subset` alone is a coverage warning, not a partial thread result.

These result shapes deliberately omit top-level `result`, `videos`, and
`items`, so `filmot download` rejects them. Filmot does not save comments in
the transcript library, refresh them through `yt-data`, or run a background
refresh/purge scheduler. Raw files are non-authorized, mutable YouTube API data:
refresh or delete every saved copy within 30 days of `observed_at`, no later
than `expires_at`.

The session ledger keeps invocation controls and presence booleans, coarse
result status and safe static diagnostics, plus API-attempt/quota telemetry.
Every discussion event says `transient_result_persisted=false`. It never keeps
video, thread, comment, parent, author, or channel identities; search or comment
text; response rows or counts; coverage; availability; continuation state; or
page tokens. Do not describe comments, likes, order, or reply counts as
corroboration, consensus, authority, or a representative audience measure.
Filmot intentionally performs no sentiment analysis, author profiling or
sensitive-trait inference, and no derived engagement metrics.

Deterministic provider/CLI coverage and a bounded live thread → reply → emitted
continuation drive are complete. Future YouTube endpoint priorities and
OAuth/policy boundaries belong in [YOUTUBE_ROADMAP.md](docs/YOUTUBE_ROADMAP.md).

### Saved-data maintenance

Audit and maintain direct-YouTube fields after they enter the transcript
library:

```bash
# Quiet, offline inventory
filmot yt-data status --expired --raw

# Default refresh/purge scope is expired saved copies
filmot yt-data refresh --dry-run --raw
filmot yt-data refresh
filmot yt-data purge --dry-run --raw
filmot yt-data purge --yes

# Exact IDs cover every topic copy unless --topic narrows them
filmot yt-data refresh --video dQw4w9WgXcQ,aqz-KE-bpKQ --max-videos 100

# Explicitly widen to current and unmanaged records
filmot yt-data refresh --all --max-videos 500
filmot yt-data purge --all --max-records 5000 --yes
```

`status` uses no key or network, classifies each record copy as current,
expired, or unmanaged, and surfaces invalid records separately. Refresh
fetches each unique ID once, then atomically updates each topic copy. It removes the previous exact owned-path
set before applying the returned observation, preserving unowned values.
`not_returned` clears previous owned data without inferring availability;
`unprocessed` performs no mutation and cannot extend expiry. Purge is offline,
confirmation-gated, and deletes only owned API paths—not transcripts,
segments, citations, acquisition, or manual/other-provider metadata. Dry runs
make no API calls or writes. Multi-record work is atomic per record, not as one
transaction.

---

## The Full Research Workflow (Step by Step)

If you want more control than `filmot research`, here's the manual workflow:

### Step 1: Research Command (Fastest Path)
```bash
filmot research "solid state batteries" --depth 15 --dedupe --min-matches 2 --sort density
```

### Step 2: Explore What You Have
```bash
# See what was saved
filmot library list solid-state-batteries

# Library stats
filmot library stats
```

### Step 3: Locate Claim-Bearing Passages
```bash
# Find every saved passage using these exact terms, then inspect and verify it
filmot library compare "energy density" --sort density
filmot library compare "Toyota" --sort density
filmot library compare "safety" --sort density
filmot library compare "cost" --sort density
```

### Step 4: Targeted Follow-Up Search
```bash
# Found a specific claim? Search more broadly
filmot search '"solid state battery" breakthrough' --min-views 10000 --sort density --min-matches 3

# Get a specific video's full transcript
filmot transcript VIDEO_ID --full
```

### Step 5: Export for Deep Analysis
```bash
# Structured markdown with metadata (auto-saves to file)
filmot library context solid-state-batteries --format structured

# Plain text with char limit
filmot library context solid-state-batteries --max-chars 100000 -o context.txt
```

---

## Search Syntax That Actually Works

### 1. Phrase Search (Most Useful)
```bash
filmot search '"prompt injection"' --full --lang en
```
Note: Use single quotes around the entire query to preserve inner double quotes in shell.

### 2. OR Search with Pipe
```bash
filmot search 'OpenAI|Anthropic|DeepMind' --full --lang en
```

### 3. Combined Phrases with OR
```bash
filmot search '"Tesla Optimus"|"Boston Dynamics"|"Figure AI"' --full --lang en
```

### 4. Date Filtering (Critical for Current Events)
```bash
filmot search '"prompt injection"' --start-date 2025-12-01 --end-date 2026-02-01 --full --lang en
```

### 5. Proximity Search (The Killer Feature)
```bash
filmot search '"artificial intelligence" NEAR/20 "job displacement"' --full
```
Finds moments where two concepts are discussed together, not just videos containing both words.

### 6. Title Filtering (Precision Lever)
```bash
filmot search 'security' --title "CES 2026" --full --lang en
```
Title supports operators: `--title 'deep sea (mining | extraction)'`

### 7. Channel Filtering
```bash
# Search specific channel by ID
filmot search 'AI safety' --channel-id UCxxxxxx --full --lang en

# Search multiple channels (comma-delimited)
filmot search 'AI safety' --channel-id UCxxxxxx,UCyyyyyy --full --lang en

# Find top channels discussing a topic
filmot search 'machine learning' --channel "programming" --channel-count 5 --full
```

### 8. View/Duration Filtering
```bash
# Popular content
filmot search 'prompt injection' --min-views 100000 --sort viewcount --full

# Long-form deep dives (30+ minutes)
filmot search 'humanoid robots' --min-duration 1800 --full

# Short explainers (under 10 minutes)
filmot search 'prompt injection' --max-duration 600 --full
```

### 9. Title Search for Proper Nouns (Critical!)
Phonetic transcription doesn't reliably capture proper nouns or brand names. Use generic transcript terms combined with `--title`:

```bash
# WRONG: Direct search often returns nothing
filmot search "clawdbot" --full

# RIGHT: Search generic terms, filter by title
filmot search 'AI|robot|open source' --title "clawdbot" --full
```

---

## Multilingual Search

Filmot can search indexed transcripts across Latin, Devanagari, Cyrillic, CJK,
Arabic, Hebrew, Hangul, and other scripts. Coverage and accepted language tags
depend on the indexed captions and provider route.

### Language Compatibility

| Language | Script | `--lang` code | Notes |
|----------|--------|---------------|--------------|
| English | Latin | `en` | Language-filter example |
| Spanish | Latin | `es` | Language-filter example |
| German | Latin | `de` | Queries can include umlauts |
| Hindi | Devanagari | `hi` | Queries can mix scripts |
| Russian | Cyrillic | `ru` | Language-filter example |
| Japanese | CJK | `ja` | Language-filter example |
| Korean | Hangul | `ko` | Language-filter example |
| Arabic | Arabic | `ar` | Right-to-left text |
| Hebrew | Hebrew | `iw` | Legacy-code troubleshooting example |
| Chinese | CJK | omit `--lang` | Unfiltered troubleshooting example |

### Key Gotchas

1. **Hebrew language tags**: Earlier project observations on some provider routes returned matches with the legacy `iw` code where `he` did not. If a filtered query misses expected results, compare `--lang iw` and an unfiltered query. This is a historical workaround, not a universal claim that `he` returns zero.

2. **Chinese language filters**: Earlier observations found Chinese queries with matches when unfiltered but none with `zh` or `zh-Hans`. Compare an unfiltered query when troubleshooting; current behavior depends on provider coverage and indexed tags.

3. **CJK ASR tokenization**: Some Chinese/Japanese auto-captions insert spaces between characters. Inspect the returned text when a phrase does not match as expected.

4. **RTL scripts**: Arabic and Hebrew queries are supported as text. Terminal rendering and excerpt readability depend on the terminal and returned caption text.

5. **When in doubt, omit `--lang`**: If a language code isn't returning results, remove the `--lang` filter. The API will match your query characters in any transcript regardless of language tag.

6. **Cyrillic query troubleshooting**: Earlier sessions observed server errors for `искусственный интеллект` with `--sort uploaddate`. This does not establish a current limitation or its cause. Compare a shorter query such as `нейросеть` or `ИИ`, or omit sorting, to isolate a failing request.

7. **Russian AI vocabulary**: Russians say `нейросеть` (neural network) as the everyday term for AI tools — not just the formal `искусственный интеллект`. Search both for comprehensive results.

8. **Hindi and English vocabulary**: Hindi captions can mix Devanagari and English. Compare `कृत्रिम बुद्धिमत्ता` with `"AI" --lang hi` to explore both vocabularies.

### Examples

```bash
# Spanish
filmot search "inteligencia artificial" --lang es --full

# Japanese
filmot search "人工知能" --lang ja --full

# Hebrew: legacy-code workaround observed on some provider routes
filmot search "בינה מלאכותית" --lang iw --full

# Chinese: compare an unfiltered query when language filtering misses results
filmot search "人工智能" --full

# Arabic
filmot search "الذكاء الاصطناعي" --lang ar --full

# Korean
filmot search "인공지능" --lang ko --full

# Hindi (Devanagari — standard ISO code)
filmot search "कृत्रिम बुद्धिमत्ता" --lang hi --full

# Russian (Cyrillic — standard ISO code)
filmot search "нейросеть" --lang ru --full

# Multilingual research workflow
filmot research "人工知能" --lang ja --depth 10 --dedupe --sort density
```

Search language and transcript acquisition are separate decisions. Discovery
metadata does not select a caption track. When transcript `--lang` is omitted,
the route prefers `en`, `en-US`, then `en-GB`; `--lang auto` has no special
meaning. Request the known source language explicitly:

```bash
filmot transcript --lang de --save-to german-sources JCZb0dAqgC4
filmot yt-video ID1,ID2 --raw | filmot download -t spanish-sources --lang es -n 2
```

If the YouTube route lacks the requested track, it can translate the first
translatable track into the requested base language. Filmot's subtitle-index
route cannot translate and must find an indexed matching language. Inspect and
save the resolved `metadata.language`, `metadata.is_generated`, and
`metadata.route` instead of treating an audio-language discovery hint as
caption provenance.

---

## Practical Tips

### Tip 1: Use `--dedupe` When Repackaging Is Likely
Many YouTube channels repackage the same content. `--dedupe` hashes the first
500 characters of each transcript and skips matching fingerprints. It is an
exact prefix check, not semantic near-duplicate or lineage analysis; use
`library echoes` separately when shared phrasing matters.

### Tip 2: `--sort density` Over `--sort viewcount`
Default sort is by views, which biases toward popular channels over focused content. `--sort density` (matches per minute) finds the videos most intensely focused on your topic.

### Tip 3: `--min-matches` Cuts Noise
A video with 1 passing mention is rarely useful. `--min-matches 2` or `--min-matches 3` ensures videos have substantial coverage of your query.

### Tip 4: Library Compare Is a Concordance
After building a library on a topic, use `library compare` to navigate every source that uses a term or exact phrase. The command surfaces passages for human or agent review; it does not establish agreement, contradiction, or truth by itself.

### Tip 5: Auto-Fallback Handles Plurals
Library search uses word-boundary matching but automatically falls back to substring matching when no exact matches are found. You don't need to worry about searching "patent" vs "patents".

### Tip 6: Structured Context for Long Analysis
`--format structured` creates well-organized markdown with video metadata headers. It auto-saves to a file so you don't dump 100KB+ to stdout.

### Tip 7: Disambiguate Colliding Vocabulary
Generic terminology can cross domains: "circuit tracing" also finds electricians, "induction heads" finds engine parts, and "Vera Rubin" can mean an observatory or Nvidia architecture. Anchor ambiguous phrases with a domain term using `NEAR/N`, then narrow with `--title`, `--category`, or an explicitly resolved channel.

### Tip 8: Conference Talks Are Gold
```bash
filmot search '"CES 2026"|"39C3"|"DEF CON"' --full --lang en
```

### Tip 9: Manual vs Auto Subtitles
Use `--manual-subs` for manually uploaded subtitles (higher quality, less coverage). Default searches auto-generated subtitles (wider coverage). Cannot search both in the same request.

### Tip 10: Non-English Language Codes
Start with language codes such as `es`, `de`, `ja`, `ko`, `ar`, `hi`, or `ru`.
Historical Hebrew/Chinese troubleshooting observations favored `iw` or an
unfiltered query on some routes; they do not establish current universal
restrictions. Compare filters and shorter query variants when a request
fails. See [Multilingual search](#multilingual-search) for the caveats.

### Tip 11: Pipe to Select-Object for Long Output
```powershell
filmot transcript VIDEO_ID --full 2>&1 | Select-Object -First 200
```

---

## Common Research Patterns

### Pattern 1: Full Topic Research (Recommended)
```bash
# One command does it all (balanced sort + min-matches 2 are defaults)
filmot research "brain-computer interfaces" --depth 15 --dedupe

# Then explore
filmot library compare "Neuralink" --sort density
filmot library compare "safety" --sort density
filmot library context brain-computer-interfaces --format structured
```

### Pattern 2: Recent vs. Evergreen YouTube Discovery
```bash
# research command auto-scouts YouTube for latest uploads
filmot research "TOPIC" --scout-days 3 --depth 10

# Or manually: preserve a reusable discovery artifact, then search Filmot depth
filmot yt-search "TOPIC" --days 3 --max-results 10 \
  --order relevance --show-description --raw > discovery.json
filmot search 'TOPIC' --start-date 2026-01-01 --end-date 2026-02-01 --full --lang en
filmot transcript VIDEO_ID --save-to TOPIC --discovery discovery.json

# For older/evergreen discovery, replace the relative default with a lower bound
filmot yt-search "TOPIC" --published-after 2010-01-01 \
  --order relevance --limit 25 --raw > evergreen-discovery.json
```

**Key insight:** Filmot indexing can lag new uploads. For same-day events,
`yt-search` or the research scout can find recent public YouTube videos whose
transcripts are not yet indexed. Use `--scout-days 1` to narrow that relative
window; discovery does not guarantee transcript availability.

Direct `yt-search` defaults to the last 7 days, date order, 25 distinct
results, one page, and public metadata enrichment; an explicit
`--published-after` replaces that relative lower bound. The research scout uses
and records relevance order with 10. There is no `--all-time` mode: an early
explicit lower date is a broad bounded search, not proof of complete YouTube
coverage. Widen explicitly with `--pages` (maximum 10) and
`--max-results`/`-n`/`--limit` (maximum 500), or resume an opaque continuation with
`--page-token`. Each page is another search quota call. Exact RFC3339
`--published-after`/`--published-before` values freeze the time scope;
relative `--days` does not. A date-only `--published-before` includes that UTC
date by sending the next UTC midnight because the API upper bound is exclusive.
Replay a continuation token only with the exact emitted bounds and filters.
Human empty-result output reports the effective UTC bounds. In raw output,
read them from `request`; a clean empty initial result under the implicit seven-day
window also carries a warning that suggests explicit bounds or relaxed
filters.

`yt-search --raw` returns one `filmot.result/v1` object with `videos`, the
credential-free effective `request`, `coverage`, and optional `enrichment`.
Treat the API total as approximate and use the recorded `next_page_token` and
`stopping_reason`, not that total, for coverage decisions. A first-page failure
fails; a later-page or optional detail failure preserves earlier discovery and
returns `partial`. Missing counters are null, not zero. Enriched metadata is a
time-stamped observation with a 30-day expiry. Exported JSON is not maintained
automatically. Direct-YouTube fields saved in the transcript library can be
inspected and explicitly refreshed or purged with `yt-data`; scheduling
remains the operator's responsibility. See [YouTube Data API
behavior](docs/YOUTUBE_API.md).

Add `--transcript` (and optionally
`--transcript-query`) to attach the same per-video `transcript_search` object to
each video in human and raw mode: `query`, `status`, `match_count`, `matches`,
and available language/generation metadata. The transcript query is a
case-insensitive segment substring, not `NEAR/N`. One transcript failure does not
discard the YouTube discoveries; it produces a typed `transcript-search`
error, marks that video's nested result `failed`, and makes the command
`partial`.

When a search is unnecessary because the IDs are already known, use
`yt-video IDS... --raw`. It performs batched exact-ID `videos.list` reads and
returns one ordered, pipeline-compatible result with per-ID
`observed`/`not_returned`/`unprocessed` coverage.

For a curated research path, run `yt-playlists CHANNEL` with an exact channel
ID, handle, or canonical URL. Then pass one returned ID as the `PLAYLIST`
argument to `yt-playlist`. The latter returns ordered `playlist_items`, a
pipeline-safe `videos` projection enriched once per distinct ID, explicit page/result
budgets, API-call accounting, partial-failure state, and an opaque continuation
token. Resume only with the same identity and bounds. Do not infer deletion or
privacy from an ID-less or omitted item, and treat all returned YouTube
metadata as a 30-day observation. Playlist URL input is canonicalized before
it reaches result metadata, so unrelated query parameters do not become
research provenance. Python agents may use
`filmot.youtube_resources.get_playlist_detailed()` and
`list_channel_playlists_detailed()` for the same provider contracts.

### Pattern 3: Deep Discovery (Probe)
```bash
# Full pipeline: scout latest, search transcripts, auto-probe for connections
filmot research "TOPIC" --probe --depth 12 --dedupe

# Then explore what the probe found
filmot library compare "entity from probe" --topic TOPIC
filmot library search "new angle" --topic TOPIC
```

The `--probe` flag is a bounded discovery move. It mines eligible
selected/manual transcripts for entity relationships, auto-generates scoped
NEAR/N searches, and downloads up to three discoveries without recursively
using automatic scout/probe frontier records as new seeds.

### Pattern 3b: Channel Corpus Mining (Deep Knowledge Base)

Enumerate a channel's uploads playlist, download available transcripts, and
mine that local corpus offline. Private/deleted videos, unavailable captions,
malformed playlist rows, and later upstream changes can leave gaps.

```bash
# 1. Enumerate a bounded slice and download available transcripts
filmot channel-download @exact_handle --workers 4
# Equivalent exact forms: a 24-character UC... ID or canonical
# https://[www.]youtube.com/channel/UC... or
# https://[www.]youtube.com/@handle URL

# Tighten the default 10-page / 500-upload API budget
filmot channel-download @exact_handle --pages 2 --max-results 75 --workers 4

# If the result prints a continuation, follow its exact opaque token
filmot channel-download @exact_handle --page-token PAGE_TOKEN \
  --pages 2 --max-results 75 --workers 4

# 2. Check accumulated corpus status
filmot channel-status

# 3. Mine the corpus — plain text, NEAR/N, and tilde proximity all work
filmot channel-search chat-with-traders "blew up"
filmot channel-search chat-with-traders '"risk management" NEAR/10 "position sizing"'
filmot channel-search chat-with-traders '("risk" | "drawdown") NEAR/10 ("position" | "sizing")'
filmot channel-search chat-with-traders '"revenge trading"~5'

# 4. Compare patterns across channels
filmot channel-search excess-returns "blew up"
filmot channel-search excess-returns '"risk management" NEAR/10 "position sizing"'
```

`channel-download` does not resolve arbitrary display names. `/c/` and
`/user/` URLs and URLs with query/fragment components are rejected too. If you
only know a name, run `filmot channels "display name"`, inspect the returned
identity, and pass its exact `UC...` ID or `@handle`. The command records the
requested reference separately from the resolved canonical channel ID.

Enumeration uses the channel's uploads playlist, retains available playlist,
owner, publication, privacy, locale, statistics, and topic metadata, and
guards repeated page tokens. The default slice is at most 10 pages and 500
distinct uploads; `--pages` accepts 1–100 and `--max-results` accepts 1–5000.
`--limit` applies after that bounded enumeration and is not an API budget.

If a next page exists, the typed/logged outcome includes a continuation object
and human output prints a copyable `--page-token` command. A later-page failure
keeps prior rows, marks enumeration partial, continues to their transcript
downloads, and retains the retry token; the aggregate also accounts for
download failures/interruption. A first-page failure writes no new checkpoint or transcript;
an explicitly requested `--fresh` reset has already happened by then. Re-run a
slice to resume pending transcript items, or use its continuation to add the
next identities. `--fresh` cannot accompany `--page-token`.

The manifest's latest compact `filmot.youtube-upload-enumeration/v1` checkpoint records
the credential-free request, page/API/item and row-quality coverage, stopping
reason, next token, partial state, and 30-day `observed_at`/`expires_at` window.
It is an inspection/replay checkpoint, not an automatic expiry refresh/purge.
Library integrations can call `enumerate_uploads_detailed()` directly for the
same bounded envelope and a cooperative pre-page `cancel_check`.

**Proximity terms match whole words.** `"account"` will not match "accounts" or "accountability" — add explicit alternatives for inflections: `("account" | "accounts")`. Terms must be double-quoted; unquoted operands like `risk NEAR/10 position` are rejected with an error explaining the supported forms.

**When to use this over `filmot search`:**
- You want to mine a **specific channel's downloaded corpus broadly** (not just videos that match a query)
- You need **offline search** — no API calls, no rate limits, no quota
- You want **cross-channel comparisons** — run the same query across different corpora
- You're building a knowledge base for an agent to reason over

**Channel search supports the same proximity operators as the API:**

| Operator | Syntax | Example |
|----------|--------|---------|
| Plain | `"text"` | `"Sharpe ratio"` |
| NEAR/N | `"phrase1" NEAR/N "phrase2"` or `("a" \| "b") NEAR/N ("c" \| "d")` | `'"risk" NEAR/10 "sizing"'` |
| Tilde | `"word1 word2"~N` | `'"blew up account"~5'` |

Use grouped OR for proximity queries. Do not put `|` inside a quoted NEAR operand like `"risk|drawdown" NEAR/10 "position"`.

### Pattern 3c: Channel Intelligence from Filmot's Index

Profile a channel and list its indexed videos without a YouTube Data API key.
Both commands use the direct Filmot API (`FILMOT_API_KEY`) and accept UC IDs,
`@handles`, and canonical channel URLs, also comma-separated. Each `@handle`
costs one channel search and resolves only on an exact handle match; otherwise
the result fails with `ChannelNotFound` at stage `resolve-channel`. More than
20 channels (`channel`) or 10 (`channel-videos`) fails with `TooManyChannels`
before any further handle is looked up.

```bash
# Profile and counts (1 credit); groups add detail
filmot channel @exact_handle --raw
filmot channel UC... --growth --words --raw              # still 1 credit
filmot channel UC... --stats --monthly --since 2026-01-01 --raw   # 3 credits

# Indexed videos, newest first (3 credits per page), then transcripts
filmot channel-videos @exact_handle --count 100 --raw | filmot download -t TOPIC --count 100
filmot channel-videos UC... --count 100 --page 2 --raw
```

`channel` raw data holds `requested` (each `reference`, its `channel_id`, and
`resolved_by`), the upstream `channels` records, `missing` IDs Filmot doesn't
know, and the `columns`, dates, and archive flag sent. `--about`, `--growth`,
and `--words` keep the 1-credit price; `--history`, `--stats`, `--monthly`, and
`--all` cost 3. `--since`/`--until` need `--growth`, `--stats`, `--monthly`, or
`--all`, and `--include-archive` needs a video-statistics option; otherwise the
command fails with `BadParameter` instead of silently ignoring them. Counts are
Filmot snapshots, and statistics cover at most the 10,000 newest videos in the
date range.

`channel-videos` raw data holds `channels`, `count_per_channel`, `first_page`,
`pages_fetched`, `exhausted`, `next_page`, `only_with_subtitles`, and `videos`
in `/getvideos` shape, which `download` accepts. Channels times `--count` may
not exceed 200. `--pages N` stops at the first empty page; only an empty page
sets `exhausted`, because Filmot documents no other end signal, so a short
page still yields a `next_page`. A later-page failure keeps earlier videos with
status `partial`; a first-page failure fails the command. Removed videos stay
in the listing, and `download` takes their transcripts from Filmot's subtitle
index. `download` stops at its own `--count` (50 by default), so give both
sides of the pipe the same count.

### Pattern 3d: Discovery Searches

Three direct-API searches complement subtitle search. Their channel filters,
`--channel-id` and `--exclude-channels` (mutually exclusive), take UC IDs,
`@handles`, or channel URLs, comma-separated. Each handle costs one channel
search.

```bash
# Titles and metadata: 3 credits per page, 1 when scoped to 1-5 channels
filmot titles '"sqlite" wal' --min-views 10000 --sort viewcount --raw
filmot titles --channel-id @exact_handle --start-date 2026-01-01 --raw \
  | filmot download -t TOPIC

# Notable channels (~63M indexed): 1 credit per page
filmot find-channels --topics "database internals" --min-subscribers 10000 --raw

# Server-side export of subtitle matches: 5 credits per page, 1 when scoped
filmot subtitle-export '"exact phrase"' --channel-id UC... -o matches.jsonl --raw
filmot subtitle-export "topic" --channel-id @exact_handle -o corpus.zip --subtitles
```

`titles` raw data holds `query`, the `filters` sent (API parameter names),
`first_page`, `per_page`, `pages_fetched`, `exhausted`, `next_page`,
`last_page_reached`, and `videos` in `/getvideos` shape, which `download`
accepts. It needs a query or at least one filter. `find-channels` raw data
holds `filters`, the same paging fields, `max_results` (the 10,000-match
window), and `channels` in `/getchannels` record shape. They also carry
`videocount`, `avgvideoviewcount`, `avgdurationseconds`, `autolanguages`, and,
for text matches, `description`, `topiccloud`, and `matchscore`. Both stop at
the first empty page, because a short page is not a reliable end. Paging also
stops at the last page Filmot serves (500 for titles, the 10,000-match window
for channels), which sets `last_page_reached`. A first page beyond those limits
fails with `BadParameter`.

`subtitle-export` writes the file and its raw summary holds `output`,
`written`, `format`, `filters`, `rows`, `bytes`, `pages_fetched`, `exhausted`,
and `next_page`. Here a page with fewer matches than `--per-page` ends the
export, as Filmot documents. Each page must have its format's shape: a CSV
header row of column names that includes known export columns, JSON Lines rows
that are not error objects, a ZIP with `metadata.jsonl`. With no matches, nothing is written (`written: false`,
status `empty`). A later-page failure still writes the earlier pages with
status `partial`, and `next_page` is the failed page. A first-page failure, a
page of the wrong shape (`ExportFormatError`, stage `invalid-response`), or an
unwritable file (stage `write-output`) writes nothing. A body that holds a
configured key, including inside a ZIP entry, is discarded, and so is a ZIP
with an entry that cannot be read and checked. Explicit
`--channel-id` or `--exclude-channels` values that name no channel, and
`--order` with `--sort bm25match` or `channelvariety`, fail with
`BadParameter`. `--subtitles` (ZIP: one
`.srt` per video; refused for CSV) turns an export into a bulk caption
download.

### Pattern 4: Technical Deep Dive
```bash
filmot search '"CONCEPT" explained|"CONCEPT" tutorial' --full --lang en --sort density
filmot transcript VIDEO_ID --full
```

### Pattern 4: Multiple Perspectives
```bash
filmot research "TOPIC" --depth 20 --dedupe --sort density
filmot library compare "criticism" --sort density
filmot library compare "benefit" --sort density
```

### Pattern 5: Pipeline for Custom Filtering
```bash
# Raw search → custom filter → download
filmot search "your query" --raw | filmot download -t my-topic --dedupe -n 20
```

---

## Errors and Edge Cases

### "Video is unavailable"
Some videos are region-locked, deleted, or private. Move on to another source.

### No transcript available
Use AWS Transcribe fallback:
```bash
filmot transcript VIDEO_ID --fallback --full
```
Follow [AWS Transcribe setup](docs/CONFIGURATION.md#aws-transcribe-fallback)
for the `aws` Python extra, required FFmpeg/ffprobe binaries on `PATH`, and
AWS credentials, bucket, profile, and region settings. Without
`FILMOT_S3_BUCKET`, fallback stops before downloading audio.

### Filmot API providers, credits, and failover

Use [Filmot's official API](https://filmot.com/api-documentation) with
`FILMOT_API_KEY`; the CLI calls this provider `direct`. Create a key at
[Filmot API keys](https://filmot.com/api-keys). With only that key configured,
the default `auto` policy sends every Filmot request to the official API.

The legacy RapidAPI gateway (`RAPIDAPI_KEY`) remains supported for existing
subscriptions. When configured, `auto` sends subtitle search, video metadata,
and channel lookup there first, then fails over to the official API on
credential, quota, availability, server, or network failures. Direct-only
features always use the official API. Pin one
provider with `filmot --api-provider direct|rapidapi COMMAND ...` or
`FILMOT_API_PROVIDER`. Endpoint overrides (`FILMOT_API_BASE_URL`,
`RAPIDAPI_HOST`) are honored only from the process environment or the per-user
`config.env`, never a project `.env`. For a provider whose key is set, a
non-https base URL or a malformed host stops the command before any request,
with a `ProviderConfigurationError`, unless the other provider is explicitly
pinned; invalid unused-provider configuration does not block a pinned request.
A project `.env` also cannot set the per-user config location or TLS trust
variables, and its `${VAR}` references are not expanded. It cannot set
`PYTHON*` variables either. Path settings (`WEBSHARE_SESSION_FILE`,
`FILMOT_RATE_LIMIT_DB`, `FILMOT_DATA_DIR`, and the like) never expand variable
names a project `.env` added; Filmot records those in `FILMOT_PROJECT_ENV_NAMES`
for child processes. The transcript helper process starts without the current
directory on its import path. Treat any other project `.env` setting, proxies
included, as trusted configuration, and run Filmot only in directories you
trust.

Budget direct credits deliberately. They come from a monthly allowance. An
unscoped subtitle-search page costs 5 credits, but only 1 when `--channel-id`
names one to five channels, so scope searches to known channels when the
question allows it. `channel` costs 1 credit, or 3 with history or video
statistics, and `channel-videos` costs 3 per page. `titles` costs 3 per page
and `subtitle-export` 5, each 1 when scoped to one to five channels;
`find-channels` costs 1 per page. Every command that used the
API prints a `Filmot API:` line on stderr, and `--raw` results carry the same
details under `_filmot.api`:
credits charged and remaining, plan requests remaining, cache hits, and
`failovers` showing which provider actually served each failed-over route.

Error results name the provider and an `error_type`:

- `FilmotQuotaExhausted`: credits or plan quota are gone. Stop issuing Filmot
  requests until `quota.reset_at`; retrying cannot help.
- `FilmotAuthenticationError`: the named key environment variable is missing,
  wrong, or unsubscribed.
- `FilmotRateLimited`: backoff was exhausted; slow down.
- `FilmotServiceError`, `FilmotEndpointUnavailable`, `FilmotConnectionError`:
  provider-side or network failures. Under `auto`, a legacy route that failed
  this way was already retried on the other provider if both keys are
  configured. Direct-only routes and pinned providers have no fallback.

### Direct YouTube API failures and credentials

`yt-search`, `yt-video`, `yt-playlist`, `yt-playlists`, and `yt-data refresh`
default to a 5-second connect timeout, a 20-second read timeout, and two retries
for transient network/timeout/server/rate-limit failures. Use `--connect-timeout`,
`--read-timeout`, and `--retries` to make each request tighter. There is not yet
one wall-clock deadline across every page and detail batch. Authentication,
invalid-request, and ordinary quota errors fail without retrying. Search keeps
usable pages when a later page or optional enrichment fails; exact-ID metadata
keeps completed batches and leaves later IDs `unprocessed`.

Keep `YOUTUBE_API_KEY` in the process environment, per-user `config.env`, or
project `.env`, and restrict it in Google Cloud. Provider/transport errors,
typed outcomes, candidate extras, and session events scrub common credential
fields and URL parameters; native request/response objects that could retain a
key are not propagated. This boundary is defense in depth—never put secrets in
queries, titles, notes, or committed artifacts, and rotate a key if exposure is
suspected.

Run `filmot config` for a credential-safe preflight. It reports the official
Filmot, legacy RapidAPI, and YouTube API keys separately as `configured` or
`not configured`, plus the active provider policy and how legacy and
direct-only routes resolve. It never prints a key or a fragment of one.

### IP Blocked
YouTube may block your IP for transcript requests:
```bash
# Use proxy
filmot transcript VIDEO_ID --proxy http://user:pass@host:port --full

# Or set WEBSHARE_PROXY_USERNAME and WEBSHARE_PROXY_PASSWORD in .env

# Bypass proxy and connect directly
filmot transcript VIDEO_ID --no-proxy --full
```

Transcript commands print the actual redacted route plan and durable attempt
progress to stderr. Requests use bounded connect/read/route deadlines.
`FILMOT_PROXY_MODE=auto` tries the pool and then the initialized primary route;
`proxy-only` never implies direct fallback; `primary-only` uses only the
initialized primary route (including an explicit CLI `--proxy`);
`direct-only` ignores environment proxy variables.

`filmot proxy status` distinguishes available, recently healthy, untested,
cooling, failing, retired, and invalid sessions. `filmot proxy refresh`
re-pulls API-backed pools but reloads a file-backed session list locally.
`filmot proxy test` streams each redacted, bounded probe instead of buffering
all results.

Proxy configuration is machine-scoped by default. Put shared values such as
`WEBSHARE_API_TOKEN` in the per-user `config.env`:

- Windows: `%APPDATA%\filmot\config.env`
- macOS: `~/Library/Application Support/filmot/config.env`
- Linux: `${XDG_CONFIG_HOME:-~/.config}/filmot/config.env`

Existing process environment variables take precedence, followed by the
per-user file and then `.env` in the current working directory. Useful
overrides are `FILMOT_CONFIG_FILE`, `FILMOT_CONFIG_DIR`,
`FILMOT_STATE_DIR`, and `FILMOT_CACHE_DIR`.

The default session inventory is `webshare_info.txt` in that per-user config
directory. Health, cooldowns, the round-robin cursor, and short-lived leases
are coordinated through a credential-free SQLite database in the per-user
state directory. Legacy `.filmot_data/webshare_info.txt`,
`.filmot_data/webshare_pool.json`, and
`.filmot_data/webshare_pool_file.json` are migrated non-destructively on first
use and retained. A custom `WEBSHARE_SESSION_FILE` is not relocated.

### Raw parser map

Always inspect `._filmot.status`, `._filmot.errors[]`, and
`._filmot.warnings[]` before reading the command-specific rows:

| Command family | Rows to parse |
| --- | --- |
| `search` | `.result[]` |
| `yt-search`, `yt-video`, `yt-playlist` | `.videos[]`; playlist order stays in `.playlist_items[]` |
| `yt-playlists` | `.playlists[]` (not download candidates) |
| `yt-comments` | `.comment_threads[]`, then each `.top_level_comment` |
| `yt-replies` | `.replies[]` |
| Library and claim list/search/show commands | `.rows[]` |
| `transcript` | One transcript object with `.segments[]`; saved acquisition fields are under `.metadata` |

An empty row array does not distinguish `empty` from `failed`, `interrupted`,
or rowless `partial`. Check status and diagnostics first, then the command's
coverage and continuation. Comment and reply rows intentionally cannot enter
`download`. See the [raw JSON reference](docs/CLI_REFERENCE.md#raw-json-for-programmatic-access)
for exact contracts and a defensive parser example.

### Exit and raw-output contracts

- A successful empty search exits 0.
- Configuration, API, and total transport failures exit nonzero.
- Commands that permit partial item success print and log the partial counts;
  total item failure exits nonzero.
- Once Click accepts the command line, `--raw` emits exactly one JSON value on
  stdout. Interactive route progress is suppressed and other diagnostics stay
  off stdout; JSON error output still carries a nonzero exit. Invalid CLI
  syntax/options use Click's text usage error and exit 2 before raw mode runs.
  External user interruption and a broken stdout pipe can stop the process
  before a complete value is written and are outside this result contract.
  Search JSON reflects client-side filters, ranking, limits, and scope metadata
  rather than an untouched upstream response.
- Strict raw serialization rejects `NaN`/`Infinity` and emits ASCII-escaped
  JSON. Unicode strings therefore appear with JSON escapes on the wire but
  decode to the original code points. `main.py` propagates `main()`'s return
  through `SystemExit`, so automation receives the documented status.
- Raw command results use `filmot.result/v1`. Object payloads keep their domain
  keys and add `_filmot` metadata (`schema`, `command`, `status`, `errors`,
  `warnings`). Library list/search/compare use `rows`; local search and compare
  rows include citation details, with timestamps and deep links when saved
  segments exist. `yt-search` uses `videos` plus effective `request`,
  token/call `coverage`, and `enrichment`; later-page or optional-detail
  failures preserve video rows and make the top-level result `partial`. With
  `--transcript`, every video carries the shared `transcript_search` outcome
  and per-video failures are partial too. `transcript --grep --raw` returns stable
  seconds/timestamp/link/excerpt match rows, typed `empty` misses, and typed
  preflight parse failures. `yt-playlists` uses `channel`, `playlists`,
  `request`, `coverage`, `api_calls`, and `continuation`. `yt-playlist` adds
  `playlist`, ordered `playlist_items`, current `videos`, and per-ID outcomes;
  only that current-video projection can feed `download`. `library echoes`
  adds `clusters`, `method`, and
  `artifact_hash`. Claim commands use `rows`, and all four accept `--raw`.
  `sessions NAME --raw` exposes its replay in `events`, while
  `sessions NAME --summary --raw` uses `summary`; every replayed event uses the
  durable `filmot.event/v1` envelope with the same outcome vocabulary.
- Check the exit code and `_filmot.status` before trusting domain rows. The
  shared raw emitter exits 1 only for `failed` or `interrupted`, so `partial`
  and `empty` exit 0. A failed or interrupted payload can still carry an empty
  array: for example a failed first `yt-video` batch has `videos: []`, a failed
  `library list` has `rows: []`, and an interrupted `search` has `result: []`.
  Status rules differ by command: `search` reports a clean zero-match search as
  `completed` with an empty `result`; `yt-search`, `yt-video`, and `library list`
  use `empty`; a `yt-playlist` `partial` can contain zero rows. A `completed`
  search covers only the fetched pages; compare `scope.api_total` with
  `scope.candidates_fetched`. The
  [Python agent example](docs/CLI_REFERENCE.md#example-agent-workflow-python)
  applies these checks to `search`.
- Raw mode affects presentation only. It does not make a read-only command log
  or make a mutating command read-only.

### Very long transcripts
For 2+ hour videos, use `Select-Object -First N` or save to file:
```bash
filmot transcript VIDEO_ID --full -o transcript.txt
```

---

## Quick Reference

| Task | Command |
|------|---------|
| **Research a topic (one command)** | `filmot research "topic" --depth 12 --dedupe` |
| **Preview initial research scope** | `filmot research "topic" --no-scout --depth 0` |
| **Deep discovery research** | `filmot research "topic" --probe --depth 12 --dedupe` |
| **Breaking news research** | `filmot research "topic" --scout-days 3 --depth 10` |
| **Search latest YouTube uploads** | `filmot yt-search "topic" --days 7 --pages 2 --max-results 75 --raw` |
| **Fetch exact YouTube metadata** | `filmot yt-video dQw4w9WgXcQ,aqz-KE-bpKQ --raw` |
| **List an exact channel's playlists** | `filmot yt-playlists @handle --pages 1 --max-results 25 --raw` |
| **Inspect/download a curated playlist** | `filmot yt-playlist PLAYLIST_ID --pages 1 --max-results 25 --raw` |
| **Inspect a video's public comment threads** | `filmot yt-comments VIDEO_ID --pages 1 --max-results 25 --raw` |
| **Continue one top-level comment's replies** | `filmot yt-replies TOP_LEVEL_COMMENT_ID --video VIDEO_ID --raw` |
| **Audit saved YouTube expiry** | `filmot yt-data status --expired --raw` |
| **Refresh expired YouTube fields** | `filmot yt-data refresh --dry-run` then `filmot yt-data refresh` |
| **Purge expired YouTube fields** | `filmot yt-data purge --dry-run` then `filmot yt-data purge --yes` |
| **Fill missing library metadata from Filmot** | `filmot library enrich --dry-run` then `filmot library enrich` |
| **Filmot-index video details** | `filmot video ID1,ID2 --raw` (add `--basic` for 1 direct credit) |
| **Channel profile and growth** | `filmot channel @handle --growth --words --raw` (1 direct credit) |
| **Channel video statistics** | `filmot channel UC... --stats --monthly --raw` (3 direct credits) |
| **Channel's indexed videos to library** | `filmot channel-videos @handle --count 100 --raw \| filmot download -t TOPIC --count 100` |
| **Search titles and metadata** | `filmot titles '"phrase"' --min-views 10000 --raw` (1 credit when `--channel-id` scopes 1-5 channels) |
| **Find notable channels** | `filmot find-channels --topics "TOPIC" --min-subscribers 10000 --raw` |
| **Export subtitle matches to a file** | `filmot subtitle-export "QUERY" -o matches.csv` (add `--subtitles` with `.zip` for `.srt` files) |
| **Named follow-up search** | `filmot search "query" --session TOPIC` |
| **Locate a phrase across sources** | `filmot library compare "claim phrase" --sort density` |
| **Raw local citations** | `filmot library compare "claim phrase" --topic TOPIC --raw` |
| **Audit shared phrasing** | `filmot library echoes TOPIC --ngram 5 --threshold 0.5` |
| **Persist echo analysis** | `filmot library echoes TOPIC --persist --raw` |
| **Search library** | `filmot library search "term"` |
| **Structured export** | `filmot library context TOPIC --format structured` |
| **Basic search** | `filmot search "query" --full --lang en` |
| **Widen ranked candidates** | `filmot search "query" --pages 3 --candidate-pool 120 --sort density` |
| **Bound result/hit output** | `filmot search "query" --limit 20 --max-hits 5` |
| **Phrase search** | `filmot search '"exact phrase"' --full --lang en` |
| **OR search** | `filmot search 'term1\|term2' --full --lang en` |
| **Proximity search** | `filmot search '"word1" NEAR/20 "word2"' --full` |
| **Date filter** | `filmot search "query" --start-date YYYY-MM-DD --end-date YYYY-MM-DD --full` |
| **Density sort** | `filmot search "query" --sort density --min-matches 3 --full` |
| **Get transcript** | `filmot transcript VIDEO_ID --full` |
| **Search one transcript** | `filmot transcript VIDEO_ID --grep '"term A" NEAR/15 "term B"'` |
| **Save to library** | `filmot transcript VIDEO_ID --full --save-to TOPIC` |
| **Save with discovery metadata** | `filmot transcript VIDEO_ID --save-to TOPIC --discovery discovery.json` |
| **Bulk download (dedupe)** | `filmot search "query" --bulk-download TOPIC:10 --dedupe` |
| **Pipeline download** | `filmot search "query" --raw \| filmot download -t TOPIC --dedupe` |
| **List library** | `filmot library list` |
| **Library stats** | `filmot library stats` |
| **Add a claim** | `filmot claims add TOPIC "exact statement"` |
| **Cite claim evidence** | `filmot claims cite TOPIC CLAIM_ID --source URL --relation supports` |
| **Assess a claim** | `filmot claims assess TOPIC CLAIM_ID --verdict supported --confidence medium` |
| **Show claims** | `filmot claims show TOPIC [CLAIM_ID] --raw` |
| **Replay a session** | `filmot sessions TOPIC` |
| **Summarize a session** | `filmot sessions TOPIC --summary --raw` |
| **Search non-English** | `filmot search "人工知能" --lang ja --full` |
| **Search Hebrew** | `filmot search "בינה מלאכותית" --lang iw --full` |
| **Search Chinese (no lang)** | `filmot search "人工智能" --full` |
| **Search Hindi** | `filmot search "कृत्रिम बुद्धिमत्ता" --lang hi --full` |
| **Search Russian** | `filmot search "нейросеть" --lang ru --full` |
| **Limit search output** | `filmot search "query" --limit 20 --max-hits 5` |
| **Download channel slice** | `filmot channel-download @exact_handle --pages 2 --max-results 75 --workers 4` |
| **Check channel status** | `filmot channel-status` |
| **Search channel corpus** | `filmot channel-search SLUG "query"` |
| **Proximity search (channel)** | `filmot channel-search SLUG '"A" NEAR/10 "B"'` |
| **Tilde proximity (channel)** | `filmot channel-search SLUG '"word1 word2"~5'` |

---

*This guide was written based on actual research sessions using Filmot CLI across topics including AI security, nuclear fusion, solid-state batteries, brain-computer interfaces, humanoid robotics, and multilingual AI discourse (Hebrew, Chinese, Hindi, Russian).*

> **Next**: Read **[AGENTS_RESEARCH_GUIDE.md](docs/AGENTS_RESEARCH_GUIDE.md)** for the methodology behind evaluating sources, detecting AI misinformation, cross-referencing claims across languages, and reporting findings with appropriate confidence levels.
