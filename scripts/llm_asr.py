"""Local GPU LLM-ASR backend for Qwen3-ASR and GLM-ASR-Nano-2512.

Supports two local deployment formats automatically:
1. GGUF (+ multimodal audio projector mmproj) served via a private loopback
   ``llama-server`` process with full CUDA offload (``-ngl 99``).
2. Local HuggingFace / ModelScope safetensors directories via ``transformers``
   (``Qwen3ASRForConditionalGeneration`` / ``GlmAsrForConditionalGeneration``)
   with optional LLM-only INT8 weight quantization (Audio encoder stays FP16).

For desktop short-sentence voice control, ``max_new_tokens`` defaults to 128
to keep KV-cache VRAM tiny and eliminate silent-tail repetition hallucinations.
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_MAX_NEW_TOKENS = 128
MAX_NEW_TOKENS_LIMIT = 512
MIN_NEW_TOKENS_LIMIT = 16

COMMON_LLAMA_SERVER_PATHS = (
    r"F:\ai\llama-cpp\llama-server.exe",
    r"C:\llama-cpp\llama-server.exe",
    r"D:\llama-cpp\llama-server.exe",
    r"D:\voicellm\llama-cpp\llama-server.exe",
)


def clamp_max_new_tokens(value: Any, default: int = DEFAULT_MAX_NEW_TOKENS) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(MIN_NEW_TOKENS_LIMIT, min(MAX_NEW_TOKENS_LIMIT, parsed))


def find_llama_server(preferred: str | None = None) -> str | None:
    candidates: list[str] = []
    if preferred:
        candidates.append(str(preferred))
    for env_key in ("SKYDIVE_LLAMA_SERVER", "LLAMA_SERVER_PATH"):
        env_val = os.environ.get(env_key)
        if env_val:
            candidates.append(env_val)
    for name in ("llama-server.exe", "llama-server"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    candidates.extend(COMMON_LLAMA_SERVER_PATHS)
    for item in candidates:
        try:
            path = Path(item)
            if path.is_file():
                return str(path.resolve())
        except OSError:
            continue
    return None


def _is_mmproj_file(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith(".mmproj") or ("mmproj" in name and name.endswith(".gguf"))


def _is_main_gguf_file(path: Path) -> bool:
    name = path.name.lower()
    if not name.endswith(".gguf"):
        return False
    if "mmproj" in name or "imatrix" in name:
        return False
    return True


def _pick_preferred_gguf(files: list[Path], prefer_quant: str = "q8") -> Path | None:
    if not files:
        return None

    def rank(path: Path) -> tuple[int, int, str]:
        low = path.name.lower()
        if prefer_quant == "fp16":
            if any(k in low for k in ("f16", "fp16", "bf16")) and "q8" not in low:
                tier = 100
            elif "q8_0" in low or "q8" in low:
                tier = 80
            else:
                tier = 50
        else:
            # Default: prefer pure Q8_0 (or f16_q8_0), then BF16/F16, then Q5/Q4
            if "q8_0" in low and "bf16_" not in low and "f16_" not in low:
                tier = 100
            elif "q8_0" in low or "q8" in low:
                tier = 92
            elif "bf16" in low or "f16" in low:
                tier = 75
            elif "q5" in low:
                tier = 65
            elif "q4" in low:
                tier = 55
            else:
                tier = 40
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        return tier, size, low

    return sorted(files, key=rank, reverse=True)[0]


def _pick_preferred_mmproj(files: list[Path]) -> Path | None:
    if not files:
        return None

    def rank(path: Path) -> tuple[int, int, str]:
        low = path.name.lower()
        # Keep Audio Encoder at FP16 / BF16 for highest desktop whisper/noise accuracy.
        if "f16" in low or "fp16" in low:
            tier = 100
        elif "bf16" in low:
            tier = 96
        elif "q8" in low:
            tier = 75
        elif "f32" in low:
            tier = 70
        else:
            tier = 50
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        return tier, size, low

    return sorted(files, key=rank, reverse=True)[0]


def _describe_gguf_quant(model_path: Path, mmproj_path: Path | None) -> str:
    main_low = model_path.name.lower()
    if "q8_0" in main_low or "q8" in main_low:
        llm_tag = "LLM Q8_0"
    elif "bf16" in main_low:
        llm_tag = "LLM BF16"
    elif "f16" in main_low or "fp16" in main_low:
        llm_tag = "LLM FP16"
    elif "q5" in main_low:
        llm_tag = "LLM Q5"
    elif "q4" in main_low:
        llm_tag = "LLM Q4"
    else:
        llm_tag = "GGUF"
    if mmproj_path is None:
        return llm_tag
    mm_low = mmproj_path.name.lower()
    if "bf16" in mm_low:
        audio_tag = "Audio BF16"
    elif "f16" in mm_low or "fp16" in mm_low:
        audio_tag = "Audio FP16"
    elif "q8" in mm_low:
        audio_tag = "Audio Q8_0"
    elif "f32" in mm_low:
        audio_tag = "Audio FP32"
    else:
        audio_tag = "Audio mmproj"
    return f"{audio_tag} + {llm_tag}"


def inspect_local_model_path(
    raw_path: str,
    *,
    prefer_quant: str = "q8",
    llama_server_path: str | None = None,
) -> dict[str, Any]:
    """Inspect a local directory or GGUF file and resolve its ASR backend."""
    text = str(raw_path or "").strip().strip('"').strip("'")
    if not text:
        return {"ok": False, "error": "未配置本地模型路径。"}
    target = Path(text)
    if not target.exists():
        return {"ok": False, "error": f"路径不存在：{target}"}

    if target.is_file():
        directory = target.parent
        explicit_file = target
    else:
        directory = target
        explicit_file = None

    try:
        entries = [item for item in directory.iterdir() if item.is_file()]
    except OSError as exc:
        return {"ok": False, "error": f"无法读取目录 {directory}：{exc}"}

    main_ggufs = [item for item in entries if _is_main_gguf_file(item)]
    mmproj_files = [item for item in entries if _is_mmproj_file(item)]
    if explicit_file is not None and _is_main_gguf_file(explicit_file):
        chosen_gguf: Path | None = explicit_file
    else:
        chosen_gguf = _pick_preferred_gguf(main_ggufs, prefer_quant=prefer_quant)

    if chosen_gguf is not None:
        chosen_mmproj = _pick_preferred_mmproj(mmproj_files)
        if chosen_mmproj is None:
            return {
                "ok": False,
                "backend": "gguf",
                "modelDir": str(directory),
                "modelFile": str(chosen_gguf),
                "error": f"目录 {directory} 中找到了 {chosen_gguf.name}，但缺少配套的音频投影文件（mmproj*.gguf 或 *.mmproj）。",
            }
        server = find_llama_server(llama_server_path)
        size_bytes = 0
        for f in (chosen_gguf, chosen_mmproj):
            try:
                size_bytes += f.stat().st_size
            except OSError:
                pass
        return {
            "ok": bool(server),
            "backend": "gguf",
            "modelDir": str(directory),
            "modelFile": str(chosen_gguf),
            "mmprojFile": str(chosen_mmproj),
            "quant": _describe_gguf_quant(chosen_gguf, chosen_mmproj),
            "sizeBytes": size_bytes,
            "llamaServer": server,
            "error": None if server else "未找到 llama-server.exe（请安装 llama.cpp 或设置 LLAMA_SERVER_PATH）。",
        }

    # Check HuggingFace / ModelScope safetensors directory.
    config_file = directory / "config.json"
    safetensors = [item for item in entries if item.name.lower().endswith(".safetensors")]
    if config_file.is_file() and safetensors:
        size_bytes = sum(item.stat().st_size for item in safetensors if item.is_file())
        return {
            "ok": True,
            "backend": "transformers",
            "modelDir": str(directory),
            "modelFile": str(config_file),
            "mmprojFile": None,
            "quant": "Audio FP16 + LLM INT8" if prefer_quant == "q8" else "BF16/FP16",
            "sizeBytes": size_bytes,
            "llamaServer": None,
            "error": None,
        }

    return {
        "ok": False,
        "modelDir": str(directory),
        "error": f"目录 {directory} 中未找到可用的 GGUF+mmproj 或 Transformers safetensors 模型文件。",
    }


def samples_to_wav_bytes(samples: np.ndarray, sample_rate: int = 16000) -> bytes:
    """Encode 1-D float32 audio samples into in-memory 16-bit PCM WAV bytes."""
    mono = np.asarray(samples, dtype=np.float32).reshape(-1)
    if mono.size == 0:
        return b""
    clipped = np.clip(mono, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())
    return buffer.getvalue()


_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_QWEN_ASR_TAG_RE = re.compile(r"^.*?<asr_text>\s*", re.DOTALL | re.IGNORECASE)
_QWEN_LANG_PREFIX_RE = re.compile(
    r"^\s*language\s+[A-Za-z][A-Za-z0-9_\-\s]{0,24}(?:<asr_text>|[:：]\s*|\n+)",
    re.IGNORECASE,
)
_SPECIAL_TOKEN_RE = re.compile(r"<\|[^|>]{1,40}\|>")
_SILENCE_HALLUCINATION_RE = re.compile(
    r"(?:"
    r"三国演义.*刘备.*蜀汉|"
    r"谢谢观看|感谢观看|感谢收看|谢谢收看|"
    r"请不吝点赞|点赞订阅|订阅本频道|欢迎订阅|"
    r"字幕由.*提供|中文字幕|优优独播剧场|amara\.org"
    r")",
    re.IGNORECASE,
)


def is_likely_silence_hallucination(text: str) -> bool:
    """Detect well-known corpus hallucination phrases produced on silent audio."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return True
    return bool(_SILENCE_HALLUCINATION_RE.search(cleaned))


def audio_has_speech(
    samples: np.ndarray,
    sample_rate: int = 16000,
    *,
    had_streaming_text: bool = False,
) -> bool:
    """Return True only when the waveform contains genuine voice activity.

    Blocks all-zero AEC-gated buffers, quiet microphone floor, steady fan/AC
    hum, and isolated keyboard taps so silent endpoints never trigger GPU
    LLM-ASR hallucinations.
    """
    mono = np.asarray(samples, dtype=np.float32).reshape(-1)
    if mono.size < max(1, int(sample_rate * 0.12)):
        return False
    abs_peak = float(np.max(np.abs(mono)))
    if abs_peak < 0.004:
        return False
    frame = max(1, int(sample_rate * 0.02))  # 20 ms
    n_frames = mono.size // frame
    if n_frames < 4:
        return False
    reshaped = mono[: n_frames * frame].reshape(n_frames, frame)
    rms = np.sqrt(np.mean(reshaped * reshaped, axis=1) + 1e-12)
    max_rms = float(np.max(rms))
    if max_rms < 0.0025:
        return False

    if had_streaming_text:
        voiced_frames = int(np.count_nonzero(rms >= 0.0025))
        return abs_peak >= 0.005 and max_rms >= 0.003 and voiced_frames >= 2

    if abs_peak < 0.018 or max_rms < 0.006:
        return False
    p10 = float(np.percentile(rms, 10))
    p20 = float(np.percentile(rms, 20))
    p90 = float(np.percentile(rms, 90))
    # Reject stationary hum / steady background hiss with flat frame RMS.
    if p10 > 0.001 and p90 < p10 * 1.45 and max_rms < p10 * 1.85:
        return False
    effective_floor = min(p20, 0.015)
    speech_thresh = max(0.0065, effective_floor * 2.5 + 0.003)
    voiced = rms >= speech_thresh
    if int(np.count_nonzero(voiced)) < 7:  # >= 140 ms total voiced audio
        return False
    run = 0
    best_run = 0
    for flag in voiced:
        if flag:
            run += 1
            if run > best_run:
                best_run = run
        else:
            run = 0
    return best_run >= 4  # >= 80 ms contiguous speech burst


def clean_asr_transcript(raw_text: str, family: str = "") -> str:
    """Normalize raw LLM-ASR output into clean spoken command text."""
    text = str(raw_text or "")
    text = _THINK_BLOCK_RE.sub("", text)
    if "<asr_text>" in text.lower():
        text = _QWEN_ASR_TAG_RE.sub("", text)
    if family == "qwen3-asr" or text.lstrip().lower().startswith("language "):
        text = _QWEN_LANG_PREFIX_RE.sub("", text)
    text = _SPECIAL_TOKEN_RE.sub("", text)
    text = re.sub(r"[\r\n]+", " ", text).strip()
    # Strip accidental wrapping quotes added by instruction-tuned decoders.
    if len(text) >= 2 and (
        (text[0] == '"' and text[-1] == '"')
        or (text[0] == "“" and text[-1] == "”")
        or (text[0] == "'" and text[-1] == "'")
    ):
        text = text[1:-1].strip()
    return text


def _choose_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class BaseLlmAsrRecognizer:
    backend: str = "unknown"
    quant: str = ""
    device: str = "gpu"
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS

    def transcribe(
        self,
        samples: np.ndarray,
        sample_rate: int = 16000,
        *,
        had_streaming_text: bool = False,
    ) -> tuple[str, float]:
        raise NotImplementedError

    def close(self) -> None:
        return None

    def info(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "quant": self.quant,
            "device": self.device,
            "maxNewTokens": self.max_new_tokens,
        }


def _extra_cuda_dll_dirs() -> list[str]:
    """Locate optional NVIDIA CUDA 12/13 runtime DLL folders for llama-server GPU offload."""
    import sys

    dirs: list[str] = []
    # Check Python site-packages nvidia/{cuda_runtime,cublas}/bin (pip wheels)
    for base in list(sys.path):
        if not base:
            continue
        nv_root = Path(base) / "nvidia"
        if not nv_root.is_dir():
            continue
        for sub in ("cuda_runtime", "cublas", "cuda_nvrtc"):
            bin_dir = nv_root / sub / "bin"
            if bin_dir.is_dir():
                dirs.append(str(bin_dir))
    # Also check standard CUDA Toolkit locations if present.
    cuda_env = os.environ.get("CUDA_PATH")
    if cuda_env:
        bin_dir = Path(cuda_env) / "bin"
        if bin_dir.is_dir():
            dirs.append(str(bin_dir))
    return list(dict.fromkeys(dirs))


class LlamaServerAsrRecognizer(BaseLlmAsrRecognizer):
    """Run GGUF + mmproj audio recognition via a private llama-server subprocess."""

    backend = "gguf-llama-server"

    def __init__(
        self,
        *,
        model_file: str,
        mmproj_file: str,
        llama_server: str,
        family: str,
        max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
        quant: str = "",
        log_fn=None,
    ) -> None:
        self.model_file = model_file
        self.mmproj_file = mmproj_file
        self.llama_server = llama_server
        self.family = family
        self.max_new_tokens = clamp_max_new_tokens(max_new_tokens)
        self.quant = quant
        self.device = "cuda/ggml"
        self._log = log_fn or (lambda _msg: None)
        self.port = _choose_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._proc: subprocess.Popen | None = None
        self._stderr_lines: list[str] = []
        self._start_server()
        self._warmup_audio()

    def _warmup_audio(self) -> None:
        """Warm up the audio projector & KV path with 0.3s silence so the first real command is fast."""
        try:
            silence = np.zeros(4800, dtype=np.float32)
            wav_bytes = samples_to_wav_bytes(silence, sample_rate=16000)
            b64_wav = base64.b64encode(wav_bytes).decode("ascii")
            payload = {
                "model": self.family,
                "messages": self._build_messages(b64_wav),
                "max_tokens": 4,
                "temperature": 0.0,
                "stream": False,
            }
            req = urllib.request.Request(
                f"{self.base_url}/v1/chat/completions",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json; charset=utf-8"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20.0):
                pass
        except Exception:
            pass

    def _start_server(self) -> None:
        cmd = [
            self.llama_server,
            "--model", self.model_file,
            "--mmproj", self.mmproj_file,
            "--mmproj-offload",
            "--flash-attn", "on",
            "--host", "127.0.0.1",
            "--port", str(self.port),
            "-ngl", "99",
            "-c", "2048",
            "-np", "1",
            "--n-predict", str(self.max_new_tokens),
            "--no-webui",
        ]
        self._log(
            f"starting llama-server for {self.family} on 127.0.0.1:{self.port} "
            f"(max_new_tokens={self.max_new_tokens})"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        env = os.environ.copy()
        extra_dirs = _extra_cuda_dll_dirs()
        if extra_dirs:
            env["PATH"] = os.pathsep.join(extra_dirs) + os.pathsep + env.get("PATH", "")
        self._proc = subprocess.Popen(
            cmd,
            cwd=str(Path(self.llama_server).parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=env,
            creationflags=creationflags,
        )
        # Drain stderr in a tiny daemon thread so the pipe never blocks.
        import threading

        def _drain() -> None:
            stream = self._proc.stderr if self._proc else None
            if stream is None:
                return
            try:
                for raw in stream:
                    line = raw.decode("utf-8", errors="replace").rstrip()
                    if line:
                        self._stderr_lines.append(line)
                        if len(self._stderr_lines) > 60:
                            del self._stderr_lines[:-60]
            except Exception:
                pass

        threading.Thread(target=_drain, name="skydive-llama-stderr", daemon=True).start()

        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                tail = "\n".join(self._stderr_lines[-12:])
                raise RuntimeError(
                    f"llama-server 启动失败（退出码 {self._proc.returncode}）。"
                    + (f"\n{tail}" if tail else "")
                )
            try:
                req = urllib.request.Request(f"{self.base_url}/health")
                with urllib.request.urlopen(req, timeout=1.2) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                        if data.get("status") == "ok":
                            return
            except Exception:
                pass
            time.sleep(0.2)

        self.close()
        tail = "\n".join(self._stderr_lines[-12:])
        raise RuntimeError("llama-server 启动超时。" + (f"\n{tail}" if tail else ""))

    def _build_messages(self, b64_wav: str) -> list[dict[str, Any]]:
        audio_part = {
            "type": "input_audio",
            "input_audio": {"data": b64_wav, "format": "wav"},
        }
        if self.family == "glm-asr-nano":
            return [
                {
                    "role": "user",
                    "content": [
                        audio_part,
                        {"type": "text", "text": "Transcribe the input speech."},
                    ],
                }
            ]
        # Qwen3-ASR expects pure audio in the user turn so it never echoes prompt text.
        return [{"role": "user", "content": [audio_part]}]

    def transcribe(
        self,
        samples: np.ndarray,
        sample_rate: int = 16000,
        *,
        had_streaming_text: bool = False,
    ) -> tuple[str, float]:
        if self._proc is None or self._proc.poll() is not None:
            raise RuntimeError("llama-server 未运行，无法识别语音。")
        if not audio_has_speech(samples, sample_rate=sample_rate, had_streaming_text=had_streaming_text):
            return "", 0.0
        wav_bytes = samples_to_wav_bytes(samples, sample_rate=sample_rate)
        if not wav_bytes:
            return "", 0.0
        started = time.perf_counter()
        b64_wav = base64.b64encode(wav_bytes).decode("ascii")
        payload = {
            "model": self.family,
            "messages": self._build_messages(b64_wav),
            "max_tokens": self.max_new_tokens,
            "temperature": 0.0,
            "top_p": 1.0,
            "stream": False,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=body,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"llama-server 返回 HTTP {exc.code}：{detail}") from None

        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        content = str(message.get("content") or "")
        if not content.strip() and message.get("reasoning_content"):
            reasoning = str(message.get("reasoning_content") or "")
            if "<asr_text>" in reasoning.lower():
                content = reasoning
        text = clean_asr_transcript(content, family=self.family)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if not had_streaming_text and is_likely_silence_hallucination(text):
            return "", elapsed_ms
        return text, elapsed_ms

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2.0)
        except Exception:
            pass


def _quantize_decoder_int8_weight_only(model: Any) -> int:
    """Apply lightweight per-channel INT8 weight storage to LLM decoder Linear layers.

    Keeps the Audio Encoder untouched in FP16/BF16 so acoustic fidelity for
    desktop whispers/noise is preserved while cutting LLM weight VRAM roughly in half.
    """
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    class _WeightOnlyInt8Linear(nn.Module):
        def __init__(self, linear: nn.Linear) -> None:
            super().__init__()
            weight = linear.weight.detach()
            scale = weight.abs().amax(dim=1, keepdim=True).clamp_min(1e-6) / 127.0
            qweight = torch.clamp(torch.round(weight / scale), -127, 127).to(torch.int8)
            self.register_buffer("qweight", qweight)
            self.register_buffer("scale", scale.to(weight.dtype))
            if linear.bias is not None:
                self.register_buffer("bias", linear.bias.detach().clone())
            else:
                self.bias = None

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            w = self.qweight.to(x.dtype) * self.scale.to(x.dtype)
            b = self.bias.to(x.dtype) if self.bias is not None else None
            return F.linear(x, w, b)

    decoder_root = None
    for attr in ("language_model", "thinker", "model"):
        candidate = getattr(model, attr, None)
        if candidate is not None:
            decoder_root = candidate
            break
    if decoder_root is None:
        return 0

    replaced = 0

    def _walk(module: nn.Module, prefix: str = "") -> None:
        nonlocal replaced
        for child_name, child in list(module.named_children()):
            full = f"{prefix}.{child_name}" if prefix else child_name
            low = full.lower()
            if any(skip in low for skip in ("audio", "encoder", "tower", "projector", "mm_proj", "lm_head")):
                continue
            if isinstance(child, nn.Linear) and child.weight.numel() >= 65536:
                setattr(module, child_name, _WeightOnlyInt8Linear(child))
                replaced += 1
            else:
                _walk(child, full)

    _walk(decoder_root)
    return replaced


class TransformersAsrRecognizer(BaseLlmAsrRecognizer):
    """Run local HuggingFace/ModelScope Qwen3-ASR or GLM-ASR-Nano safetensors."""

    backend = "transformers-cuda"

    def __init__(
        self,
        *,
        model_dir: str,
        family: str,
        max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
        prefer_quant: str = "q8",
        log_fn=None,
    ) -> None:
        import torch
        from transformers import (
            AutoModelForSeq2SeqLM,
            AutoProcessor,
            GlmAsrForConditionalGeneration,
            Qwen3ASRForConditionalGeneration,
        )

        self.model_dir = model_dir
        self.family = family
        self.max_new_tokens = clamp_max_new_tokens(max_new_tokens)
        self._log = log_fn or (lambda _msg: None)
        self._torch = torch
        use_cuda = torch.cuda.is_available()
        self.device = "cuda" if use_cuda else "cpu"
        dtype = torch.bfloat16 if (use_cuda and torch.cuda.is_bf16_supported()) else (
            torch.float16 if use_cuda else torch.float32
        )
        self._dtype = dtype
        self.processor = AutoProcessor.from_pretrained(model_dir, local_files_only=True)
        model_cls = (
            Qwen3ASRForConditionalGeneration
            if family == "qwen3-asr"
            else (GlmAsrForConditionalGeneration if family == "glm-asr-nano" else AutoModelForSeq2SeqLM)
        )
        self.model = model_cls.from_pretrained(
            model_dir,
            dtype=dtype,
            low_cpu_mem_usage=True,
            local_files_only=True,
        )
        if prefer_quant == "q8":
            count = _quantize_decoder_int8_weight_only(self.model)
            self.quant = f"Audio FP16 + LLM INT8 ({count} layers)"
        else:
            self.quant = "BF16" if dtype == torch.bfloat16 else "FP16"
        self.model.to(self.device)
        self.model.eval()
        if use_cuda:
            torch.cuda.empty_cache()

    def transcribe(
        self,
        samples: np.ndarray,
        sample_rate: int = 16000,
        *,
        had_streaming_text: bool = False,
    ) -> tuple[str, float]:
        mono = np.asarray(samples, dtype=np.float32).reshape(-1)
        if mono.size == 0:
            return "", 0.0
        if not audio_has_speech(mono, sample_rate=sample_rate, had_streaming_text=had_streaming_text):
            return "", 0.0
        started = time.perf_counter()
        torch = self._torch
        with torch.inference_mode():
            if hasattr(self.processor, "apply_transcription_request"):
                if self.family == "qwen3-asr":
                    inputs = self.processor.apply_transcription_request(mono)
                else:
                    inputs = self.processor.apply_transcription_request(mono)
            else:
                inputs = self.processor(audio=mono, sampling_rate=sample_rate, return_tensors="pt")
            inputs = inputs.to(self.device)
            for key, value in list(inputs.items()):
                if isinstance(value, torch.Tensor) and value.is_floating_point():
                    inputs[key] = value.to(self._dtype)
            output_ids = self.model.generate(
                **inputs,
                do_sample=False,
                max_new_tokens=self.max_new_tokens,
            )
            prompt_len = inputs["input_ids"].shape[1] if "input_ids" in inputs else 0
            generated = output_ids[:, prompt_len:]
            decoded = self.processor.batch_decode(generated, skip_special_tokens=True)
        raw_text = decoded[0] if decoded else ""
        text = clean_asr_transcript(raw_text, family=self.family)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if not had_streaming_text and is_likely_silence_hallucination(text):
            return "", elapsed_ms
        return text, elapsed_ms

    def close(self) -> None:
        try:
            del self.model
        except Exception:
            pass
        try:
            if self._torch.cuda.is_available():
                self._torch.cuda.empty_cache()
        except Exception:
            pass


def create_llm_asr_recognizer(
    model_path: str,
    *,
    family: str,
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
    prefer_quant: str = "q8",
    llama_server_path: str | None = None,
    log_fn=None,
) -> BaseLlmAsrRecognizer:
    """Create the appropriate local LLM-ASR engine for an imported model path."""
    info = inspect_local_model_path(
        model_path,
        prefer_quant=prefer_quant,
        llama_server_path=llama_server_path,
    )
    if not info.get("ok"):
        raise FileNotFoundError(str(info.get("error") or f"无法加载模型路径：{model_path}"))
    if info["backend"] == "gguf":
        return LlamaServerAsrRecognizer(
            model_file=info["modelFile"],
            mmproj_file=info["mmprojFile"],
            llama_server=info["llamaServer"],
            family=family,
            max_new_tokens=max_new_tokens,
            quant=info.get("quant", ""),
            log_fn=log_fn,
        )
    return TransformersAsrRecognizer(
        model_dir=info["modelDir"],
        family=family,
        max_new_tokens=max_new_tokens,
        prefer_quant=prefer_quant,
        log_fn=log_fn,
    )
