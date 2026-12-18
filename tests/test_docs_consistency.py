"""Lightweight offline consistency checks for public documentation and media."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC_FILES = [
    ROOT / "README.md",
    ROOT / "README.en.md",
    ROOT / "docs" / "QUICKSTART.md",
    ROOT / "docs" / "VALIDATION.md",
]


class DocsConsistencyTests(unittest.TestCase):
    def test_no_file_uri_or_personal_paths_in_public_docs(self):
        forbidden = ("file:///", "C:\\Users\\lulu", "D:\\软件编写")
        for doc in DOC_FILES:
            text = doc.read_text(encoding="utf-8")
            for bad in forbidden:
                self.assertNotIn(bad, text, f"Forbidden local reference {bad!r} in {doc.name}")

    def test_local_markdown_and_image_links_exist(self):
        link_re = re.compile(r'(?:src|href|srcset)="([^"]+)"|\[[^\]]+\]\(([^)]+)\)')
        for doc in DOC_FILES:
            text = doc.read_text(encoding="utf-8")
            for m in link_re.finditer(text):
                target = (m.group(1) or m.group(2) or "").strip()
                if not target or target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                target = target.split("#", 1)[0]
                if not target:
                    continue
                resolved = (doc.parent / target).resolve()
                self.assertTrue(resolved.exists(), f"Broken local link {target!r} in {doc.relative_to(ROOT)}")

    def test_public_audio_samples_exist(self):
        audio_dir = ROOT / "docs" / "audio"
        expected = [
            "zh_article_1_7b.mp3", "zh_article_0_6b.mp3",
            "en_article_1_7b.mp3", "en_article_0_6b.mp3",
            "mixed_num_1_7b.mp3", "mixed_num_0_6b.mp3",
            "polyphone_1_7b.mp3", "polyphone_0_6b.mp3",
        ]
        for fname in expected:
            fpath = audio_dir / fname
            self.assertTrue(fpath.is_file() and fpath.stat().st_size > 1000, f"Missing audio sample: {fname}")

    def test_install_docs_point_to_latest_release_not_stale_v10x(self):
        for doc in (ROOT / "README.md", ROOT / "README.en.md", ROOT / "docs" / "QUICKSTART.md"):
            text = doc.read_text(encoding="utf-8")
            self.assertIn("/releases/latest", text, f"{doc.name} should link to /releases/latest")
            self.assertNotIn("releases/tag/v1.0.", text, f"{doc.name} still points to stale v1.0.x release")
            self.assertNotIn("releases/download/v1.0.", text, f"{doc.name} still downloads stale v1.0.x zip")

    def test_zh_en_readme_model_metrics_and_manifest_consistency(self):
        import json
        m17_all = json.loads((ROOT / "scripts" / "download_manifest.json").read_text(encoding="utf-8"))["files"]
        m06_files = json.loads((ROOT / "scripts" / "model_manifest_0_6b.json").read_text(encoding="utf-8"))["files"]
        m17_bytes = sum(f["size"] for f in m17_all if "Qwen3-TTS-12Hz-1.7B-CustomVoice/" in f["path"])
        m06_bytes = sum(f["size"] for f in m06_files)
        s17 = f"{m17_bytes / 1024**3:.2f} GiB"
        s06 = f"{m06_bytes / 1024**3:.2f} GiB"
        zh = (ROOT / "README.md").read_text(encoding="utf-8")
        en = (ROOT / "README.en.md").read_text(encoding="utf-8")
        for token in (s17, s06, "7.49 GiB", "5.61 GiB", "1.69 GiB", "8 GB", "6 GB", "16 GB"):
            self.assertIn(token, zh, f"Missing {token} in README.md")
            self.assertIn(token, en, f"Missing {token} in README.en.md")

    def test_public_audio_urls_map_to_existing_files(self):
        url_re = re.compile(r"https://raw\.githubusercontent\.com/[^/]+/[^/]+/main/(docs/audio/[A-Za-z0-9_.-]+\.mp3)")
        for doc in (ROOT / "README.md", ROOT / "README.en.md"):
            text = doc.read_text(encoding="utf-8")
            matches = url_re.findall(text)
            self.assertEqual(len(matches), 8, f"Expected 8 audio links in {doc.name}")
            for rel in matches:
                self.assertTrue((ROOT / rel).is_file(), f"Audio link target missing: {rel}")


if __name__ == "__main__":
    unittest.main()
