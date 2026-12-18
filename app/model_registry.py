"""Centralized, controlled registry of supported offline TTS models."""
from __future__ import annotations

from dataclasses import dataclass

DEFAULT_MODEL_ID = "customvoice_1_7b"
SHARED_RUNTIME_ID = "qwen3_tts_cu128_py312"

BUILTIN_VOICES: tuple[str, ...] = (
    "serena",
    "vivian",
    "uncle_fu",
    "dylan",
    "eric",
    "ryan",
    "aiden",
    "ono_anna",
    "sohee",
)


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    name: str
    full_name: str
    short_label: str
    repo_id: str
    dir_name: str
    model_type: str
    tags: tuple[str, ...]
    description: str
    feature_summary: str
    sample_rate: int
    supported_voices: tuple[str, ...]
    supports_instruct: bool
    supports_streaming: bool
    runtime_env_id: str
    manifest_file: str
    revision: str


MODELS: dict[str, ModelSpec] = {
    "customvoice_1_7b": ModelSpec(
        model_id="customvoice_1_7b",
        name="Qwen3-TTS 1.7B",
        full_name="Qwen3-TTS 1.7B CustomVoice",
        short_label="1.7B · 高品质",
        repo_id="Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        dir_name="Qwen3-TTS-12Hz-1.7B-CustomVoice",
        model_type="custom_voice",
        tags=("高品质", "推荐"),
        feature_summary="9种音色 · 10种语言 · 支持语气描述",
        description="适合高品质朗读、长文章及音频导出。",
        sample_rate=24000,
        supported_voices=BUILTIN_VOICES,
        supports_instruct=True,
        supports_streaming=True,
        runtime_env_id=SHARED_RUNTIME_ID,
        manifest_file="download_manifest.json",
        revision="ae999bce1d1356e93686274865bc72744daab1a5",
    ),
    "customvoice_0_6b": ModelSpec(
        model_id="customvoice_0_6b",
        name="Qwen3-TTS 0.6B",
        full_name="Qwen3-TTS 0.6B CustomVoice",
        short_label="0.6B · 轻量",
        repo_id="Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
        dir_name="Qwen3-TTS-12Hz-0.6B-CustomVoice",
        model_type="custom_voice",
        tags=("轻量",),
        feature_summary="9种音色 · 10种语言 · 较低模型资源需求",
        description="适合轻量化使用，不支持语气描述。",
        sample_rate=24000,
        supported_voices=BUILTIN_VOICES,
        supports_instruct=False,
        supports_streaming=True,
        runtime_env_id=SHARED_RUNTIME_ID,
        manifest_file="model_manifest_0_6b.json",
        revision="3b07e1843e41f3863f213c84e7003ad836a059c6",
    ),
}

MODEL_ORDER: tuple[str, ...] = ("customvoice_1_7b", "customvoice_0_6b")


def is_valid_model_id(value: object) -> bool:
    return isinstance(value, str) and value in MODELS


def resolve_model_id(value: object) -> str:
    if value is None or value == "":
        return DEFAULT_MODEL_ID
    if not isinstance(value, str) or value not in MODELS:
        raise ValueError(f"不支持的模型标识：{value!r}")
    return value


def get_model(model_id: str | None = None) -> ModelSpec:
    return MODELS[resolve_model_id(model_id)]


def list_models() -> tuple[ModelSpec, ...]:
    return tuple(MODELS[mid] for mid in MODEL_ORDER)
