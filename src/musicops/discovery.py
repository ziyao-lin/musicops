from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from musicops.operation_types import OperationStatus, TERMINAL_OPERATION_STATUSES


PROTOCOL_VERSION = "1"
MAX_CONTRACTS = 12
MAX_WAIT_SECONDS = 20



# These conditions span fields or nested payloads. Keep them discoverable on both
# views without changing the versioned V8 input schemas.
RULES = {
    "library.update_metadata": {
        "invalid_metadata_value": (["patches.fields"],
            "Use text or integers. Omitted fields (including paired positions) are preserved; empty text clears a field."),
    },
    "library.read": {
        "library_read_requires_exactly_one_identity": (["file_path", "index_song_id", "source"],
            "Choose one: live relative path, song ID, or source {operation_id, member}. Never use an index path as proof."),
    },
    "library.search": {
        "scope_and_search_mode_are_exclusive": (["scope", "search_mode"], "Use scope or legacy search_mode, not both."),
        "index_song_id_is_exclusive": (["index_song_id"], "Use library.read with just index_song_id for a known song."),
        "bounded_search_requires_title_and_artist": (["title", "artist"], "For locate supply both; omit query."),
    },
    "navidrome.search": {
        "album_id_and_query_are_exclusive": (["album_id", "query"], "Choose one album ID or a text query."),
    },
    "navidrome.verify": {
        "invalid_index_metadata_expectation": (["expected_metadata"], "Only nonblank title, artist, album, album_artist; check file tags via library.read."),
        "expected_metadata_required_for_unique_metadata": (["match_strategy", "expected_metadata"], "Use exact_path or supply indexed metadata."),
    },
    "library.import.prepare": {
        "staged_import_requires_download_binding": (["download_ref", "temporary_file_id", "metadata_operation_id", "manifest_sha256", "provider_track_id"],
            "Use download_ref or the complete four-field binding. Extra assertions must agree."),
        "staged_import_requires_lyrics_or_lyrics_source": (["lyrics", "lyrics_source"], "Choose exactly one; unavailable requires evidence, not an omitted summary."),
    },
}
for action in ("library.update_metadata", "library.update_cover", "library.update_lyrics"):
    RULES.setdefault(action, {})["library_mutation_requires_path_or_target"] = (
        ["file_path", "target"], "Choose one relative path or verified search target per item.")
RULES["library.update_cover"]["cover_source_is_exclusive"] = (["cover_source", "cover_base64", "media_type", "cover_sha256"], "Use cover_source alone or all three inline fields.")
RULES["library.update_lyrics"]["lyrics_update_payload_must_be_exactly_one_mode"] = (["lyrics", "lyrics_source", "source_operation_id"], "Choose literal text, a bound resource or a translation payload, not a mixture.")
RULES["library.update_metadata"]["metadata_source_fields_overlap_literal_fields"] = (["metadata_source", "fields"], "Select disjoint source and literal fields.")


def constraints(action: str) -> list[dict]:
    return [{"code": code, "fields": fields, "correction": hint}
            for code, (fields, hint) in RULES.get(action, {}).items()]


def service_guide(build: dict[str, Any], schema_digest: str) -> dict[str, Any]:
    return {
        "ok": True,
        "service": "musicops",
        "protocol_version": PROTOCOL_VERSION,
        "git_commit": build["git_commit"],
        "schema_digest": schema_digest,
        "level": "L3",
        "levels": {"L0": "/protocol?topic=start", "L1": "/protocol?topic=files",
                   "L2": "/actions?name=library.read&view=compact", "L3": "/actions?name=library.read&view=full"},
        "verification": {
            "input": "HTTP 422 rejects input or preview. Valid input is not proof of reference resolution, ownership or intent.",
            "operation": "Check terminal status, per-item results, warnings and match_status. succeeded can report a miss.",
            "file": "Readback verifies bytes and resources, not artistic identity, quality tier or user intent.",
            "index": "navidrome.verify is bounded index evidence only. A scan request is not visibility.",
        },
        "purpose": "Discover, verify, acquire, and manage tracks using independent server-side actions.",
        "discovery": {
            "start": "/protocol?topic=start",
            "catalog": "/actions?view=catalog",
            "compact": "/actions?names=navidrome.search,library.read&view=compact",
            "full": "/actions?names=library.read&view=full",
            "max_selected_actions": MAX_CONTRACTS,
            "rule": "Read only the actions required for the task. Use full for nested schemas, advanced cases and validation.",
        },
        "library_evidence": {
            "navidrome.search": "Ordinary keyword search; returns indexed candidates and audio properties without reading files.",
            "library.read": "Live evidence for one file by path or resource identity.",
            "library.search": "Specialist physical-file audit only: scope=locate or scope=complete. Not a second ordinary search.",
        },
        "resource_semantics": {
            "read": "Choose one: file_path (live relative path), index_song_id, or source {operation_id,member} (song ID or verified library.search path). Only reuse file_path when match_status=found. Omitted resources are not absent. Default include reads both summaries. Use lyrics_text for full text.",
            "comparison": "GET /operations/{new_id}?compare_to={original_read_id} compares retained default library.read snapshots or a prepared artifact against the original. Not a live recheck. Inspect resource_diff; physical tag names and logical fields are separate.",
            "replacement": "prepare compares the occupied destination and each library_file donor, not inferred titles. Inspect comparisons[].resource_diff before publishing. Retain originals in place or via verified library.move; import rechecks hashes and returns recovery_points. Never infer deletion authority.",
            "rule": "A selected resource reference carries its digest and available semantic attributes. Text, indexed evidence and verified file evidence remain distinct.",
            "lyrics": "library.read lyrics.choices exposes language and description when the source format provides them. Normalized staging reports preserved attributes and explicit conversion losses.",
            "cover": "Explicit cover sources are validated by source, digest, MIME, signature and image decode. Failures identify the validation stage, and a rejected explicit source is not silently replaced.",
            "staged_file_id": "Pass library.import.prepare.result.staged_file.temporary_file_id to library.import. The preview binds the target and manifest.",
            "download_ref": "Pass the Operation ID of a successful normalized_staged download.fetch to library.import.prepare. While its payload and temporary file remain available, the server revalidates source Operation, expiry, file kind, digest and manifest binding. Conflicting explicit fields are rejected.",
            "inspect_ref": "For accepted media, pass download.inspect.result.inspect_ref to download.fetch. The server rechecks the original message version and expiry without clicking. It derives search, candidate and selected tier. normalized_staged also needs the metadata binding.",
            "vmomo_recovery": "Read error.detail.retry_after_seconds. provider_settling gates new media clicks only. provider_rate_limited affects all Vmomo calls. A blocked_before_io refusal creates no Bot interaction. Reassess clicked failures before another attempt.",
            "vmomo_media": "Search proves only that Vmomo listed a candidate. An unattributed quality control proves neither candidate nor tier availability. Default inspection observes default media. HQ, SQ or Hi-Res inspection requires its displayed control and reports media only when attributable. ambiguous_media leaves this candidate or media unconfirmed, not the whole task; another identity-supported candidate or song may be considered. Actual encoding, sample rate and bit depth require a verified audio file.",
            "navidrome": "Navidrome search and visibility verification describe indexed state. They do not establish current file contents or audio properties. library.read provides live file evidence.",
        },
        "submit": {
            "method": "POST",
            "path": "/operations",
            "wait": "POST /operations?wait_seconds=15 can return terminal evidence in one call; on timeout observe the same ID.",
            "body_example": {
                "action": "library.read", "input": {"file_path": "Example Song.mp3", "include": ["audio"]},
                "request_id": "example-unique-intent-001",
            },
            "idempotency": "One stable request_id per intent. Replay identical input on disconnect; 409 means conflict.",
            "validation": "422: inspect validation_stage, fields and correction. Acceptance is not completion.",
        },
        "operations": {
            "lookup": "/operations/{operation_id}",
            "lookup_by_request_id": "/operations?request_id={request_id}",
            "active": [OperationStatus.QUEUED, OperationStatus.RUNNING],
            "terminal": sorted(TERMINAL_OPERATION_STATUSES),
            "result": "Read operation.status and operation.result or operation.error. HTTP success only confirms the observation.",
            "wait": {
                "path": "/operations/{operation_id}?wait_seconds=15",
                "max_seconds": MAX_WAIT_SECONDS,
                "timed_out": "wait.timed_out=true: observe the same operation_id.",
                "disconnect": "Disconnect does not cancel.",
            },
            "views": {
                "evidence": "?view=evidence: omit echoed input and mutation plan.",
                "status": "?view=status omits result, input and mutation plan. Use evidence or full for terminal business evidence.",
                "tracks": "?view=tracks: indexed identity, group, path and audio.",
                "full": "?full=true includes detailed result and public events, subject to payload retention.",
            },
            "cancel": {
                "method": "POST", "path": "/operations/{operation_id}/cancel",
                "rule": "Queued work can be cancelled. Running cancellation is cooperative and action-dependent. A request to cancel is not a terminal status or a reversal of writes.",
            },
            "retry": "Inspect error.detail, retryable and uncertainty. A retry of terminal business intent needs a new ID and current evidence. Identical request_id replays the same operation.",
        },
        "approval": {
            "rule": "Use live execution policy. In personal_auto, the caller needs explicit user intent before writing. In strict, review the returned approval before execution. Permanent deletion requires explicit user authorization.",
            "read": "/approvals/{approval_id}",
            "review": "Open the returned review_path or review_url and inspect paths, before/after evidence and relevant full lyrics or cover. Treat the review URL as sensitive.",
            "execute": {
                "method": "POST", "path": "/approvals/{approval_id}/execute",
                "required": ["request_id", "actor", "reason", "approved_at"],
                "approved_at": "Actual approval time in Unix epoch seconds.",
                "rule": "Approval is single-use; preserve the same body and request_id for transport recovery. Expired or changed evidence requires a fresh preview and approval.",
            },
        },
    }


def _outline(value: Any) -> Any:
    if isinstance(value, list):
        return [_outline(item) for item in value]
    if isinstance(value, dict):
        return {
            ("definition" if key == "$ref" else key):
            item.rsplit("/", 1)[-1] if key == "$ref" else _outline(item)
            for key, item in value.items() if key not in {"title", "discriminator"}
        }
    return value


def discovery_view(row: dict[str, Any], view: str) -> dict[str, Any]:
    if view == "full":
        return row
    guidance = row.get("guidance", {})
    schema = row["input_schema"]
    properties = schema.get("properties", {})
    name = row["name"]
    compact_path = "/actions?" + urlencode({"name": name, "view": "compact"})
    full_path = "/actions?" + urlencode({"name": name, "view": "full"})
    common = {
        "name": name,
        "summary": guidance.get("summary", ""),
        "risk": row["risk"],
        "availability": row["availability"],
        "requires_approval": row["requires_approval"],
        "confirmation_policy": row["confirmation_policy"],
        "execution_mode": row["execution_mode"],
    }
    if "availability_reason" in row:
        common["availability_reason"] = row["availability_reason"]
    if view == "catalog":
        return {
            **common,
            "required": schema.get("required", []),
            "result": next(iter(guidance.get("returns", [])), ""),
            "contract": compact_path,
        }
    example_input = guidance.get("example", {}).get("input", {})
    nested = {}
    for name, definition in schema.get("$defs", {}).items():
        essential = definition.get("required", [])
        if essential:
            nested[name] = essential
    preferred = {field: spec for field, spec in properties.items() if not spec.get("deprecated")}
    return {
        **common,
        "required": schema.get("required", []),
        **({"constraints": row["constraints"]} if "constraints" in row else {}),
        # Compact presents the preferred surface. Full retains all legacy selectors.
        "input": {field: _outline(spec) for field, spec in preferred.items()},
        **({"legacy_inputs": "Supported for existing callers; see full_contract."} if len(preferred) != len(properties) else {}),
        "example_input_fields": list(example_input),
        **({"definition_required_fields": nested} if nested else {}),
        **({"nested_schema": "Follow full_contract for referenced nested definitions."} if "$defs" in schema else {}),
        **{key: row[key] for key in ("operation_profile", "data_handling") if key in row},
        "operation_max_attempts": row["operation_max_attempts"],
        "lease_recovery_safe": row["lease_recovery_safe"],
        "guidance": {key: value for key, value in guidance.items() if key != "summary" and value},
        "full_contract": full_path,
        "contract_digest": row["contract_digest"],
    }
