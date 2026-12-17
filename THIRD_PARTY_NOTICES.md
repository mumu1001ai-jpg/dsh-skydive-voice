# Third-party notices

This plugin's own source is released under the MIT License in [LICENSE](LICENSE).

## Speech recognition models (downloaded, not bundled)

The Git repository and npm package do not contain the model weights. Running
`scripts/setup.ps1` calls `scripts/download_model.py`, which downloads the
following official release archives and unpacks unmodified int8 ONNX exports
from the **X-ASR** Chinese/English Zipformer transducer family into `models/`:

| Folder after setup | Model | Source archive (k2-fsa/sherpa-onnx asr-models release) |
|---|---|---|
| `models/x-asr-160ms-zh-en-int8/` | X-ASR 160 ms streaming transducer | `sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2` |
| `models/x-asr-480ms-zh-en-int8/` | X-ASR 480 ms streaming transducer | `sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2` |
| `models/x-asr-offline-zh-en-int8/` | X-ASR non-streaming transducer (offline refine) | `sherpa-onnx-x-asr-zipformer-transducer-zh-en-int8-2026-06-03.tar.bz2` |

- Model family and source project: [Gilgamesh-J/X-ASR](https://github.com/Gilgamesh-J/X-ASR),
  [X-ASR zh-en model card](https://huggingface.co/GilgameshWind/X-ASR-zh-en) (Apache License 2.0)
- Distribution: [k2-fsa/sherpa-onnx asr-models release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models),
  export documentation at [sherpa X-ASR](https://k2-fsa.github.io/sherpa/onnx/x-asr/index.html)
- Files installed into each folder:
  - streaming models: `encoder.int8.onnx`, `decoder.onnx`, `joiner.int8.onnx`, `tokens.txt`
  - offline model: `encoder-epoch-99-avg-1.int8.onnx`, `decoder-epoch-99-avg-1.onnx`,
    `joiner-epoch-99-avg-1.int8.onnx`, `tokens.txt`
  - the archive's upstream README is retained as `README.upstream.md` in each folder.
- The offline model files were also compared with the official
  [csukuangfj2 mirror](https://huggingface.co/csukuangfj2/sherpa-onnx-x-asr-zipformer-transducer-zh-en-int8-2026-06-03)
  of the same X-ASR export; encoder/decoder/joiner files were verified against its
  published SHA-256 values during packaging.
- License: Apache License 2.0. A copy is in
  [LICENSE-APACHE-2.0.txt](LICENSE-APACHE-2.0.txt).

The models are used for local speech recognition; no audio is sent to either
upstream project.

## Python runtime dependencies

Installed separately with `scripts/setup.ps1` from `requirements.txt` (see
each distribution's metadata for its exact license):

- `sherpa-onnx` (ONNX Runtime based speech recognition), `numpy`, `sounddevice`,
  `soundfile`, `psutil`, `PyAutoGUI`, `pyperclip`, `uiautomation`, `pycaw`,
  `comtypes`, `aec-audio-processing` (BSD-3-Clause, WebRTC AEC wrapper),
  `PyAudioWPatch` (Apache-2.0, WASAPI loopback capture) and their transitive
  dependencies (including PortAudio and ONNX Runtime).

These packages are not bundled in this plugin directory. They are installed
by the user into their Python environment.
