"""PTB sound construction across PsychoPy versions, without changing onset timing."""
import importlib


def create_ptb_sounds(arrays, task):
    backend = importlib.import_module("psychopy.sound.backend_ptb")
    try:
        devices = importlib.import_module("psychopy.hardware.speaker")
    except ModuleNotFoundError as exc:
        if exc.name != "psychopy.hardware.speaker":
            # Missing PTB dependencies must not be mistaken for an older API.
            raise
        devices = None

    kwargs = {}
    if devices is not None:
        # New API: share one explicitly configured output across all sounds.
        speaker = devices.SpeakerDevice(latencyClass=3)
        if speaker.channels < 2:
            raise RuntimeError("Wyjście dźwięku musi obsługiwać stereo. Wybierz słuchawki.")
        kwargs["speaker"] = speaker
    # Old API: SoundPTB manages shared streams itself. Latency is configured via
    # prefs.hardware['audioLatencyMode'] before the sound backend is imported.
    sounds = {}
    try:
        for name, array in arrays.items():
            sounds[name] = backend.SoundPTB(
                value=array, sampleRate=task["sample_rate"], stereo=True,
                volume=task["volume"], hamming=False, autoLog=False, **kwargs)
        return sounds
    except Exception:
        for sound in sounds.values():
            sound.stop()
        raise
