"""Continuous, causal SOS filtering. No epoch-level filtering or future samples.

Settings validation can be imported in PsychoPy without importing SciPy. Only
the acquisition process constructs the actual filter and needs scipy.signal.
"""
import math

import numpy as np


DEFAULT_FILTERS = {"enabled": False, "highpass_hz": 0.1, "lowpass_hz": 30.,
                   "notch_hz": 50., "notch_q": 30., "order": 2, "warmup_seconds": 10.}


def filter_settings(settings, sample_rate):
    result = {**DEFAULT_FILTERS, **(settings or {})}
    if not isinstance(result["enabled"], bool):
        raise ValueError("Włączanie filtrów musi być wartością logiczną.")
    fs = float(sample_rate)
    if not math.isfinite(fs) or fs <= 0:
        raise ValueError("Niepoprawna częstotliwość próbkowania filtrów.")
    for key in ("highpass_hz", "lowpass_hz", "notch_hz"):
        value = result[key]
        value = None if value is None or value == "" else float(value)
        if value is not None and (not math.isfinite(value) or value < 0):
            raise ValueError(f"Niepoprawne ustawienie {key}.")
        result[key] = value if value else None
        if result["enabled"] and result[key] is not None and result[key] >= fs / 2:
            raise ValueError(f"{key} musi być mniejsze niż połowa próbkowania ({fs / 2:g} Hz).")
    hp, lp = result["highpass_hz"], result["lowpass_hz"]
    if result["enabled"] and hp is not None and lp is not None and hp >= lp:
        raise ValueError("High-pass musi być mniejsze niż low-pass.")
    order = float(result["order"])
    if not math.isfinite(order) or order != int(order) or not 1 <= order <= 8:
        raise ValueError("Rząd HP/LP musi być liczbą całkowitą od 1 do 8.")
    result["order"] = int(order)
    for key in ("notch_q", "warmup_seconds"):
        result[key] = float(result[key])
        if not math.isfinite(result[key]) or result[key] < 0:
            raise ValueError(f"Niepoprawne ustawienie {key}.")
    if result["notch_q"] == 0:
        raise ValueError("Dobroć notch Q musi być dodatnia.")
    return result


class ContinuousFilter:
    def __init__(self, settings, layout, max_gap_samples=3):
        self.fs = float(layout["sample_rate"])
        self.settings = filter_settings(settings, self.fs)
        self.layout = layout
        self.indices = [i for i, channel in enumerate(layout["channels"])
                        if channel["type"].upper() in ("EEG", "EXG")]
        self.active = bool(self.settings["enabled"] and any(
            self.settings[key] is not None for key in ("highpass_hz", "lowpass_hz", "notch_hz")))
        if self.active and not self.indices:
            raise ValueError("Nie znaleziono kanałów EEG/EXG do filtracji.")
        self.max_gap = max_gap_samples / self.fs
        self.sos = np.empty((0, 6))
        self.warmup_seconds = 0.
        if self.active:
            try:
                from scipy import signal
            except ImportError as exc:
                raise ValueError("Brak działającego SciPy w odbiorniku EEG. Uruchom windows/setup.bat "
                                 "lub python -m pip install -r requirements.txt.") from exc
            self.signal = signal
            sections = []
            hp, lp = self.settings["highpass_hz"], self.settings["lowpass_hz"]
            order = self.settings["order"]
            if hp is not None:
                sections.append(signal.butter(order, hp, btype="highpass", fs=self.fs, output="sos"))
            if self.settings["notch_hz"] is not None:
                b, a = signal.iirnotch(self.settings["notch_hz"], self.settings["notch_q"], fs=self.fs)
                sections.append(signal.tf2sos(b, a))
            if lp is not None:
                sections.append(signal.butter(order, lp, btype="lowpass", fs=self.fs, output="sos"))
            self.sos = np.concatenate(sections)
            # Conservative startup guard, not a guarantee of zero transients.
            self.warmup_seconds = max(self.settings["warmup_seconds"], order / (2 * hp) if hp else 0.)
        self.zi = None
        self.started_at = self.last_timestamp = None
        self.reset_count = 0
        self.last_reset_reason = None

    def reset(self, reason):
        self.zi = None
        self.started_at = self.last_timestamp = None
        self.reset_count += 1
        self.last_reset_reason = reason

    @property
    def ready_at(self):
        return None if self.started_at is None else self.started_at + self.warmup_seconds

    def ready_for_epoch(self, prestimulus_seconds=0.):
        return (not self.active or (self.last_timestamp is not None and self.ready_at is not None
                                   and self.last_timestamp >= self.ready_at + prestimulus_seconds))

    def describe(self):
        return {"settings": self.settings.copy(), "active": self.active, "sample_rate": self.fs,
                "channels": [self.layout["channels"][i]["label"] for i in self.indices] if self.active else [],
                "sos": self.sos.tolist(), "phase": "causal", "timestamp_shift_seconds": 0.,
                "warmup_seconds": self.warmup_seconds, "reset_count": self.reset_count,
                "last_reset_reason": self.last_reset_reason}

    def process(self, samples, timestamps):
        x = np.asarray(samples, dtype=np.float32)
        t = np.asarray(timestamps, dtype=float)
        n = len(t)
        if x.shape != (n, len(self.layout["channels"])):
            raise ValueError("Niezgodny rozmiar danych przekazanych do filtrów.")
        if not np.isfinite(t).all():
            raise ValueError("Nieprawidłowe timestampy filtra.")
        if not self.active:
            if n:
                self.last_timestamp = float(t[-1])
            return x.copy(), np.ones(n, dtype=bool)
        y = x.astype(float)
        valid = np.zeros(n, dtype=bool)
        if not n:
            return y, valid
        bad = np.flatnonzero(~np.isfinite(x[:, self.indices]).all(axis=1))
        gaps = np.flatnonzero((np.diff(t) > self.max_gap) | (np.diff(t) <= 0)) + 1
        edges = np.unique(np.concatenate(([0, n], bad, bad + 1, gaps))).astype(int)
        for start, stop in zip(edges[:-1], edges[1:]):
            block = x[start:stop, self.indices].astype(float)
            if not np.isfinite(block).all():
                y[start:stop, self.indices] = np.nan
                self.reset("nonfinite_sample")
                continue
            if self.last_timestamp is not None and (
                    t[start] <= self.last_timestamp or t[start] - self.last_timestamp > self.max_gap):
                self.reset("timestamp_gap_or_reversal")
            if self.zi is None:
                self.zi = self.signal.sosfilt_zi(self.sos)[:, :, None] * block[0][None, None, :]
                self.started_at = float(t[start])
            filtered, self.zi = self.signal.sosfilt(self.sos, block, axis=0, zi=self.zi)
            y[start:stop, self.indices] = filtered
            valid[start:stop] = t[start:stop] >= self.ready_at
            self.last_timestamp = float(t[stop - 1])
        return y.astype(np.float32), valid
