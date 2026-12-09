"""Epoch extraction after optional continuous filtering; raw samples are retained."""
from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from typing import Optional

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
    """data: samples × ALL channels, in native units; may be filtered continuously.

    No filtering is performed here. raw_data retains original samples when the
    continuous filter is active. timestamps are corrected to the local LSL clock.
    Instruction labels describe the protocol, not observed attention or P300.
    """
    data: np.ndarray
    timestamps: np.ndarray
    metadata: dict
    raw_data: Optional[np.ndarray] = None

    @property
    def time(self):
        return self.timestamps - self.metadata["onset_lsl"]

    @property
    def eeg_uv(self):
        return self._eeg_uv(self.data)

    @property
    def raw_eeg_uv(self):
        return self._eeg_uv(self.data if self.raw_data is None else self.raw_data)

    def _eeg_uv(self, data):
        indices = self.metadata["layout"]["eeg_indices"]
        aliases = {"uv": 1., "µv": 1., "μv": 1., "microvolts": 1., "microvolt": 1.,
                   "v": 1e6, "volts": 1e6, "mv": 1e3, "millivolts": 1e3}
        factors = [aliases[self.metadata["layout"]["channels"][i]["unit"].lower()] for i in indices]
        return data[:, indices].astype(float) * np.asarray(factors)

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
        arrays = {"data": self.data, "timestamps": self.timestamps,
                  "time": self.time, "metadata": np.array(text)}
        if self.raw_data is not None:
            arrays["raw_data"] = self.raw_data
        np.savez_compressed(path, **arrays)
        path.with_suffix(".json").write_text(text, encoding="utf-8")

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as archive:
            return cls(archive["data"], archive["timestamps"], json.loads(archive["metadata"].item()),
                       archive["raw_data"] if "raw_data" in archive.files else None)


class EpochBuffer:
    def __init__(self, cfg, layout):
        self.cfg, self.layout = cfg, layout
        self.chunks = deque()
        self.last = None

    def add(self, samples, timestamps, raw_samples=None, filter_valid=None):
        if not len(timestamps):
            return
        t = np.asarray(timestamps, dtype=float)
        x = np.asarray(samples, dtype=np.float32)
        if x.shape != (len(t), len(self.layout["channels"])):
            raise ValueError("Niezgodny rozmiar danych EEG.")
        if not np.all(np.isfinite(t)):
            raise ValueError("Nieprawidłowe znaczniki czasu EEG.")
        raw = None if raw_samples is None else np.asarray(raw_samples, dtype=np.float32)
        valid = np.ones(len(t), dtype=bool) if filter_valid is None else np.asarray(filter_valid, dtype=bool)
        if (raw is not None and raw.shape != x.shape) or valid.shape != t.shape:
            raise ValueError("Niezgodny rozmiar surowych danych/maski rozgrzewki.")
        self.chunks.append((t, x, raw, valid))
        self.last = float(t[-1])
        while self.chunks and self.chunks[0][0][-1] < self.last - self.cfg["epochs"]["buffer_seconds"]:
            self.chunks.popleft()

    def extract(self, metadata, final=False):
        onset = metadata["onset_lsl"]
        lo, hi = self.cfg["epochs"]["window_seconds"]
        if not final and (self.last is None or self.last < onset + hi):
            return None
        parts = []
        for t, x, raw, valid in self.chunks:
            mask = (t >= onset + lo) & (t <= onset + hi)
            if mask.any():
                parts.append((t[mask], x[mask], raw[mask] if raw is not None else None, valid[mask]))
        t = np.concatenate([part[0] for part in parts]) if parts else np.empty(0)
        x = np.concatenate([part[1] for part in parts]) if parts else np.empty((0, len(self.layout["channels"])), dtype=np.float32)
        raw = (np.concatenate([part[2] for part in parts])
               if parts and all(part[2] is not None for part in parts) else None)
        filters_ok = all(part[3].all() for part in parts)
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
        filtered = bool(metadata.get("filters", {}).get("active"))
        if filtered and raw is None:
            if parts:
                raise ValueError("Brak surowych próbek dla filtrowanej epoki.")
            raw = np.empty_like(x)
        filter_problems = [] if filters_ok else ["filter_warmup_or_reset"]
        return Epoch(x, t, {**metadata, "layout": self.layout, "window_seconds": [lo, hi],
                            "baseline_seconds": self.cfg["epochs"]["baseline_seconds"],
                            "sample_count": len(t), "valid_timing": not problems,
                            "timing_problems": problems, "filter_problems": filter_problems,
                            "valid_for_analysis": not problems and not filter_problems,
                            "data_kind": "continuously_filtered" if filtered else "raw",
                            "processing": "continuous causal SOS; clock correction" if filtered else "raw; clock correction only"}, raw)
