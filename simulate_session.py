"""Verify raw epoch export on synthetic data without EEG, audio or a decoder."""
import json
from pathlib import Path
import tempfile

import numpy as np

from p300.acquisition import Acquisition
from p300.common import load_config, new_rng, sequence
from p300.epochs import Epoch


def synthetic_layout():
    channels = [{"label": "Trig1", "type": "Trigger", "unit": "microvolts"}]
    channels += [{"label": f"{letter}{i}", "type": "EEG", "unit": "microvolts"}
                 for letter in "AB" for i in range(1, 33)]
    channels += [{"label": f"EX{i}", "type": "EXG", "unit": "microvolts"} for i in range(1, 9)]
    channels += [{"label": f"AUX{i}", "type": "AUX", "unit": "microvolts"} for i in range(1, 17)]
    return {"channels": channels, "eeg_indices": list(range(1, 65)),
            "sample_rate": 512., "name": "Synthetic", "source_id": "test"}


def run_simulation(directory, plugin=None, attended_choices=None, filter_options=None):
    cfg, layout = load_config(), synthetic_layout()
    if filter_options is not None:
        cfg["filters"] = filter_options
    messages, epochs, decisions = [], [], []
    acq = Acquisition(cfg, layout, directory, messages.append, epochs.append, decisions.append, plugin)
    session = "synthetic-test"
    acq.event({"session": session, "event": "hello"}, 100.)
    rng = new_rng(cfg)
    noise = np.random.default_rng(42)
    now = 100.
    if acq.filters.active:
        # A continuous prelude supplies actual past samples for filter warmup.
        length = int(np.ceil((acq.filters.warmup_seconds + 0.5) * 512))
        t = now + np.arange(length) / 512
        acq.eeg(noise.normal(size=(length, 89)).astype(np.float32), t)
        now = float(t[-1]) + 1 / 512
    for block_number, target in enumerate(("TAK", None)):
        block = f"test-{block_number}"
        acq.event({"session": session, "event": "block_start", "block": block,
                   "mode": "instructed" if target else "free", "instructed_target": target}, now)
        trials = sequence(cfg, rng)
        onsets = now + 1 + np.arange(len(trials)) * cfg["task"]["soa_seconds"]
        end = onsets[-1] + cfg["epochs"]["window_seconds"][1] + 0.2
        t = now + np.arange(int(np.ceil((end - now) * 512))) / 512
        # Noise by default. Optional artificial ERP tests the amplitude decoder;
        # it cannot establish P300 detectability in an actual participant.
        x = noise.normal(size=(len(t), 89)).astype(np.float32)
        if attended_choices is not None:
            labels = [channel["label"] for channel in layout["channels"]]
            roi = [labels.index(name) for name in cfg["p300_amp"]["roi_channels"]]
            for trial, onset in zip(trials, onsets):
                if trial["kind"] == "deviant" and trial["choice"] == attended_choices[block_number]:
                    waveform = 8 * np.exp(-0.5 * ((t - onset - 0.45) / 0.07) ** 2)
                    x[:, roi] += waveform[:, None]
        event_index = 0
        for i in range(0, len(t), 64):
            chunk_t = t[i:i + 64]
            acq.eeg(x[i:i + 64], chunk_t)
            while event_index < len(trials) and onsets[event_index] <= chunk_t[-1] + 0.15:
                acq.event({"session": session, "event": "stimulus", "block": block,
                           **trials[event_index]}, float(onsets[event_index]))
                event_index += 1
            acq.tick(float(chunk_t[-1]))
        acq.event({"session": session, "event": "block_end", "block": block}, end)
        acq.tick(end)
        if acq.filters.active:
            # Keep EEG flowing during pauses, as the real receiver does.
            pause_t = float(t[-1]) + (np.arange(256) + 1) / 512
            acq.eeg(noise.normal(size=(256, 89)).astype(np.float32), pause_t)
            now = float(pause_t[-1]) + 1 / 512
        else:
            now = end + 0.5
    assert len(epochs) == 4 * cfg["task"]["trials_per_ear"], len(epochs)
    assert all(epoch["valid_timing"] for epoch in epochs)
    assert {epoch["kind"] for epoch in epochs} == {"standard", "deviant"}
    assert all(epoch["instructed_target"] is None for epoch in epochs if epoch["block"] == "test-1")
    sample = Epoch.load(epochs[0]["path"])
    assert sample.eeg_uv.shape[1] == 64 and sample.data.shape[1] == 89
    return {"epochs": len(epochs), "counts": [m["counts"] for m in messages if m["event"] == "block_complete"],
            "invalid_timing": sum(not epoch["valid_timing"] for epoch in epochs),
            "decisions": decisions}, acq, epochs


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        result, _, _ = run_simulation(directory)
        print(json.dumps(result, indent=2, ensure_ascii=False))
