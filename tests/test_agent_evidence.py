import json

from fastapi.testclient import TestClient

from conftest import FakeLibrary, FakeNavidrome, HEADERS, TOKEN, approve, submit
from musicops.actions import registry_digest
from musicops.api import create_app
from musicops.lyrics_provider import LyricsProviderClient


def test_private_advice_and_live_examples(tmp_path, monkeypatch):
    private = tmp_path / "advice.json"
    private.write_text(json.dumps({"quality": "fixture-private-advice"}))
    monkeypatch.setenv("MUSICOPS_HELP_FILE", str(private))
    app = create_app(tmp_path, TOKEN, start_worker=False)
    with TestClient(app) as client:
        def get(path):
            return client.get(path, headers=HEADERS).json()

        start = get("/protocol?topic=start")
        assert "fixture-private" not in json.dumps(start)
        path = start["topics"]["quality"]["get"]
        assert client.get(path).status_code == 401
        assert get(path)["owner_preferences"] == "fixture-private-advice"
        names = set()
        for link in start["topics"].values():
            page = get(link["get"])
            for row in get(page["contracts_batch"])["actions"]:
                names.add(row["name"])
        full = get("/actions?full=true")
        assert "fixture-private" not in json.dumps(full)
        assert len(names) == len(full["actions"]) == 26
        for row in full["actions"]:
            action = app.state.action_registry[row["name"]]
            action.input_model.model_validate(row["guidance"]["example"]["input"])
            assert not row["guidance"]["summary"].startswith("Execute ")
        assert registry_digest(app.state.action_registry) == start["schema_digest"]
        assert not app.state.store.list_operations()


def test_interrupted_batch_retains_verified_unknown_and_skipped(tmp_path):
    class Interrupted(FakeLibrary):
        def move_file(self, *, file_path, target_file_path):
            if file_path.endswith("Two.flac"):
                raise PermissionError("private details")
            return super().move_file(file_path=file_path, target_file_path=target_file_path)

    library = Interrupted()
    library.files["Artist/Album/Three.flac"] = library._row("Three")
    app = create_app(tmp_path, TOKEN, library_inspector=library, navidrome_client=FakeNavidrome(),
                     mutation_mode="strict")
    with TestClient(app) as client:
        request = {"items": [{"file_path": f"Artist/Album/{n}.flac", "target_file_path": f"{n}.flac"}
                             for n in ("One", "Two", "Three")]}
        preview = submit(client, "library.move", request, "batch-io-preview").json()["approval"]
        assert "仅预演" in preview["summary"]
        op = approve(client, preview["approval_id"], "batch-io-execute")
        assert op["status"] == "uncertain"
        assert "成功 1，失败 0，跳过 1，未知 1" in op["summary"]
        a, b, c = op["result"]["results"]
        assert a["ok"] and b["uncertain"] and c["skipped"]
        assert "权限" in b["summary"] and "private details" not in str(op)
        assert "One.flac" in library.files and "Three.flac" not in library.files
        assert "summary" not in app.state.store.get_operation(op["operation_id"]).result["results"][0]
        reused = submit(client, "library.move", request, "batch-io-preview").json()
        assert reused["reused"] and "已消费" in reused["approval"]["summary"]


def test_empty_source_vs_outage_and_scan_acceptance(tmp_path, monkeypatch):
    provider = LyricsProviderClient()
    calls = []

    def search(**kw):
        calls.append(kw)
        if kw["title"] == "Offline":
            raise ConnectionError()
        return []

    monkeypatch.setattr(provider, "_search_lrclib", search)
    monkeypatch.setattr(provider, "fetch", lambda **kw: {"ok": False, "detail": "lyrics_not_found"})
    app = create_app(tmp_path, TOKEN, lyrics_provider=provider, navidrome_client=FakeNavidrome())
    with TestClient(app) as client:
        def run(key, action, data):
            return client.post("/operations?wait_seconds=5", headers=HEADERS,
                               json={"action": action, "input": data, "request_id": key}).json()["operation"]

        empty = run("empty-result", "lyrics.search", {"title": "Empty", "quality": "fast"})
        assert empty["status"] == "succeeded" and "0 个候选" in empty["summary"]
        down = run("failed-result", "lyrics.search", {"title": "Offline", "quality": "fast"})
        assert down["status"] == "failed" and "查询失败" in down["summary"]
        assert len(calls) == 2
        missing = run("missing-text", "lyrics.fetch", {"provider": "lrclib", "provider_id": "1"})
        assert missing["status"] == "failed" and missing["attempts"] == 1
        assert "所选来源" in missing["summary"] and not missing["error"]["retryable"]
        refresh = run("refresh-accepted", "navidrome.refresh", {})
        assert "非完成" in refresh["summary"]
