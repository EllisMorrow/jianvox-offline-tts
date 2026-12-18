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


if __name__ == "__main__":
    unittest.main()
