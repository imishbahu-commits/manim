#!/usr/bin/env python3
"""Generate narration with Kokoro-82M via kokoro-onnx.

This utility is intentionally optional. It keeps model files outside the Git
repository by default and can run fully offline once the model has been cached.

Typical setup:

    python -m venv .venv-tts
    . .venv-tts/bin/activate
    pip install -r requirements-tts.txt
    python scripts/tts/kokoro_tts.py --download --check
    python scripts/tts/kokoro_tts.py --text "Brain training challenge." --out audio.wav

Model files are downloaded to ~/.cache/manim/kokoro-82m by default. Set
KOKORO_MODEL_DIR or pass --model-dir to use a project-local or shared cache.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Iterable

DEFAULT_MODEL_DIR = Path(os.environ.get("KOKORO_MODEL_DIR", "~/.cache/manim/kokoro-82m")).expanduser()
MODEL_FILE = "kokoro-v1.0.onnx"
VOICES_FILE = "voices-v1.0.bin"

# Public model assets from kokoro-onnx. Override these with KOKORO_MODEL_URL and
# KOKORO_VOICES_URL if a mirror is preferred in a restricted environment.
DEFAULT_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx"
DEFAULT_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin"

# These thresholds catch failed zero-byte/HTML downloads without assuming exact
# file sizes. The quantized model is about 80 MB; the voices file is many MB.
MIN_MODEL_BYTES = 50 * 1024 * 1024
MIN_VOICES_BYTES = 1 * 1024 * 1024


def eprint(*args: object) -> None:
    print(*args, file=sys.stderr)


def assert_optional_dependencies() -> None:
    missing: list[str] = []
    for module, package in (
        ("kokoro_onnx", "kokoro-onnx"),
        ("onnxruntime", "onnxruntime"),
        ("soundfile", "soundfile"),
    ):
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    if missing:
        raise SystemExit(
            "Missing optional TTS dependencies: "
            + ", ".join(missing)
            + "\nInstall them with: pip install -r requirements-tts.txt"
        )


def is_valid_file(path: Path, min_bytes: int) -> bool:
    return path.exists() and path.is_file() and path.stat().st_size >= min_bytes


def download_file(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp", dir=destination.parent)
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)

    # Avoid accidental credential coupling in agent/GitHub-connected shells.
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "manim-kokoro-tts/1.0",
            "Accept": "application/octet-stream,*/*",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response, tmp_path.open("wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        tmp_path.replace(destination)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError(f"Could not download {url}: {exc}") from exc


def ensure_model_files(model_dir: Path, download: bool) -> tuple[Path, Path]:
    model_path = model_dir / MODEL_FILE
    voices_path = model_dir / VOICES_FILE

    model_ok = is_valid_file(model_path, MIN_MODEL_BYTES)
    voices_ok = is_valid_file(voices_path, MIN_VOICES_BYTES)
    if model_ok and voices_ok:
        return model_path, voices_path

    if not download:
        missing = []
        if not model_ok:
            missing.append(str(model_path))
        if not voices_ok:
            missing.append(str(voices_path))
        raise SystemExit(
            "Kokoro model files are missing or incomplete:\n  "
            + "\n  ".join(missing)
            + "\nRun with --download, or place the files in --model-dir."
        )

    # Hugging Face Hub can pick up implicit tokens from some environments. This
    # downloader uses public URLs and explicitly disables implicit token use for
    # child code that may import huggingface_hub later.
    os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")
    os.environ.setdefault("GIT_TERMINAL_PROMPT", "0")

    model_url = os.environ.get("KOKORO_MODEL_URL", DEFAULT_MODEL_URL)
    voices_url = os.environ.get("KOKORO_VOICES_URL", DEFAULT_VOICES_URL)

    if not model_ok:
        print(f"Downloading Kokoro model to {model_path}")
        download_file(model_url, model_path)
    if not voices_ok:
        print(f"Downloading Kokoro voices to {voices_path}")
        download_file(voices_url, voices_path)

    if not is_valid_file(model_path, MIN_MODEL_BYTES):
        raise SystemExit(f"Downloaded model looks incomplete: {model_path}")
    if not is_valid_file(voices_path, MIN_VOICES_BYTES):
        raise SystemExit(f"Downloaded voices file looks incomplete: {voices_path}")

    return model_path, voices_path


def read_text(args: argparse.Namespace) -> str:
    parts: list[str] = []
    if args.text:
        parts.append(args.text)
    if args.text_file:
        parts.append(Path(args.text_file).read_text(encoding="utf-8"))
    if not parts and not sys.stdin.isatty():
        stdin_text = sys.stdin.read().strip()
        if stdin_text:
            parts.append(stdin_text)
    if not parts:
        raise SystemExit("Provide --text, --text-file, or pipe text on stdin.")
    return "\n".join(parts).strip()


def synthesize(args: argparse.Namespace) -> None:
    assert_optional_dependencies()
    model_path, voices_path = ensure_model_files(args.model_dir, args.download)

    from kokoro_onnx import Kokoro
    import soundfile as sf

    text = read_text(args)
    kokoro = Kokoro(str(model_path), str(voices_path))
    samples, sample_rate = kokoro.create(
        text,
        voice=args.voice,
        speed=args.speed,
        lang=args.lang,
        sentence_pause=args.sentence_pause,
        clause_pause=args.clause_pause,
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(args.out, samples, sample_rate)
    print(f"Wrote {args.out} ({sample_rate} Hz, {len(samples) / sample_rate:.2f}s)")


def check(args: argparse.Namespace) -> None:
    assert_optional_dependencies()
    model_path, voices_path = ensure_model_files(args.model_dir, args.download)
    print("Kokoro TTS is ready.")
    print(f"Model:  {model_path} ({model_path.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"Voices: {voices_path} ({voices_path.stat().st_size / 1024 / 1024:.1f} MB)")


def parse_args(argv: Iterable[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate speech with Kokoro-82M using kokoro-onnx.")
    parser.add_argument("--text", help="Text to synthesize.")
    parser.add_argument("--text-file", help="UTF-8 text file to synthesize.")
    parser.add_argument("--out", type=Path, default=Path("kokoro_audio.wav"), help="Output WAV path.")
    parser.add_argument("--voice", default="af_heart", help="Kokoro voice id, e.g. af_heart, af_sky, am_adam.")
    parser.add_argument("--speed", type=float, default=1.0, help="Speaking speed multiplier.")
    parser.add_argument("--lang", default="en-us", help="Language/accent code for phonemization.")
    parser.add_argument("--sentence-pause", type=float, default=0.25, help="Pause inserted between sentences.")
    parser.add_argument("--clause-pause", type=float, default=0.1, help="Pause inserted between clauses.")
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR, help="Directory containing Kokoro model files.")
    parser.add_argument("--download", action="store_true", help="Download missing model files into --model-dir.")
    parser.add_argument("--check", action="store_true", help="Only verify dependencies and model files.")
    return parser.parse_args(list(argv))


def main(argv: Iterable[str] = sys.argv[1:]) -> int:
    args = parse_args(argv)
    args.model_dir = args.model_dir.expanduser()
    try:
        if args.check:
            check(args)
        else:
            synthesize(args)
    except SystemExit:
        raise
    except Exception as exc:
        eprint(f"Kokoro TTS failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
