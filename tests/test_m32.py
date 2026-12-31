"""Real synthetic files and the public HTTP lifecycle. No external media."""
from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient
from mutagen.flac import FLAC

from conftest import HEADERS, TOKEN, approve, submit, tone, wait_for_operation
from musicops.api import create_app
from musicops.library import LibraryInspector
from test_discovery_selection import ARTIST, FILE, TITLE, search, setup_service, target_for
from test_staged_import import _app, _audio_fixture, _metadata_fetch, _seed_download


def read(client, request_id, **fields):
    response = client.post("/operations?wait_seconds=5", headers=HEADERS, json={
        "request_id": request_id, "action": "library.read", "input": fields,
    })
    assert response.status_code == 200 and not response.json()["wait"]["timed_out"]
    op = response.json()["operation"]
    assert op["status"] == "succeeded"
    return op


def test_selector_parity_and_omitted_resources(tmp_path):
    app, library, song, calls = setup_service(tmp_path)
    path = library.library_root / FILE
    path.unlink()
    tone(path)
    audio = FLAC(path)
    audio["title"], audio["artist"], audio["album"] = TITLE, ARTIST, "Fixture Album"
    audio["lyrics"] = "fixture text"
    audio.save()
    song["size"] = str(path.stat().st_size)
    library.evidence_for_file = LibraryInspector(library.library_root).evidence_for_file
    with TestClient(app) as client:
        source = target_for(search(client))
        selectors = [{"file_path": FILE}, {"index_song_id": "chosen"}, {"source": source}]
        for i, selector in enumerate(selectors):
            op = read(client, f"read-selected-{i}", **selector)
            data = op["result"]
            assert data["file_path"] == FILE and data["file_identity"]["size_bytes"] == path.stat().st_size
            assert data["lyrics"]["sha256"] == hashlib.sha256(b"fixture text").hexdigest()
            assert "text" not in data["lyrics"] and data["lyrics"]["status"] == "present"
            assert data["cover"]["status"] == "absent"
            narrow_op = read(client, f"only-audio-{i}", include=["metadata", "audio"], **selector)
            assert "歌词未请求" in narrow_op["summary"] and "封面未请求" in narrow_op["summary"]
            narrow = narrow_op["result"]
            for key in ("lyrics", "cover"):
                assert narrow[key] == {"requested": False, "status": "not_requested"}
        missing = read(client, "missing-exact-1", file_path="no.flac")["result"]
        assert missing["match_status"] == "not_found" and "present" not in missing["lyrics"]
        song["size"] = "1"
        stale = read(client, "stale-index-1", source=source)["result"]
        assert stale["match_status"] == "inconclusive" and "present" not in stale["lyrics"]


def test_compare_retained_read_and_refuse_partial(tmp_path):
    music = tmp_path / "fixture.flac"
    tone(music)
    old = FLAC(music)
    old["lyrics"] = ["first", "second"]
    old["comment"] = ["one", "two"]
    old["title"] = "Initial"
    old.save()
    app = create_app(tmp_path / "state", TOKEN, library_inspector=LibraryInspector(tmp_path))
    with TestClient(app) as client:
        before = read(client, "initial-read", file_path=music.name)
        old["lyrics"] = "second"
        old["title"] = "New"
        del old["comment"]
        old["artist"] = "Singer"
        old.save()
        current = read(client, "current-read", file_path=music.name)
        partial = read(client, "partial-read", file_path=music.name, include=["audio"])
        url = "/operations/" + current["operation_id"] + "?compare_to="
        assert client.get(url + partial["operation_id"], headers=HEADERS).status_code == 422
        diff = client.get(url + before["operation_id"], headers=HEADERS).json()["comparison"]["resource_diff"]
        assert {"resource": "lyrics", "sha256": hashlib.sha256(b"second").hexdigest()} in diff["preserved"]
        assert any(c.get("key") == "artist" for c in diff["added"])
        assert any(c.get("key") == "comment" for c in diff["lost"])
        assert any(c.get("key") == "title" for c in diff["modified"])
        assert any(c.get("resource") == "lyrics" for c in diff["lost"])
        assert "first" not in str(diff) and "second'" not in str(diff)


def test_cross_path_loss_visible_and_drift_blocks_execution(tmp_path):
    from mutagen.flac import Picture
    from test_discovery_selection import COVER

    app, root, provider, _ = _app(tmp_path, cover=False)
    source_id = _seed_download(app, explicit=False, quality="HQ")
    old = root / "older.flac"
    _audio_fixture(old, frequency=330)
    tags = FLAC(old)
    tags["custom"] = "private value"
    tags["lyrics"] = "preserve this"
    pic = Picture()
    pic.data, pic.mime = COVER, "image/png"
    tags.add_picture(pic)
    tags.save()
    with TestClient(app) as client:
        original = read(client, "original-file", file_path=old.name)
        response = submit(client, "library.import.prepare", {
            "temporary_file_id": source_id, "metadata_operation_id": _metadata_fetch(client, provider),
            "provider_track_id": "track-1", "manifest_sha256": provider.digest,
            "content_rating": "unknown", "lyrics_source": {"type": "library_file", "file_path": old.name},
        }, "cross-prepare")
        prepared = wait_for_operation(client, response.json()["operation"]["operation_id"])
        assert prepared["status"] == "succeeded", prepared.get("error")
        result = prepared["result"]
        diff = result["comparisons"][0]["resource_diff"]
        assert any(c.get("key") == "custom" for c in diff["lost"])
        assert any(c["resource"] == "cover" for c in diff["lost"])
        assert any(c["resource"] == "lyrics" for c in diff["preserved"])
        assert "private value" not in str(diff)
        assert result["audio_evidence"]["declared"]["tier"] == "HQ"
        assert result["audio_evidence"]["measured"]["sample_rate_hz"] > 0
        assert client.get(f"/operations/{prepared['operation_id']}?compare_to={original['operation_id']}",
                          headers=HEADERS).json()["comparison"]["resource_diff"] == diff
        payload = {"staged_file_id": result["staged_file"]["temporary_file_id"]}
        approval = submit(client, "library.import", payload, "cross-publish").json()["approval"]
        tags["custom"] = "changed"
        tags.save()
        failed = approve(client, approval["approval_id"], "cross-approved")
        assert failed["status"] == "failed"
        assert failed["error"]["code"] == "original_changed_or_backup_unverified"
        assert not (root / result["target_file_path"]).exists() and old.exists()


def test_help_constraints_and_validation_layers(tmp_path):
    app = create_app(tmp_path, TOKEN, start_worker=False)
    with TestClient(app) as client:
        page = client.get("/protocol?topic=files", headers=HEADERS).json()
        assert page["level"] == "L1"
        contracts = client.get(page["contracts_batch"], headers=HEADERS).json()["actions"]
        rule = next(r for r in contracts if r["name"] == "library.read")["constraints"][0]
        bad = submit(client, "library.read", {"file_path": "x", "index_song_id": "y"}, "conflict-ids").json()
        assert bad["validation_stage"] == "input" and not bad["operation_created"]
        assert bad["errors"][0]["correction"] == rule["correction"]
        assert submit(client, "navidrome.verify", {
            "file_path": "x", "expected_metadata": {"typo": "never checked"},
        }, "bad-index-claim").status_code == 422
        assert not app.state.store.list_operations()


def test_invalid_resources_not_absent(tmp_path, monkeypatch):
    from types import SimpleNamespace

    class Unreadable(dict):
        def keys(self):
            raise OSError("broken tag directory")

    monkeypatch.setattr("musicops.library.MutagenFile", lambda path: SimpleNamespace(tags=Unreadable()))
    (tmp_path / "broken.mp3").touch()
    row = LibraryInspector(tmp_path).evidence_for_file("broken.mp3")
    for key in ("lyrics", "cover"):
        assert row[key]["present"] is None and row[key]["status"] == "incomplete"


def test_metadata_edit_exposes_custom_tag_preservation(tmp_path):
    app, root, _, _ = _app(tmp_path, mutation_mode="personal_auto")
    path = root / " leading-space.flac"
    tone(path)
    tags = FLAC(path)
    tags["rating"] = "owner value"
    tags["lyrics"] = "sample"
    tags.save()
    with TestClient(app) as client:
        response = submit(client, "library.update_metadata", {"patches": [
            {"file_path": path.name, "fields": {"artist": "Edited"}},
        ]}, "edit-metadata-1")
        edited = wait_for_operation(client, response.json()["operation"]["operation_id"])
        assert edited["status"] == "succeeded"
        diff = edited["result"]["results"][0]["resource_diff"]
        assert {"resource": "tags", "key": "rating"} in diff["preserved"]
        assert any(c["resource"] == "lyrics" for c in diff["preserved"])
        assert diff["lost"] == []


def test_index_mismatch_does_not_prove_absence(tmp_path):
    from conftest import FakeNavidrome

    class Present(FakeNavidrome):
        def path_evidence(self, **kwargs):
            return {"ok": True, "matched": False, "path_matched": True, "metadata_matched": False}

    app = create_app(tmp_path, TOKEN, navidrome_client=Present())
    with TestClient(app) as client:
        reply = submit(client, "navidrome.verify", {
            "expected_metadata": {"artist": "Other"}, "expected_present": False, "file_path": FILE,
        }, "verify-wrong-metadata")
        failed = wait_for_operation(client, reply.json()["operation"]["operation_id"])
        assert failed["error"]["code"] == "navidrome_absence_unconfirmed"
