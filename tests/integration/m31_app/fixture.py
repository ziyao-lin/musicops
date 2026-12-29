import os
import hashlib
from pathlib import Path
from test_m31_lyrics_tag_consistency import dual_mp3, tone
from musicops.api import create_app
from musicops.library import LibraryInspector

root = Path(os.environ["FIXTURE_STATE"]) / "music"
root.mkdir(parents=True)
dual_mp3(root / "source.mp3")
dual_mp3(root / "target.mp3", "stale fixture text")
tone(root / "target.flac")

def fixture_lrc(prefix):
    return "\n" + "\n".join(f"[00:{i:02d}.00]{prefix} synthetic integration test {i}" for i in range(44)) + "\n"

class LyricsFixture:
    def fetch(self, **kwargs):
        original = fixture_lrc("Original")
        translated = fixture_lrc("Translation")
        return {"ok": True, **kwargs, "canonical_lrc": original, "translated_lrc": translated,
                "canonical_lrc_sha256": hashlib.sha256(original.encode()).hexdigest(),
                "translated_lrc_sha256": hashlib.sha256(translated.encode()).hexdigest()}

app = create_app(root.parent / "state", "legacy-fixture", library_inspector=LibraryInspector(root),
                 lyrics_provider=LyricsFixture(), mutation_mode=os.environ["FIXTURE_MODE"],
                 chatgpt_token_sha256=hashlib.sha256(("ab"*32).encode()).hexdigest())
