#!/usr/bin/env python3
"""Offline unit tests for scripts/llm_asr.py (path detection, cleanup, max_new_tokens=128)."""

import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from llm_asr import (  # noqa: E402
    DEFAULT_MAX_NEW_TOKENS,
    audio_has_speech,
    clamp_max_new_tokens,
    clean_asr_transcript,
    inspect_local_model_path,
    is_likely_silence_hallucination,
    samples_to_wav_bytes,
)


def test_max_new_tokens_clamp():
    assert DEFAULT_MAX_NEW_TOKENS == 128
    assert clamp_max_new_tokens(128) == 128
    assert clamp_max_new_tokens(None) == 128
    assert clamp_max_new_tokens(4) == 16
    assert clamp_max_new_tokens(9999) == 512


def test_clean_asr_transcript():
    assert clean_asr_transcript("language Chinese<asr_text>打开网易云音乐搜索稻花香", family="qwen3-asr") == "打开网易云音乐搜索稻花香"
    assert clean_asr_transcript("<think>language Chinese</think>播放青花瓷", family="qwen3-asr") == "播放青花瓷"
    assert clean_asr_transcript("“打开浏览器”", family="glm-asr-nano") == "打开浏览器"
    assert clean_asr_transcript("language English<asr_text>open chrome", family="qwen3-asr") == "open chrome"


def test_samples_to_wav_bytes():
    samples = np.zeros(1600, dtype=np.float32)
    raw = samples_to_wav_bytes(samples, 16000)
    assert raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"
    assert len(raw) == 44 + 1600 * 2


def test_inspect_gguf_and_transformers_dirs():
    with tempfile.TemporaryDirectory(prefix="skydive-llm-asr-") as tmp:
        root = Path(tmp)
        fake_server = root / "llama-server.exe"
        fake_server.write_bytes(b"MZ")

        gguf_dir = root / "GLM-ASR-Nano-2512-Q8"
        gguf_dir.mkdir()
        (gguf_dir / "GLM-ASR-Nano-2512-q8_0.gguf").write_bytes(b"0" * 1024)
        (gguf_dir / "GLM-ASR-Nano-2512-f16.mmproj").write_bytes(b"0" * 512)
        (gguf_dir / "GLM-ASR-Nano-2512-q8_0.mmproj").write_bytes(b"0" * 256)

        info = inspect_local_model_path(str(gguf_dir), llama_server_path=str(fake_server))
        assert info["ok"] is True, info
        assert info["backend"] == "gguf", info
        assert info["mmprojFile"].endswith("GLM-ASR-Nano-2512-f16.mmproj"), "must prefer Audio FP16 mmproj"
        assert info["quant"] == "Audio FP16 + LLM Q8_0", info

        tf_dir = root / "Qwen3-ASR-0.6B-HF"
        tf_dir.mkdir()
        (tf_dir / "config.json").write_text("{}", encoding="utf-8")
        (tf_dir / "model.safetensors").write_bytes(b"0" * 2048)

        tf_info = inspect_local_model_path(str(tf_dir))
        assert tf_info["ok"] is True, tf_info
        assert tf_info["backend"] == "transformers", tf_info


def test_silence_gate_and_hallucination_guard():
    sr = 16000
    # 1. Pure all-zero AEC-gated buffer (2.75 s) MUST be rejected.
    zeros = np.zeros(int(sr * 2.75), dtype=np.float32)
    assert audio_has_speech(zeros, sr, had_streaming_text=False) is False
    assert audio_has_speech(zeros, sr, had_streaming_text=True) is False

    # 2. Quiet room hiss & steady fan hum MUST be rejected when streaming heard nothing.
    rng = np.random.default_rng(42)
    hiss = rng.normal(0.0, 0.002, int(sr * 2.75)).astype(np.float32)
    assert audio_has_speech(hiss, sr, had_streaming_text=False) is False

    t = np.arange(int(sr * 2.75), dtype=np.float32) / sr
    fan_hum = (0.012 * np.sin(2 * np.pi * 120 * t) + rng.normal(0.0, 0.001, t.size)).astype(np.float32)
    assert audio_has_speech(fan_hum, sr, had_streaming_text=False) is False

    # 3. Single brief keyboard tap (30 ms) inside silence MUST be rejected.
    tap = np.zeros(int(sr * 2.0), dtype=np.float32)
    tap[8000:8480] = 0.25 * np.sin(2 * np.pi * 600 * np.arange(480) / sr)
    assert audio_has_speech(tap, sr, had_streaming_text=False) is False

    # 4. Soft whisper (350 ms) inside silence MUST pass even if streaming missed it.
    whisper = rng.normal(0.0, 0.0008, int(sr * 1.6)).astype(np.float32)
    wt = np.arange(int(sr * 0.35), dtype=np.float32) / sr
    whisper[6000 : 6000 + wt.size] += (0.035 * np.sin(2 * np.pi * 240 * wt) * (0.6 + 0.4 * np.sin(2 * np.pi * 6 * wt))).astype(np.float32)
    assert audio_has_speech(whisper, sr, had_streaming_text=False) is True

    # 5. Short command where streaming X-ASR already detected text passes with lower threshold.
    soft_cmd = np.zeros(int(sr * 0.5), dtype=np.float32)
    ct = np.arange(int(sr * 0.2), dtype=np.float32) / sr
    soft_cmd[1600 : 1600 + ct.size] = (0.012 * np.sin(2 * np.pi * 220 * ct)).astype(np.float32)
    assert audio_has_speech(soft_cmd, sr, had_streaming_text=True) is True

    # 6. Pre-trimmed loud speech clip without silence padding MUST still pass.
    st = np.arange(int(sr * 0.6), dtype=np.float32) / sr
    envelope = np.abs(np.sin(2 * np.pi * 3.5 * st))
    trimmed_speech = (0.12 * envelope * np.sin(2 * np.pi * 260 * st)).astype(np.float32)
    assert audio_has_speech(trimmed_speech, sr, had_streaming_text=False) is True

    # 7. Classic Qwen/Whisper silence hallucinations are flagged.
    assert is_likely_silence_hallucination("在《三国演义》中，刘备是蜀汉的开国皇帝") is True
    assert is_likely_silence_hallucination("谢谢观看") is True
    assert is_likely_silence_hallucination("打开微信") is False
    assert is_likely_silence_hallucination("播放稻花香") is False

    # 8. LlamaServerAsrRecognizer must short-circuit silent audio without HTTP calls.
    from llm_asr import LlamaServerAsrRecognizer

    fake_rec = LlamaServerAsrRecognizer.__new__(LlamaServerAsrRecognizer)
    fake_rec._proc = type("FakeProc", (), {"poll": lambda self: None})()
    fake_rec.family = "qwen3-asr"
    fake_rec.max_new_tokens = 128
    fake_rec.base_url = "http://127.0.0.1:1"  # unreachable; must never be called
    text, ms = fake_rec.transcribe(zeros, sr, had_streaming_text=False)
    assert text == "" and ms == 0.0, (text, ms)


def main():
    test_max_new_tokens_clamp()
    test_clean_asr_transcript()
    test_samples_to_wav_bytes()
    test_inspect_gguf_and_transformers_dirs()
    test_silence_gate_and_hallucination_guard()
    print("llm-asr tests passed: max_new_tokens=128, transcript cleanup, WAV encoding, GGUF/Transformers inspection, silence gate")


if __name__ == "__main__":
    main()
