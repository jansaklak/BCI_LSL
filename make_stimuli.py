"""Generate Polish starter MP3 files on macOS; existing recordings are kept."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

from p300.audio import ffmpeg_binary
from p300.common import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voice", default="Zosia")
    parser.add_argument("--force", action="store_true", help="Zastąp istniejące MP3")
    args = parser.parse_args()
    if not shutil.which("say"):
        raise RuntimeError("Generator wymaga macOS. W innych systemach dodaj własne MP3.")
    directory = ROOT / "stimuli"
    directory.mkdir(exist_ok=True)
    for word in ("tak", "ta", "nie", "ni"):
        dest = directory / f"{word}.mp3"
        if dest.exists() and not args.force:
            print("Zachowano:", dest)
            continue
        with tempfile.TemporaryDirectory() as workdir:
            spoken = Path(workdir) / "speech.aiff"
            subprocess.run(["say", "-v", args.voice, "-r", "200", "-o", str(spoken), word], check=True)
            # Remove TTS leading/trailing silence. MP3 is decoded/preloaded at
            # experiment start; timestamp concerns the first decoded PCM sample.
            subprocess.run([ffmpeg_binary(), "-v", "error", "-y", "-i", str(spoken),
                "-af", "silenceremove=start_periods=1:start_duration=0.005:start_threshold=-45dB,"
                       "areverse,silenceremove=start_periods=1:start_duration=0.005:start_threshold=-45dB,areverse",
                "-ar", "48000", "-ac", "1", "-codec:a", "libmp3lame", "-q:a", "2", str(dest)], check=True)
            probe = subprocess.run([ffmpeg_binary(), "-v", "error", "-i", str(dest),
                                    "-f", "f32le", "pipe:1"], capture_output=True)
            if probe.returncode or len(probe.stdout) < 400:
                dest.unlink(missing_ok=True)
                raise RuntimeError("Syntezator nie zapisał mowy. Uruchom generator z terminala "
                                   "mającego dostęp do macOS Speech.")
        print("Utworzono:", dest)


if __name__ == "__main__":
    main()
