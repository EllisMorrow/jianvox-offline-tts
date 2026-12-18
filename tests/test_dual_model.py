"""Tests for v1.1.0 dual-model registry, legacy upgrade compatibility, resource safety, and model switching."""
import json
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import model_registry
import resource_manager
from reader_core import Reader
from settings import Preferences, write_json


def _create_fake_model(model_dir: Path):
    (model_dir / "speech_tokenizer").mkdir(parents=True, exist_ok=True)
    (model_dir / "config.json").write_text("{}", encoding="utf-8")
    (model_dir / "model.safetensors").write_bytes(b"weights")
    (model_dir / "speech_tokenizer" / "model.safetensors").write_bytes(b"tok")


def _create_fake_runtime(root: Path):
    rt_py = root / "runtime" / "environment" / "Scripts" / "python.exe"
    rt_py.parent.mkdir(parents=True, exist_ok=True)
    rt_py.write_bytes(b"py")
    sp = root / "runtime" / "environment" / "Lib" / "site-packages"
    (sp / "torch").mkdir(parents=True, exist_ok=True)
    (sp / "faster_qwen3_tts").mkdir(parents=True, exist_ok=True)


class FakeModel:
    instances = []
    fail_paths = set()

    def __init__(self, path):
        self.path = Path(path)
        self.available = False
        self.closed = False
        self.seen_styles = []
        FakeModel.instances.append(self)

    def start(self, active=None):
        if str(self.path) in FakeModel.fail_paths:
            raise RuntimeError("simulated load failure")
        self.available = True
        return True

    def stream(self, text, speaker, style, active=None):
        import numpy as np
        self.seen_styles.append(style)
        yield np.ones(2400, dtype=np.float32) * 0.1, 24000, {"total_steps_so_far": 10}

    def close(self):
        self.available = False
        self.closed = True


class FakeOutput:
    def __init__(self, events, callback):
        self.available = True

    def ensure_available(self, timeout=3):
        return True

    def close(self):
        return True


class DualModelTests(unittest.TestCase):
    def setUp(self):
        FakeModel.instances.clear()
        FakeModel.fail_paths.clear()

    def test_registry_controlled_resolution_rejects_arbitrary_paths(self):
        self.assertEqual(model_registry.resolve_model_id(None), "customvoice_1_7b")
        self.assertEqual(model_registry.resolve_model_id(""), "customvoice_1_7b")
        self.assertEqual(model_registry.resolve_model_id("customvoice_0_6b"), "customvoice_0_6b")
        for bad in ("../evil", "C:\\Windows", "customvoice_3b", 123):
            with self.assertRaises(ValueError):
                model_registry.resolve_model_id(bad)

    def test_legacy_config_upgrade_preserves_all_fields_and_is_downgrade_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "settings.json"
            v104_payload = {
                "voice": "vivian",
                "style": "柔和自然",
                "theme": "dark",
                "speed": 1.15,
                "volume": 0.9,
                "color_theme": "celadon",
                "model_enabled": False,
                "download_source": "cn_huawei",
                "future_custom_key": "keep_me",
            }
            write_json(cfg, v104_payload)
            prefs = Preferences.load(cfg)
            self.assertEqual(prefs.model_id, "customvoice_1_7b")
            self.assertEqual(prefs.voice, "vivian")
            self.assertEqual(prefs.style, "柔和自然")
            self.assertEqual(prefs.color_theme, "celadon")
            self.assertFalse(prefs.model_enabled)
            self.assertEqual(prefs.download_source, "cn_huawei")

            prefs.save(cfg)
            # Backup of original v1.0.4 config created
            backup = cfg.with_name("settings.v1.bak.json")
            self.assertTrue(backup.is_file())
            self.assertNotIn("model_id", json.loads(backup.read_text("utf-8")))

            # Unknown fields preserved
            saved = json.loads(cfg.read_text("utf-8"))
            self.assertEqual(saved["future_custom_key"], "keep_me")
            self.assertEqual(saved["model_id"], "customvoice_1_7b")

            # Simulate v1.0.4 reading v1.1.0 settings.json (filtering unknown fields)
            v104_fields = set(Preferences.__dataclass_fields__) - {"model_id"}
            v104_filtered = {k: v for k, v in saved.items() if k in v104_fields}
            self.assertEqual(v104_filtered["voice"], "vivian")
            self.assertEqual(v104_filtered["color_theme"], "celadon")

    def test_independent_resource_status_and_dynamic_disk_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_fake_runtime(root)
            _create_fake_model(root / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice")

            st_17 = resource_manager.get_resource_status(data_root=root, model_id="customvoice_1_7b")
            self.assertTrue(st_17["ready"])
            self.assertTrue(st_17["runtime_ready"])
            self.assertEqual(st_17["installed_count"], 1)

            st_06 = resource_manager.get_resource_status(data_root=root, model_id="customvoice_0_6b")
            self.assertFalse(st_06["ready"])
            self.assertTrue(st_06["runtime_ready"])

            # Adding 0.6B when runtime already exists must NOT require 18 GB
            plan = resource_manager.estimate_install_plan("customvoice_0_6b", include_runtime=True, data_root=root)
            self.assertFalse(plan["need_runtime"])
            self.assertLess(plan["required_free_bytes"], 10 * 1024**3)

    def test_delete_model_safety_and_external_unlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_fake_runtime(root)
            m17 = root / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
            m06 = root / "models" / "Qwen3-TTS-12Hz-0.6B-CustomVoice"
            _create_fake_model(m17)
            _create_fake_model(m06)

            # Cannot delete running model
            with self.assertRaises(RuntimeError):
                resource_manager.delete_model(
                    "customvoice_1_7b", active_model_id="customvoice_1_7b", model_running=True, data_root=root
                )
            self.assertTrue(m17.is_dir())

            # Deleting 0.6B keeps 1.7B and runtime intact
            freed, msg = resource_manager.delete_model(
                "customvoice_0_6b", active_model_id="customvoice_1_7b", model_running=True, data_root=root
            )
            self.assertGreater(freed, 0)
            self.assertFalse(m06.exists())
            self.assertTrue(m17.is_dir())
            self.assertTrue((root / "runtime" / "environment" / "Scripts" / "python.exe").is_file())

    def test_reader_switch_model_and_instruct_gating(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m17 = root / "m17"
            m06 = root / "m06"
            _create_fake_model(m17)
            _create_fake_model(m06)

            events = queue.Queue()
            reader = Reader(
                events, model_path=m17, model_factory=FakeModel, output_factory=FakeOutput,
                model_enabled=True, model_id="customvoice_1_7b",
            )
            try:
                # Wait for initial ready
                deadline = time.monotonic() + 5
                while not reader.ready and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(reader.ready)
                self.assertEqual(reader.loaded_model_id, "customvoice_1_7b")

                # Switch to 0.6B
                reader.switch_model("customvoice_0_6b", m06)
                deadline = time.monotonic() + 5
                while (reader.switching or not reader.ready) and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(reader.ready)
                self.assertEqual(reader.loaded_model_id, "customvoice_0_6b")
                # Previous model instance was closed
                self.assertTrue(FakeModel.instances[0].closed)

                # Submit with non-empty style on 0.6B -> instruct must be stripped to ""
                reader.submit("测试零点六模型。", "serena", "开心地朗读")
                deadline = time.monotonic() + 5
                while not FakeModel.instances[1].seen_styles and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertEqual(FakeModel.instances[1].seen_styles[-1], "")
            finally:
                reader.close()
                reader.thread.join(timeout=3)

    def test_reader_switch_failure_recovers_previous_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m17 = root / "m17"
            m06 = root / "m06"
            _create_fake_model(m17)
            _create_fake_model(m06)
            FakeModel.fail_paths.add(str(m06))

            events = queue.Queue()
            reader = Reader(
                events, model_path=m17, model_factory=FakeModel, output_factory=FakeOutput,
                model_enabled=True, model_id="customvoice_1_7b",
            )
            try:
                deadline = time.monotonic() + 5
                while not reader.ready and time.monotonic() < deadline:
                    time.sleep(0.02)
                reader.switch_model("customvoice_0_6b", m06)
                deadline = time.monotonic() + 5
                while reader.switching and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(reader.ready)
                self.assertEqual(reader.loaded_model_id, "customvoice_1_7b")
            finally:
                reader.close()
                reader.thread.join(timeout=3)

    def test_only_0_6b_installed_with_missing_model_id_falls_back_locally(self):
        """Covers: only 0.6B installed + missing model_id (or downgrade to v1.0.4 and back)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_fake_runtime(root)
            _create_fake_model(root / "models" / "Qwen3-TTS-12Hz-0.6B-CustomVoice")
            st_17 = resource_manager.get_resource_status(data_root=root, model_id="customvoice_1_7b")
            self.assertFalse(st_17["model_ok"])
            self.assertTrue(st_17["models"]["customvoice_0_6b"]["installed"])
            # Switching target to the available local model makes it ready without network
            st_06 = resource_manager.get_resource_status(data_root=root, model_id="customvoice_0_6b")
            self.assertTrue(st_06["ready"])
            self.assertEqual(st_06["installed_count"], 1)

    def test_one_model_corrupted_does_not_block_other_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_fake_runtime(root)
            m17 = root / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
            m06 = root / "models" / "Qwen3-TTS-12Hz-0.6B-CustomVoice"
            _create_fake_model(m17)
            _create_fake_model(m06)
            # Corrupt 0.6B weights
            (m06 / "model.safetensors").unlink()
            st_17 = resource_manager.get_resource_status(data_root=root, model_id="customvoice_1_7b")
            self.assertTrue(st_17["ready"])
            self.assertFalse(st_17["models"]["customvoice_0_6b"]["installed"])

    def test_disabled_model_switch_preserves_disabled_intent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m17 = root / "m17"
            m06 = root / "m06"
            _create_fake_model(m17)
            _create_fake_model(m06)
            events = queue.Queue()
            reader = Reader(
                events, model_path=m17, model_factory=FakeModel, output_factory=FakeOutput,
                model_enabled=False, model_id="customvoice_1_7b",
            )
            try:
                time.sleep(0.1)
                self.assertFalse(reader.ready)
                reader.switch_model("customvoice_0_6b", m06)
                self.assertEqual(reader.model_id, "customvoice_0_6b")
                self.assertFalse(reader.ready)
                self.assertIsNone(reader.loaded_model_id)
            finally:
                reader.close()
                reader.thread.join(timeout=3)

    def test_resource_preparer_0_6b_reuse_and_staging_pipeline(self):
        """Verify ResourcePreparer(mode='model_only', model_id='customvoice_0_6b') stages & verifies."""
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_fake_runtime(root)
            # Create a mini fake manifest for 0.6B with 1 shared file (in 1.7B) and 1 unique file (in downloads)
            shared_bytes = b"shared-tokenizer-data"
            unique_bytes = b"unique-0.6b-weights"
            shared_sha = hashlib.sha256(shared_bytes).hexdigest()
            unique_sha = hashlib.sha256(unique_bytes).hexdigest()

            m17 = root / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
            (m17 / "speech_tokenizer").mkdir(parents=True)
            (m17 / "speech_tokenizer" / "model.safetensors").write_bytes(shared_bytes)
            (m17 / "config.json").write_text("{}", encoding="utf-8")
            (m17 / "model.safetensors").write_bytes(b"17b")

            dl_06 = root / "downloads" / "模型" / "Qwen3-TTS-12Hz-0.6B-CustomVoice"
            dl_06.mkdir(parents=True)
            (dl_06 / "model.safetensors").write_bytes(unique_bytes)
            (dl_06 / "config.json").write_text("{}", encoding="utf-8")
            cfg_sha = hashlib.sha256(b"{}").hexdigest()

            mini_manifest = {
                "schema": 1,
                "model_id": "customvoice_0_6b",
                "files": [
                    {"path": "模型/Qwen3-TTS-12Hz-0.6B-CustomVoice/config.json", "size": 2, "sha256": cfg_sha, "urls": []},
                    {"path": "模型/Qwen3-TTS-12Hz-0.6B-CustomVoice/model.safetensors", "size": len(unique_bytes), "sha256": unique_sha, "urls": []},
                    {"path": "模型/Qwen3-TTS-12Hz-0.6B-CustomVoice/speech_tokenizer/model.safetensors", "size": len(shared_bytes), "sha256": shared_sha, "urls": []},
                ],
            }
            events = []
            with patch.object(resource_manager, "load_model_manifest", return_value=mini_manifest):
                prep = resource_manager.ResourcePreparer(
                    lambda k, d: events.append((k, d)),
                    data_root=root,
                    model_id="customvoice_0_6b",
                    mode="model_only",
                )
                prep.run()
            self.assertTrue(any(k == "res_done" for k, _ in events))
            # Shared file was reused from 1.7B and staged into 0.6B
            staged = root / "models" / "Qwen3-TTS-12Hz-0.6B-CustomVoice" / "speech_tokenizer" / "model.safetensors"
            self.assertTrue(staged.is_file())
            self.assertEqual(staged.read_bytes(), shared_bytes)


if __name__ == "__main__":
    unittest.main()
