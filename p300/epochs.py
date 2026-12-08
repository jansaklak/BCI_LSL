"""Lossless stimulus windows for a future classifier. No model or filtering."""
from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np


def stream_layout(info, cfg):
    root = ET.fromstring(info.as_xml())
    channels = [{key: channel.findtext(key, "") for key in ("label", "type", "unit")}
                for channel in root.findall("./desc/channels/channel")]
    if len(channels) != info.channel_count():
        raise ValueError("Niekompletne metadane kanałów LSL.")
    eeg_indices = [i for i, channel in enumerate(channels) if channel["type"].upper() == "EEG"]
    if len(eeg_indices) != cfg["eeg"]["expected_eeg_channels"]:
        raise ValueError(f"Oczekiwano 64 EEG, znaleziono {len(eeg_indices)}. Sprawdź config.json.")
    fs = float(info.nominal_srate())
    if fs != cfg["eeg"]["expected_srate"]:
        raise ValueError(f"Oczekiwano {cfg['eeg']['expected_srate']} Hz, otrzymano {fs} Hz.")
    return {"channels": channels, "eeg_indices": eeg_indices, "sample_rate": fs,
            "name": info.name(), "source_id": info.source_id()}


@dataclass
class Epoch:
    """data: actual received samples × ALL channels, in native stream units.

    No interpolation, reference subtraction, filtering or baseline correction is
    applied to data. timestamps are LSL timestamps corrected to the local clock.
    Instruction labels describe the protocol, not observed attention or P300.
    """
    data: np.ndarray
    timestamps: np.ndarray
    metadata: dict

    @property
    def time(self):
        return self.timestamps - self.metadata["onset_lsl"]

    @property
    def eeg_uv(self):
        indices = self.metadata["layout"]["eeg_indices"]
        aliases = {"uv": 1., "µv": 1., "μv": 1., "microvolts": 1., "microvolt": 1.,
                   "v": 1e6, "volts": 1e6, "mv": 1e3, "millivolts": 1e3}
        factors = [aliases[self.metadata["layout"]["channels"][i]["unit"].lower()] for i in indices]
        return self.data[:, indices].astype(float) * np.asarray(factors)

    def baseline_corrected_eeg(self, window=None):
        lo, hi = window or self.metadata["baseline_seconds"]
        mask = (self.time >= lo) & (self.time < hi)
        if not mask.any():
            raise ValueError("Brak próbek w oknie baseline.")
        eeg = self.eeg_uv
        return eeg - eeg[mask].mean(axis=0, keepdims=True)

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # NPZ opens with allow_pickle=False. Sidecar metadata is human readable.
        text = json.dumps(self.metadata, ensure_ascii=False, allow_nan=False)
        np.savez_compressed(path, data=self.data, timestamps=self.timestamps,
                            time=self.time, metadata=np.array(text))
        path.with_suffix(".json").write_text(text, encoding="utf-8")

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as archive:
            return cls(archive["data"], archive["timestamps"], json.loads(archive["metadata"].item()))


class EpochBuffer:
    def __init__(self, cfg, layout):
        self.cfg, self.layout = cfg, layout
        self.chunks = deque()
        self.last = None

    def add(self, samples, timestamps):
        if not len(timestamps):
            return
        t = np.asarray(timestamps, dtype=float)
        x = np.asarray(samples, dtype=np.float32)
        if x.shape != (len(t), len(self.layout["channels"])):
            raise ValueError("Niezgodny rozmiar danych EEG.")
        if not np.all(np.isfinite(t)):
            raise ValueError("Nieprawidłowe znaczniki czasu EEG.")
        self.chunks.append((t, x))
        self.last = float(t[-1])
        while self.chunks and self.chunks[0][0][-1] < self.last - self.cfg["epochs"]["buffer_seconds"]:
            self.chunks.popleft()

    def extract(self, metadata, final=False):
        onset = metadata["onset_lsl"]
        lo, hi = self.cfg["epochs"]["window_seconds"]
        if not final and (self.last is None or self.last < onset + hi):
            return None
        parts = []
        for t, x in self.chunks:
            mask = (t >= onset + lo) & (t <= onset + hi)
            if mask.any():
                parts.append((t[mask], x[mask]))
        t = np.concatenate([t for t, _ in parts]) if parts else np.empty(0)
        x = np.concatenate([x for _, x in parts]) if parts else np.empty((0, len(self.layout["channels"])), dtype=np.float32)
        problems = []
        fs = self.layout["sample_rate"]
        if not len(t):
            problems.append("no_eeg")
        else:
            if t[0] > onset + lo + 1.5 / fs:
                problems.append("missing_baseline_start")
            if t[-1] < onset + hi - 1.5 / fs:
                problems.append("missing_epoch_end")
            if np.any(np.diff(t) > self.cfg["epochs"]["max_gap_samples"] / fs):
                problems.append("sample_gap")
            if np.any(np.diff(t) <= 0):
                problems.append("nonmonotonic_timestamps")
            if not np.all(np.isfinite(x)):
                problems.append("nonfinite_samples")
        return Epoch(x, t, {**metadata, "layout": self.layout, "window_seconds": [lo, hi],
                            "baseline_seconds": self.cfg["epochs"]["baseline_seconds"],
                            "sample_count": len(t), "valid_timing": not problems,
                            "timing_problems": problems, "processing": "raw; clock correction only"})
