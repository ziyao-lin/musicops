# Action Contract

## Envelope

```json
{"action":"library.read","input":{"file_path":"Song.flac"},"request_id":"read-song-001"}
```

Start with authenticated `GET /protocol?topic=start` (L0). Choose a task (L1),
then follow its `contracts_batch` for selected actions and constraints (L2).
For nested fields and edge cases use `full_contract` and `GET /protocol` (L3).
Live policy wins. A valid input is not an assertion of authorization or intent.

Submit with `POST /operations?wait_seconds=15` for a bounded wait (0–20 s;
omit to enqueue as before). An approval is not an operation. On timeout use
`GET /operations/{operation_id}?wait_seconds=15&view=evidence`, not another
submission. After disconnect recover by request ID. Check status, per-item
outcomes and scope; HTTP success and even completed lookups can be negative.
Use full only for detailed retained evidence; explicit lyric text needs no
second read.

Read-time summaries are additive and not stored in the ledger. For interrupted
batches, check zero-based item indices: an I/O error may leave the current
item uncertain and later items skipped. Legacy failed_count includes all
non-success rows. Look at resource_diff for observed changes and candidate_diff
for rejected edits. Presentation notes and examples do not change approval
digests. A successful empty lyrics search returns zero candidates; provider
failures appear in warnings.

`audio.transcribe` sends a clip to the configured processor, not a rating
decision. Default duration is 15 s, maximum 60 s (masked: explicit end and
maximum 15 s). Each evidence row reports requested_duration_seconds and the
actual WAV duration from sample count. End is requested start plus that
duration, not a model timestamp. Empty clips are not sent.

Every authenticated request uses:

```http
Authorization: Bearer <token>
```

No request accepts an uploaded file. `file_path` and temporary-file IDs are
resolved inside MusicOps on Yggdrasil.

## Catalog

| Area | Actions |
|---|---|
| Library read | `library.search`, `library.read`, `library.album_diagnose`, `library.album_metadata_audit` |
| Library mutation | `library.import`, `library.add`, `library.update_metadata`, `library.update_lyrics`, `library.update_cover`, `library.move`, `library.delete` |
| Download | `download.search`, `download.inspect`, `download.fetch` |
| Canonical metadata | `metadata.search`, `metadata.fetch` |
| Lyrics/language | `lyrics.search`, `lyrics.fetch`, `lyrics.resolve_masks` |
| Audio | `audio.transcribe` |
| Navidrome | `navidrome.search`, `navidrome.verify`, `navidrome.refresh` |
| Temporary files | `temporary.inspect`, `temporary.delete`, `library.import.prepare` |

Mutation actions follow the live execution policy: `personal_auto` persists a
server mutation snapshot and returns an operation; `strict` returns an approval
preview. The approval workflow is documented in [approval.md](approval.md).

Each descriptor includes an input `schema_digest`, a static
`contract_digest`, availability, risk, and a confirmation policy. The policy
is `none`, `explicit_intent_sufficient`, or
`explicit_preview_approval`. Configured processor actions identify their
data-handling boundary.

### Ordinary discovery and direct selection

Use `navidrome.search(query)` for indexed candidates. A miss only describes
that query. Use `library.read` for live properties; no second search is needed.

For explicit edits to metadata, lyrics or cover, each patch/item can use:

```json
{
  "target": {"operation_id": "op_search", "member": "returned-song-id"},
  "fields": {"album": "Example Album"}
}
```

This is an item for `library.update_metadata`. For lyrics or cover supply
the respective existing payload instead of `fields`. The server verifies
the retained member, pins a live relative path and hash in the approval
preview, then uses that fixed path for resource locking and execution.
No automatic re-search or rebinding occurs at approval/execution. Existing
`file_path` inputs remain supported; supply exactly one selector.
Permanent deletion and moves still require confirmed explicit paths.

`navidrome.search` returns index evidence with `path_kind: "index_record"`.
Indexed paths can be stale. The result rows provide `bitRate` in kbps,
`samplingRate` in Hz, `bitDepth` in bits per sample, `suffix`, `size` in bytes,
`duration` in seconds, and `path`. Unavailable audio properties are null.
Audio filtering, bitrate sorting and album-ID lookup remain available.
Legacy title/artist/album fields still impose exact normalized equality,
but are deprecated in ordinary discovery and omitted from compact contracts.

`library.search` is a specialist physical-file investigation, not a second
ordinary search. Its legacy path and index-ID locators remain compatible in the
full contract; use `library.read` for an already selected song or path. For
intentional bounded physical lookup use `scope: "locate"` with title and artist.
Use `scope: "complete"` and `match_mode: "all"` for deliberate tag audits.
Never automatically escalate a routine index miss into a complete scan.
A physical absence decision requires `search_exhaustive: true` with no
warning or partial scan state.

The start topic provides a quick read-only submission/observation contract
and a combined search/read compact link. The full execution topic remains
authoritative for writes, approvals and recovery.

### Lyrics source lookup

LRCLIB, NetEase Cloud Music and QQ Music are the built-in technical sources for
`lyrics.search` and `lyrics.fetch`. Search using the known title, artist and
album, select a returned candidate, then fetch with its `provider` and
`provider_id`. The succeeded `lyrics.fetch` Operation ID is the resource
reference for a later lyrics update. Provider availability and returned
content do not establish permission to reuse lyrics or translations. Follow
the applicable content rights and the live write contract before any update.

`library.read` with `include: ["audio"]` uses a confirmed MusicOps file path
and returns `audio.evidence_source: "live_file"`, `bitrate_bps`,
`sample_rate_hz`, `bit_depth`, and `bitrate_mode` when the file exists.
Unknown properties are null. An absent path returns `exists: false`.

## Vmomo candidate evidence

Vmomo is the sole audio acquisition provider. Public release information
can support identity comparisons. A provider failure leaves availability
unknown.

Start with `download.search` and a `query`. The result includes the current
page version, candidate references and paging availability. To navigate one
page, use `download.search` with `page.search_operation_id` and
`page.direction`. Use the resulting operation and candidate reference.
An in-place edit can invalidate the old page or candidate binding.

Use `download.inspect` with `search_operation_id` and `candidate_ref` for
a comparison that requires no audio transfer. The first click may cause
Vmomo to send an audio document. An explicit quality request can trigger
one additional click on an observed control. Inspection records description
and attribution evidence, including candidates from an ambiguous batch.
Declared duration and file size can yield an estimated average data rate.
Actual encoding, sample rate and bit depth require file verification.

The default observation describes default media. HQ, SQ, or Hi-Res evidence
requires inspecting that exact displayed control. A search result or an
unattributed button does not prove tier availability. `ambiguous_media` means
the current candidate or returned media could not be attributed confidently.
It does not invalidate other identity-supported candidates or songs.
Navidrome results describe indexed state, while `library.read` inspects the
current file.

When the selected media is acceptable, pass its `inspect_ref` to
`download.fetch`. For example, the audio-only input is
`{"operation_profile":"audio_only","inspect_ref":"<inspect operation ID>"}`.
For normalized staging, send the reference with `metadata_operation_id`,
`manifest_sha256` and `provider_track_id`. The reference binds the original
search snapshot, candidate and exact selected tier. Conflicting selectors,
album constraints and keywords fail before transfer. An observed button on
default media cannot authorize a different tier.

`inspect_ref_expires_at` is an upper bound in Unix seconds, limited by
both Operation payloads and any known message expiry. Each transfer reads
the selected message again. A renewed transport reference is valid when the
message version matches. Edits, document replacement, deletion and expiry
require fresh evidence. Expiry during transfer discards the partial file. The server never reclicks on reference failure.
Older observations without a version require fresh inspection.

Without a reference, provide `candidate_index`, `vmomo_quality` and a trusted
search binding to request new media. Legacy first-page `audio_only` inputs
can recover a recent versioned search by message ID. Later pages require
the explicit search Operation and candidate reference.

After an unresolved media click, the shared client defers new media clicks
for 30 seconds. `provider_settling` leaves search and reference transfers
available. Telegram wait errors yield `provider_rate_limited` across all
Vmomo calls. These timers are local to the running client. Read
`error.detail.retry_after_seconds` for the longer applicable wait.
`blocked_before_io=true` indicates a refusal without a new interaction or
timer extension. Review any earlier clicked failure before choosing further
work. A new attempt requires a new request ID. Reuse the original ID only
for transport recovery.

## Compare and replace owned files

* Read by **one** live relative path, song ID, or retained search member.
  Reuse the canonical relative `file_path` only on `match_status=found`;
  an indexed path can be virtual. Default (also empty) include reads metadata,
  audio and both summaries. Only `status=absent` means a checked absence.
  `not_requested`, `incomplete`, `unsupported` and `unknown` are not negatives.
* Compare any two complete retained observations with
  `GET /operations/{new_read_or_prepare_id}?compare_to={original_read_id}`.
  This only compares snapshots, not current files. Partial reads cannot prove loss.
  Prepare also automatically compares any occupied destination and each explicit
  library donor (lyrics or artwork), including across paths. It never guesses
  the old file from a similar title. No comparisons means **no baseline**.
* Inspect `resource_diff` in comparisons or individual edit results. Physical
  tag fingerprints include custom keys and aliases; mapped metadata, distinct
  lyric texts, artwork bytes and known audio properties are independent.
  A renamed tag may be lost while the corresponding text is preserved.
  Single content replacements are modifications; alternate variants are
  set differences. Normalization still writes only the existing allowlist.
  Retain the original if any desired resource cannot be represented.
  Provider tier is a declaration, not a measurement or a mastering assessment.
* Keep the original in place for a different destination. For same-path
  collisions use an authorized `library.move` to an unoccupied backup path.
  Publication rechecks original hashes in place or at retained verified move
  destinations, including successful items from partially failed batches.
  Review `recovery_points` and file verification separately from index visibility.
  To recover, verify the backup digest, move any new file aside without
  overwriting, restore via an authorized move, then recheck the file and index.
  Never infer deletion authority. No automatic inheritance or extra approval.

## Normalized Import

`download.fetch` binds the search candidate (or accepted `inspect_ref`) to
a `metadata.fetch` manifest digest and track ID. Prefer the successful fetch
Operation ID as `download_ref` for `library.import.prepare`; explicit bindings
remain supported. Preparation resolves rating, metadata, lyrics and cover.
Pass `staged_file.temporary_file_id` as `staged_file_id` to `library.import`.
Optional path and digest assertions must match the preview. Index lag does
not invalidate a verified publication.

For `navidrome.verify`, an explicit `query` controls candidate retrieval.
Otherwise an available `expected_metadata.title` is used, with the file path
as the fallback for `exact_path`. Exact-path verification still requires the
reported path or its configured library-relative mapping to match. Inspect
`path_reason` for `no_candidates`, `index_root_unmapped` (with the unmapped
candidate count), or `path_mismatch`. A bounded query with no candidates only
describes that search result. Use `library.read` for live file evidence.

The target filename and metadata are server-derived. Existing different bytes
produce `replacement_decision_required`; MusicOps never overwrites or adds a
numeric suffix. Staged artifacts expire after 30 days and downloaded temporary
audio after seven days. `library.add` is an explicit audio-only legacy path.

The selected search candidate's comparison with canonical metadata remains
advisory and is recorded through import review. To transfer the file, MusicOps
also verifies media attribution against that candidate. Compare any declared
album with `expected_album` or the canonical album. Spacing and repeated
dash separators can be equivalent. Missing albums provide no evidence for
disambiguation. For same-name candidates an expected album must be
confirmed, even on a reply to the search page. Without an album match,
tier changes need direct association. Competing messages still count.

A missing title marker carries no Clean or Explicit claim. Opposite candidate
and document markers block selection. A Vmomo candidate marked `(Explicit)`
or `[Explicit]` supports `explicit` unless contradicted. A contrary canonical
marker disables this default. Use `unknown` for uncertainty or provide
`content_rating_stt_operation_id` for this file and a reason explaining the
positive evidence. A missing word alone cannot prove censorship.

Candidate binding, manifest and file hashes, target
collision checks, and the configured execution policy remain mandatory.

## Lyrics And Metadata

Provider results are candidates, not identity proof. Agent-generated lyrics
translations must bind the canonical source operation and its SHA-256, plus
identity evidence, to the exact target. MusicOps assembles bilingual LRC
deterministically from ordered translation entries; it does not call a
translation model. Submit through the live-supported `library.import.prepare`
or `library.update_lyrics` contract. The write follows the live execution policy.

For existing embedded lyrics, `library.read` with `lyrics_text` returns the
selected exact text, its tag label in `lyrics.source`, its UTF-8 SHA-256 in
`lyrics.sha256`, and the selectable `lyrics.choices`. `lyrics_summary` exposes
the same identity without the body. A library-file lyric reference can use
the returned source tag and digest as `tag` and `expected_sha256` together.
Distinct textual alternatives without a selector are ambiguous, not silently
interchangeable. MP3 USLT and recognized TXXX lyric-text aliases are included;
credits, URLs and non-text SYLT data are not treated as text. A requested MP3
lyric replacement updates USLT and existing recognized TXXX lyric-text aliases,
preserving unrelated tags. Reads never rewrite existing files.

Metadata patches may combine literal text or integers with disjoint
`metadata_source.fields`. Omission preserves the other half of track/disc
pairs. Empty text clears a field; MP4 stores absent pair members as zero.
`release_date` is independent of `date` (FLAC RELEASEDATE or ID3v2.4 TDRL).

Metadata, lyrics and cover edits check a private copy against the full
observed inventory before publishing. A rejected `candidate_diff` describes
that copy, not the live file. Success requires matching final bytes and
readback, not index visibility. This covers visible tags and known audio
properties, not arbitrary container bytes or decoded audio equivalence.
Same-owner edits use replacement; if owner preservation via chown is denied,
single-link files use verified in-place copy with a rollback file. This path
is not crash-atomic. Check uncertain outcomes before retrying.

`library.album_metadata_audit` scans audio files directly and reports
`scan_status`, counts, relative paths, readable metadata, read failures, and
files skipped by a scan budget or interruption. An absent, empty, or
whitespace-only `album` value is missing. Provider lookups are evidence-bound
candidate suggestions; ambiguous or insufficient matches remain
`needs_manual_review`. The audit never writes library files. Any write must go
through `library.update_metadata` and its existing approval preview.

## Projection And Failure Semantics

Default authenticated evidence responses preserve complete `canonical_lrc` and
available `translated_lrc` from `lyrics.fetch`, and explicitly requested
`lyrics.text` from `library.read`. These do not require a second `full=true`
request. Other large values, such as image payloads, transcripts and raw
provider payloads, can be summarized; expanded retained values follow the
authenticated full-view and ledger retention rules. Secrets, credentials, and
authenticated URLs never appear in input or output.

- `failed`: no uncertain side effect remains.
- `uncertain`: a non-repeatable action may have side effects; inspect the
  original operation and do not blindly resubmit.
- `partial_success`: item results contain both successes and failures.
- `stale_approval`: create and review a new preview.
- `published_pending_visibility`: the library write passed readback but
  Navidrome visibility is not yet proven.

Deletion is permanent; use `expected_present: false` for its index check.


### Best-effort preparation and compatibility

Text identity disagreements, unknown content rating without STT, untranslated
original lyrics, skipped lyrics candidates, unresolved masks, missing optional
metadata, skipped supplemental sources, and rejected optional cover data produce
structured warnings. Preparation and import review retain those warnings. Invalid
cover bytes are omitted; incompatible supplemental releases are never merged.
Essential title/artist and provider binding, hashes, quality evidence, file
confinement, collision checks and exact readback remain enforced.

`MUSICOPS_MUTATION_MODE=personal_auto` automatically executes every requested
library mutation, including add, normalized import, metadata, lyrics, cover,
move and delete. Each operation persists its server-generated mutation snapshot
and retains hash/staleness checks and readback. `strict` requires exact preview
approval for those same actions. The live catalog reports the effective policy;
read-only, download and preparation actions remain asynchronous in both modes.
Stable request retries return the original operation and snapshot, including
after a source has been consumed or a file moved/deleted. Lyric requests may omit the payload hash; the server derives it and still
verifies exact readback. Explicitly supplied incorrect hashes remain rejected.
Translation prompt `gateway_v15` preserves unresolved masks without guessing.

### Owner-private ChatGPT access (optional)

An independent bearer may be enabled with `MUSICOPS_CHATGPT_TOKEN_SHA256`,
the SHA-256 of a separately generated 32-byte lowercase-hex token. The raw
token belongs only in the private connector's server-side secret store.
Unset or rotate the digest to revoke it; the existing API token is unchanged.
The credential represents the same trusted owner and can access all existing
protected business endpoints, including discovery, the 26 Actions, Operation
observation/cancellation and Approval read/execute. It does not add new admin
endpoints, roles, tables, approval modes, or namespaces. The normal live
mutation policy, explicit user intent, strict previews, resource binding and
readback rules still apply. Never expose this credential to the browser/model
or make the connector public. This does not grant permission to reuse third-party
content. The connector should use live contracts and preserve idempotency.
