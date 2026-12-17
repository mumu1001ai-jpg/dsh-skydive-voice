#!/usr/bin/env python3
"""Download and unpack the X-ASR models used by the Skydive voice plugin.

The public Git/npm distributions do not contain the roughly 490 MiB of model
files.  ``scripts/setup.ps1`` calls this script to fetch them from the official
k2-fsa/sherpa-onnx release assets and place them under ``models/``.  It is also
safe to run by hand: models whose required files already exist are skipped,
and ``--models`` can select only the set needed.
"""

from __future__ import annotations

import argparse
import shutil
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

BASE_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
STREAMING_FILES = ("encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx", "tokens.txt")
OFFLINE_FILES = (
    "encoder-epoch-99-avg-1.int8.onnx",
    "decoder-epoch-99-avg-1.onnx",
    "joiner-epoch-99-avg-1.int8.onnx",
    "tokens.txt",
)

MODELS = {
    "x-asr-160ms": {
        "label": "X-ASR 160 ms streaming (fast)",
        "dir": "x-asr-160ms-zh-en-int8",
        "archive": "sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2",
        "required": STREAMING_FILES,
        "marker": "encoder.int8.onnx",
    },
    "x-asr-480ms": {
        "label": "X-ASR 480 ms streaming (balanced)",
        "dir": "x-asr-480ms-zh-en-int8",
        "archive": "sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2",
        "required": STREAMING_FILES,
        "marker": "encoder.int8.onnx",
    },
    "x-asr-offline": {
        "label": "X-ASR non-streaming int8 (offline final refine; used by default hybrid mode)",
        "dir": "x-asr-offline-zh-en-int8",
        "archive": "sherpa-onnx-x-asr-zipformer-transducer-zh-en-int8-2026-06-03.tar.bz2",
        "required": OFFLINE_FILES,
        "marker": "encoder-epoch-99-avg-1.int8.onnx",
    },
}


def download(url: str, destination: Path) -> None:
    started = time.time()
    request = urllib.request.Request(url, headers={"User-Agent": "skydive-voice-downloader/0.2"})
    with urllib.request.urlopen(request, timeout=60) as response, destination.open("wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        read = 0
        last_report = 0.0
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            handle.write(chunk)
            read += len(chunk)
            now = time.time()
            if now - last_report >= 2.0:
                last_report = now
                if total:
                    percent = read / total * 100.0
                    print(f"  {read / 1048576:.1f} / {total / 1048576:.1f} MiB ({percent:.0f}%)", flush=True)
                else:
                    print(f"  {read / 1048576:.1f} MiB", flush=True)
    print(f"downloaded {read / 1048576:.1f} MiB in {time.time() - started:.1f}s", flush=True)


def extract_safely(archive: Path, destination: Path) -> None:
    with tarfile.open(archive, "r:bz2") as bundle:
        for member in bundle.getmembers():
            target = (destination / member.name).resolve()
            root = destination.resolve()
            if target != root and root not in target.parents:
                raise RuntimeError(f"refusing unsafe archive path: {member.name}")
        try:
            bundle.extractall(destination, filter="data")
        except TypeError:
            bundle.extractall(destination)


def fetch_model(name: str, destination_root: Path, *, force: bool) -> None:
    spec = MODELS[name]
    destination = (destination_root / spec["dir"]).resolve()
    required = spec["required"]
    if all((destination / item).is_file() for item in required) and not force:
        print(f"model already present: {destination}")
        return
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"skydive-model-{name}-") as temporary:
        work = Path(temporary)
        archive = work / "model.tar.bz2"
        print(f"downloading {spec['archive']}")
        download(BASE_URL + spec["archive"], archive)
        print("extracting ...", flush=True)
        extract_safely(archive, work)
        matches = [item for item in work.rglob(spec["marker"]) if item.is_file()]
        if not matches:
            raise RuntimeError(f"archive did not contain {spec['marker']}")
        source = matches[0].parent
        for item_name in required:
            item = source / item_name
            if not item.is_file():
                raise RuntimeError(f"archive is missing {item_name}")
            shutil.copy2(item, destination / item_name)
        upstream_readme = source / "README.md"
        if upstream_readme.is_file():
            shutil.copy2(upstream_readme, destination / "README.upstream.md")
    print(f"model ready: {destination}")


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        default="all",
        help="all, or a comma-separated list of: " + ", ".join(MODELS),
    )
    parser.add_argument("--dest", default=str(here.parent / "models"),
                        help="directory that contains the per-model subdirectories (default: plugin models/)")
    parser.add_argument("--force", action="store_true", help="download again even if files are present")
    args = parser.parse_args(argv)

    requested = list(MODELS) if args.models == "all" else [item.strip() for item in args.models.split(",") if item.strip()]
    unknown = [item for item in requested if item not in MODELS]
    if unknown:
        parser.error(f"unknown model(s): {', '.join(unknown)}")
    destination_root = Path(args.dest).resolve()
    for name in requested:
        print(f"\n=== {name}: {MODELS[name]['label']} ===", flush=True)
        fetch_model(name, destination_root, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
