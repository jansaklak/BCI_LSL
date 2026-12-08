"""Decode replaceable MP3/WAV files before the experiment, never during a trial."""
from pathlib import Path
import shutil
import subprocess

import numpy as np

from .common import ROOT


def ffmpeg_binary():
    for candidate in (shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
        if candidate and Path(candidate).is_file():
            return candidate
    # The wheel includes a platform-specific executable, including Windows.
    # No system-wide installation or PATH modification is necessary.
    try:
        import imageio_ffmpeg
        candidate = imageio_ffmpeg.get_ffmpeg_exe()
        if Path(candidate).is_file():
            return candidate
    except (ImportError, RuntimeError, OSError):
        pass
    raise RuntimeError("Brak ffmpeg. W tym środowisku Pythona zainstaluj "
                       "imageio-ffmpeg (python -m pip install imageio-ffmpeg) "
                       "albo dodaj ffmpeg do PATH.")


def decode_stimuli(cfg):
    task = cfg["task"]
    result = {}
    for key, filename in cfg["stimuli"].items():
        path = Path(filename)
        path = path if path.is_absolute() else ROOT / path
        if not path.is_file():
            raise FileNotFoundError(f"Brak {path}. Pobierz pliki stimuli/ z repozytorium "
                                    "albo dodaj własne MP3. Generator make_stimuli.py wymaga macOS.")
        proc = subprocess.run([ffmpeg_binary(), "-v", "error", "-i", str(path),
                               "-ac", "1", "-ar", str(task["sample_rate"]),
                               "-f", "f32le", "pipe:1"], capture_output=True, check=True)
        mono = np.frombuffer(proc.stdout, dtype="<f4").copy()
        if not len(mono) or not np.isfinite(mono).all() or np.max(np.abs(mono)) < 1e-5:
            raise ValueError(f"Puste lub bezgłośne nagranie: {path}")
        duration = len(mono) / task["sample_rate"]
        if duration >= task["soa_seconds"] - task["jitter_seconds"] - 0.02:
            raise ValueError(f"{path.name}: {duration:.3f} s, dłuższe niż dostępne SOA. "
                             "Skróć plik albo zwiększ soa_seconds.")
        # Normalize peaks offline, use one global playback volume. Equal peak
        # amplitudes do NOT establish equal perceptual loudness.
        mono *= 0.8 / np.max(np.abs(mono))
        silence = np.zeros_like(mono)
        result[key] = (np.column_stack((mono, silence)) if key.startswith("TAK_")
                       else np.column_stack((silence, mono)))
    return result
