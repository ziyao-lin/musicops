import wave

from musicops import remote_stt


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"text": "say pussy now"}


def test_remote_stt_records_source_and_audio_clip_hashes(tmp_path, monkeypatch):
    audio = tmp_path / "song.mp3"
    audio.write_bytes(b"audio-bytes")

    def fake_run(command, **_kwargs):
        with wave.open(command[-1], "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(bytes(32000))

    monkeypatch.setattr(remote_stt.subprocess, "run", fake_run)
    monkeypatch.setattr(remote_stt.httpx, "post", lambda *_args, **_kwargs: FakeResponse())
    monkeypatch.setenv("MUSIC_STT_MODEL_ACCURATE", "server-selected-stt")
    payload = {
        "request_id": "request-1",
        "file_path": "song.mp3",
        "source": {"kind": "library", "file_path": "song.mp3"},
        "canonical_lrc_sha256": "a" * 64,
        "quality": "accurate",
        "purpose": "masked_lyrics_stt",
        "markers": [{
            "marker_id": "marker-1",
            "timestamp": "00:01.000",
            "marker_text": "****",
            "line_sha256": "b" * 64,
            "start_seconds": 0,
            "duration_seconds": 4.5,
            "candidates": ["pussy", "fuck"],
        }],
    }

    result = remote_stt.run_remote_clip_stt(audio, payload)
    rejected = remote_stt.run_remote_clip_stt(tmp_path / "missing.mp3", payload)

    assert result["ok"] is True
    assert len(result["audio_sha256"]) == 64
    assert len(result["evidence"][0]["clip_sha256"]) == 64
    assert result["evidence"][0]["transcript"] == "say pussy now"
    assert result["model"] == "server-selected-stt"
    assert result["purpose"] == "masked_lyrics_stt"
    assert result["evidence"][0]["purpose"] == "masked_lyrics_stt"
    assert result["evidence"][0]["provider"] == "openai_compatible_stt"
    assert len(result["evidence"][0]["evidence_sha256"]) == 64
    assert result["source"]["kind"] == "library"
    assert result["source"]["sha256"] == result["audio_sha256"]
    assert rejected["ok"] is False


def test_actual_clip_bounds_and_empty_input(tmp_path, monkeypatch):
    audio = tmp_path / "fixture.wav"
    with wave.open(str(audio), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(65 * 32000))
    sent = []

    def capture(*args, files, **kwargs):
        with wave.open(files["file"][1]) as wav:
            sent.append(wav.getnframes() / wav.getframerate())
        return FakeResponse()

    monkeypatch.setattr(remote_stt.httpx, "post", capture)
    for start, end, expected in [(1, 61, 60), (1, 1.2, .2), (64, 76, 1), (66, 68, 0)]:
        result = remote_stt.run_remote_clip_stt(audio, {"start_seconds": start, "end_seconds": end})
        row, = result["evidence"]
        assert row["duration_seconds"] == expected
        assert row["end_seconds"] == start + expected
        assert row["requested_duration_seconds"] == end - start
        assert result["ok"] == bool(expected)
    assert row["error"] == "empty_audio_clip"
    remote_stt.run_remote_clip_stt(audio, {"purpose": "masked_lyrics_stt", "markers": [
        {"marker_id": "first", "duration_seconds": 20}]})
    assert sent == [60, .2, 1, 15]
