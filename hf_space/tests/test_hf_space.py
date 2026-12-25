"""GPU-independent unit tests for hf_space/app.py.

Validates fail-closed auth, input guards, all 9 speakers, WAV integrity & cleanup,
health response privacy, unloaded-model honesty, and @spaces.GPU scoping without
requiring a GPU, network access, or the Linux-only `spaces` package.
"""

from __future__ import annotations

import ast
import importlib
import os
import sys
import tempfile
import time
import types
import wave
from pathlib import Path

import gradio as gr
import numpy as np
import pytest

HF_SPACE_DIR = Path(__file__).resolve().parents[1]
APP_FILE = HF_SPACE_DIR / "app.py"


def _install_spaces_stub() -> None:
    if "spaces" not in sys.modules:
        fake = types.ModuleType("spaces")

        def gpu(duration: int = 60):
            def decorator(fn):
                return fn

            return decorator

        fake.GPU = gpu
        sys.modules["spaces"] = fake


def _load_app_module(monkeypatch: pytest.MonkeyPatch, *, api_key: str, allow_insecure: str = "0"):
    _install_spaces_stub()
    monkeypatch.setenv("SAYSO_SKIP_STARTUP_LOAD", "1")
    monkeypatch.setenv("INFERENCE_API_KEY", api_key)
    monkeypatch.setenv("SAYSO_ALLOW_INSECURE_LOCAL_TEST", allow_insecure)

    if str(HF_SPACE_DIR) not in sys.path:
        sys.path.insert(0, str(HF_SPACE_DIR))
    sys.modules.pop("app", None)
    return importlib.import_module("app")


def test_only_synthesis_helper_uses_zerogpu_decorator():
    tree = ast.parse(APP_FILE.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                src = ast.unparse(dec)
                if "spaces.GPU" in src:
                    found.append((node.name, src))
    assert len(found) == 1
    assert found[0][0] == "_synthesize_on_gpu"


def test_missing_api_key_fails_startup_in_production(monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(RuntimeError, match="INFERENCE_API_KEY is required"):
        _load_app_module(monkeypatch, api_key="", allow_insecure="0")


def test_missing_api_key_allowed_only_with_explicit_local_flag(monkeypatch: pytest.MonkeyPatch):
    mod = _load_app_module(monkeypatch, api_key="", allow_insecure="1")
    mod._verify_api_key("")
    res = mod.health(api_key="")
    assert res["status"] == "degraded"


def test_invalid_and_valid_api_keys_across_endpoints(monkeypatch: pytest.MonkeyPatch):
    mod = _load_app_module(monkeypatch, api_key="super-secret-token")

    for fn_call in (
        lambda: mod.health(api_key=""),
        lambda: mod.health(api_key="wrong"),
        lambda: mod.transcribe(None, api_key="wrong"),
        lambda: mod.synthesize("Hello", api_key="wrong"),
    ):
        with pytest.raises(gr.Error, match="Unauthorized"):
            fn_call()

    hl = mod.health(api_key="super-secret-token")
    assert hl["status"] == "degraded"
    assert hl["whisper"]["ready"] is False
    assert hl["tts"]["ready"] is False
    # Health payload must not expose secrets, filesystem paths, or raw host RAM
    raw_hl = str(hl)
    assert "super-secret-token" not in raw_hl
    assert "system_ram" not in raw_hl
    assert "process_rss" not in raw_hl


def test_invalid_audio_inputs_rejected(monkeypatch: pytest.MonkeyPatch):
    mod = _load_app_module(monkeypatch, api_key="k")

    with pytest.raises(gr.Error, match="No audio file"):
        mod.transcribe(None, api_key="k")

    with pytest.raises(gr.Error, match="does not exist"):
        mod.transcribe("/nonexistent/path/audio.wav", api_key="k")

    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f_ext:
        f_ext.write(b"x" * 256)
        bad_ext = f_ext.name
    try:
        with pytest.raises(gr.Error, match="Unsupported audio format"):
            mod.transcribe(bad_ext, api_key="k")
    finally:
        os.remove(bad_ext)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f_tiny:
        f_tiny.write(b"tiny")
        tiny_path = f_tiny.name
    try:
        with pytest.raises(gr.Error, match="empty or too short"):
            mod.transcribe(tiny_path, api_key="k")
    finally:
        os.remove(tiny_path)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f_big:
        f_big.truncate(mod.MAX_AUDIO_BYTES + 1)
        big_path = f_big.name
    try:
        with pytest.raises(gr.Error, match="size limit"):
            mod.transcribe(big_path, api_key="k")
    finally:
        os.remove(big_path)


def test_invalid_speaker_and_text_rejected(monkeypatch: pytest.MonkeyPatch):
    mod = _load_app_module(monkeypatch, api_key="k")

    with pytest.raises(gr.Error, match="empty"):
        mod.synthesize("   ", api_key="k")

    with pytest.raises(gr.Error, match="maximum length"):
        mod.synthesize("x" * (mod.MAX_TEXT_CHARS + 1), api_key="k")

    with pytest.raises(gr.Error, match="Unsupported speaker"):
        mod.synthesize("Hello", speaker="unknown_voice", api_key="k")


def test_unavailable_models_fail_honestly(monkeypatch: pytest.MonkeyPatch):
    mod = _load_app_module(monkeypatch, api_key="k")

    # Prevent auto-init inside transcribe from touching HF Hub during local unit test
    monkeypatch.setattr(mod, "_init_whisper", lambda: None)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f_wav:
        f_wav.write(b"RIFF" + b"\x00" * 512)
        wav_path = f_wav.name
    try:
        with pytest.raises(gr.Error, match="unavailable"):
            mod.transcribe(wav_path, api_key="k")
    finally:
        os.remove(wav_path)

    with pytest.raises(gr.Error, match="unavailable"):
        mod.synthesize("Hello world", speaker="ryan", api_key="k")


def test_all_nine_speakers_produce_valid_wav_and_cleanup_stale(monkeypatch: pytest.MonkeyPatch):
    mod = _load_app_module(monkeypatch, api_key="k")
    mod._tts_model = object()
    mod._tts_model_speakers = list(mod.SUPPORTED_SPEAKERS)

    def fake_gpu_synth(text, speaker, language, instruct):
        sr = 24000
        t = np.linspace(0, 0.1, int(sr * 0.1), endpoint=False, dtype=np.float32)
        return 0.1 * np.sin(2 * np.pi * 440.0 * t), sr, 0.05

    monkeypatch.setattr(mod, "_synthesize_on_gpu", fake_gpu_synth)
    monkeypatch.setattr(mod, "TEMP_WAV_TTL_SECONDS", 1)
    monkeypatch.setattr(mod, "MAX_TEMP_WAVS", 3)

    generated = []
    for sp in ["Aiden", "DYLAN", "eric", "Ono_Anna", "Ryan", "Serena", "Sohee", "Uncle_Fu", "Vivian"]:
        wav_path, meta = mod.synthesize("Testing speaker.", speaker=sp, api_key="k")
        assert meta["speaker"] == sp.lower()
        assert meta["sample_rate"] == 24000
        assert meta["wav_bytes"] > 44
        with wave.open(wav_path, "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 24000
            assert wf.getnframes() > 0
        generated.append(Path(wav_path))

    # Count bound prunes older WAV files automatically
    existing = [p for p in generated if p.exists()]
    assert len(existing) <= 3

    # TTL cleanup prunes remaining entries after expiration
    removed = mod._cleanup_stale_wavs(now=time.time() + 10)
    assert removed >= len(existing)
    for p in generated:
        assert not p.exists()


def test_gpu_error_formatting_honest(monkeypatch: pytest.MonkeyPatch):
    mod = _load_app_module(monkeypatch, api_key="k")
    assert "quota" in mod._format_gpu_error(RuntimeError("ZeroGPU quota exceeded")).lower()
    assert "allocation" in mod._format_gpu_error(RuntimeError("No GPU allocation available")).lower()
    assert "out of memory" in mod._format_gpu_error(RuntimeError("CUDA out of memory")).lower()
    assert "check server logs" in mod._format_gpu_error(RuntimeError("secret internal path")).lower()
