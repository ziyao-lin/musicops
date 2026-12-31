"""Small, content-based evidence. Never serialize binary payloads or lyric text."""
from __future__ import annotations

import hashlib
from typing import Any


def tag_fingerprints(tags: Any) -> dict[str, str]:
    # Include aliases, multi-values and non-text ID3 frames, not only mapped fields.
    # repr of a Mutagen frame includes its ordered typed fields, not just str(frame).
    result = {}
    for key in tags.keys():
        value = tags[key]
        result[str(key)] = hashlib.sha256(repr(value).encode("utf-8")).hexdigest()
    return result


def inventory(evidence: dict) -> dict:
    lyrics, cover = evidence["lyrics"], evidence["cover"]
    pictures = cover.get("choices") or ([cover] if cover.get("present") else [])
    return {
        "metadata": evidence["metadata"],
        "tags": evidence["tag_fingerprints"],
        "lyrics": sorted({row["sha256"] for row in lyrics["choices"] if row["sha256"]}),
        "cover": sorted({row["sha256"] for row in pictures}),
        "audio": {key: value for key, value in {
            **evidence["audio"], "format": evidence["format"], "duration_seconds": evidence["duration_seconds"],
        }.items() if key != "evidence_source" and value is not None},
    }


def resource_diff(before: dict, after: dict) -> dict:
    """Logical values, distinct content and physical tags are independent axes."""
    changes = {key: [] for key in ("preserved", "added", "modified", "lost")}
    for kind in ("metadata", "tags", "audio"):
        old, new = before[kind], after[kind]
        for key in sorted(old.keys() | new.keys()):
            status = ("added" if key not in old else "lost" if key not in new else
                      "preserved" if old[key] == new[key] else "modified")
            row = {"resource": kind, "key": key}
            if status != "preserved":
                row.update(before=old.get(key), after=new.get(key))
            changes[status].append(row)
    for kind in ("lyrics", "cover"):
        old, new = set(before[kind]), set(after[kind])
        # A change of the sole content is a modification. Do not pair unrelated
        # alternatives by position when multiple variants exist.
        if len(old) == len(new) == 1 and old != new:
            changes["modified"].append({"resource": kind, "before": min(old), "after": min(new)})
            continue
        for sha in sorted(old | new):
            status = "added" if sha not in old else "lost" if sha not in new else "preserved"
            changes[status].append({"resource": kind, "sha256": sha})
    return changes


def edit_diff(before: dict, after: dict) -> dict:
    for observed in (before, after):
        # Native FLAC blocks can be verified byte-for-byte even when the
        # artwork signature is unknown. Other read failures are inconclusive.
        warnings = observed.get("warnings") or []
        if "picture_fingerprints" in observed:
            warnings = [w for w in warnings if w["code"] != "cover_image_invalid"]
        if (not observed.get("ok") or warnings
                or "tag_fingerprints" not in observed or not observed.get("audio")):
            return {"status": "incomplete"}
    return {"status": "observed", **resource_diff(inventory(before), inventory(after))}


def operation_comparison(original: Any, current: Any) -> dict:
    """Compare retained observations only; never reinterpret an omitted field."""
    def extract(op: Any) -> tuple[dict, dict]:
        data = op.result or {}
        if op.action == "library.read" and data.get("match_status") == "found":
            if (not data.get("warnings") and "tag_fingerprints" in data and data.get("audio")
                    and all(data.get(k, {}).get("status") in {"absent", "present", "unsupported"}
                            for k in ("lyrics", "cover"))):
                return inventory(data), data["file_identity"]
        if op.action == "library.import.prepare":
            staged = data.get("staged_file") or {}
            if "staged_inventory" in (staged.get("metadata") or {}):
                return staged["metadata"]["staged_inventory"], {
                    "target_file_path": data["target_file_path"], "sha256": staged["sha256"],
                }
        raise ValueError("complete_read_or_staged_inventory_required")

    old, source = extract(original)
    new, target = extract(current)
    return {"scope": "retained_evidence", "original_operation_id": original.id, "original": source,
            "new_operation_id": current.id, "new": target, "resource_diff": resource_diff(old, new)}
