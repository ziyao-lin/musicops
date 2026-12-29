"""Real-file regressions for read → reference → write lyric identity."""
from __future__ import annotations

import hashlib
import subprocess

import pytest
from fastapi.testclient import TestClient
from mutagen.id3 import ID3, TXXX, USLT, SYLT

from conftest import HEADERS, TOKEN, approve, submit, wait_for_operation
from musicops.api import create_app
from musicops.library import LibraryInspector


PRIMARY = "\n  " + "\n".join(f"[00:{i:02d}.00]原创测试行 {i} " for i in range(30)) + "\n"
ALTERNATIVE = "\n".join(f"Different synthetic fixture line {i} " * 3 for i in range(40))


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def tone(path):
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
        "-i", "sine=frequency=440:duration=0.1", str(path),
    ], check=True)


def dual_mp3(path, primary=PRIMARY, alternative=ALTERNATIVE):
    tone(path)
    tags = ID3(path)
    tags.add(TXXX(encoding=3, desc="lyrics", text=[primary]))
    tags.add(USLT(encoding=3, lang="eng", desc="", text=alternative))
    tags.add(TXXX(encoding=3, desc="lyrics_url", text=["https://example.invalid/info"]))
    tags.add(TXXX(encoding=3, desc="lyricist", text=["Fixture author"]))
    tags.save(path)
    # The original defect occurs when the TXXX frame precedes USLT on disk.
    keys = list(ID3(path).keys())
    assert keys.index("TXXX:lyrics") < keys.index("USLT::eng"), keys


def read(client, filename, request_id, include="lyrics_text"):
    response = submit(client, "library.read", {"file_path": filename, "include": [include]}, request_id)
    assert response.status_code == 202, response.text
    op_id = response.json()["operation"]["operation_id"]
    op = wait_for_operation(client, op_id)
    assert op["status"] == "succeeded", op
    return client.get(f"/operations/{op_id}", headers=HEADERS).json()["operation"]["result"]["lyrics"]


@pytest.mark.parametrize("mode", ["strict", "personal_auto"])
@pytest.mark.parametrize("suffix", ["mp3", "flac"])
def test_dual_mp3_read_reference_write(tmp_path, mode, suffix):
    root = tmp_path / "music"
    root.mkdir()
    source = root / "source.mp3"
    target = root / f"target.{suffix}"
    dual_mp3(source)
    if suffix == "mp3":
        dual_mp3(target, "stale target text")
    else:
        tone(target)
    original = source.read_bytes()
    app = create_app(tmp_path / "data", TOKEN, library_inspector=LibraryInspector(root), mutation_mode=mode)
    with TestClient(app) as client:
        lyrics = read(client, source.name, "read-source")
        assert lyrics["source"] == "TXXX:lyrics"
        assert lyrics["text"] == PRIMARY
        assert lyrics["sha256"] == digest(PRIMARY)
        choices = {choice["tag"]: choice["sha256"] for choice in lyrics["choices"]}
        assert choices == {"TXXX:lyrics": digest(PRIMARY), "USLT::eng": digest(ALTERNATIVE)}
        summary = read(client, source.name, "summary-source", "lyrics_summary")
        assert "text" not in summary and summary["sha256"] == digest(PRIMARY)

        initial_target = target.read_bytes()
        reference = {"type": "library_file", "file_path": source.name}
        request = {"items": [{"file_path": target.name, "lyrics_source": reference}]}
        ambiguous = submit(client, "library.update_lyrics", request, "ambiguous-reference")
        assert ambiguous.status_code == 422, ambiguous.text
        assert ambiguous.json()["detail"] == "resource_lyrics_ambiguous"
        reference.update(tag=lyrics["source"], expected_sha256="0" * 64)
        stale = submit(client, "library.update_lyrics", request, "wrong-digest")
        assert stale.status_code == 422 and stale.json()["detail"] == "resource_digest_mismatch"
        assert target.read_bytes() == initial_target

        reference["expected_sha256"] = lyrics["sha256"]
        response = submit(client, "library.update_lyrics", request, "copy-source")
        assert response.status_code == 202, response.text
        if mode == "strict":
            approval = response.json()["approval"]
            assert client.get(approval["review_path"], headers=HEADERS).status_code == 200
            result = approve(client, approval["approval_id"], "approve-copy")
        else:
            result = wait_for_operation(client, response.json()["operation"]["operation_id"])
        assert result["status"] == "succeeded", result
        row = result["result"]["results"][0]
        assert row["verified"] and row["resource_source"]["sha256"] == digest(PRIMARY)
        reread = read(client, target.name, "read-target")
        assert reread["text"] == PRIMARY and reread["sha256"] == digest(PRIMARY)
        assert all(choice["sha256"] == digest(PRIMARY) for choice in reread["choices"])
        assert source.read_bytes() == original
        if suffix == "mp3":
            assert ID3(target)["TXXX:lyrics_url"].text == ["https://example.invalid/info"]
            assert ID3(target)["TXXX:lyricist"].text == ["Fixture author"]


def test_text_aliases_and_unsupported_binary(tmp_path):
    path = tmp_path / "aliases.mp3"
    tone(path)
    tags = ID3(path)
    tags.add(TXXX(encoding=3, desc="LyRiCs", text=["  first  ", "second"]))
    tags.add(TXXX(encoding=3, desc="lyrics_url", text=["not lyrics"]))
    tags.add(SYLT(encoding=3, lang="eng", format=2, type=1, desc="", text=[("binary", 100)]))
    tags.save(path)
    library = LibraryInspector(tmp_path)
    result = library.evidence_for_file(path.name, include_lyrics=True)["lyrics"]
    assert result["text"] == "  first  "
    assert result["source"] == "TXXX:LyRiCs"
    assert result["sha256"] == digest("  first  ")
    assert {(row["tag"], row["sha256"]) for row in result["choices"]} == {
        ("TXXX:LyRiCs", digest("  first  ")), ("TXXX:LyRiCs", digest("second")), ("SYLT::eng", None),
    }
    with pytest.raises(ValueError, match="resource_lyrics_ambiguous"):
        library.embedded_lyrics(path.name, "TXXX:LyRiCs", None)
    assert library.embedded_lyrics(path.name, "TXXX:LyRiCs", digest("second")) == ("second", "TXXX:LyRiCs")
    with pytest.raises(ValueError, match="resource_lyrics_format_unsupported"):
        library.embedded_lyrics(path.name, "SYLT::eng", None)
