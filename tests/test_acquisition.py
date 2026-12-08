import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from inspect_xdf import inspect
from p300.acquisition import Acquisition
from p300.audio import decode_stimuli
from p300.common import CHOICES, ROOT, load_config, new_rng, sequence
from p300.epochs import Epoch, EpochBuffer
from simulate_session import run_simulation, synthetic_layout


class AcquisitionTests(unittest.TestCase):
    def test_sequence_counts_and_gaps_in_each_ear(self):
        cfg, rng = load_config(), new_rng(load_config())
        for _ in range(200):
            trials = sequence(cfg, rng)
            for choice in CHOICES:
                kinds = [t["kind"] for t in trials if t["choice"] == choice]
                indices = np.flatnonzero(np.array(kinds) == "deviant")
                self.assertEqual(len(kinds), cfg["task"]["trials_per_ear"])
                self.assertEqual(len(indices), cfg["task"]["deviants_per_ear"])
                self.assertGreaterEqual(indices[0], cfg["task"]["min_standards_between_deviants"])
                self.assertTrue(np.all(np.diff(indices) > cfg["task"]["min_standards_between_deviants"]))

    def test_recording_confirms_layout_and_no_stimulus_markers(self):
        files = list((ROOT / "Recordings").rglob("*.xdf"))
        if not files:
            self.skipTest("Brak przykładowego nagrania")
        streams = inspect(files[0])
        self.assertEqual(len(streams), 1)
        self.assertEqual(streams[0]["name"], "BioSemi")
        self.assertEqual(streams[0]["source_id"], "EEG-PC2")
        self.assertEqual(streams[0]["channels"], synthetic_layout()["channels"])

    def test_audio_is_silent_in_opposite_ear(self):
        for key, samples in decode_stimuli(load_config()).items():
            active = 0 if key.startswith("TAK") else 1
            self.assertGreater(np.max(np.abs(samples[:, active])), 0.1)
            self.assertTrue(np.all(samples[:, 1 - active] == 0))

    def test_windows_preserve_raw_samples_and_are_relative_to_marker(self):
        cfg, layout = load_config(), synthetic_layout()
        buffer = EpochBuffer(cfg, layout)
        t = 10 + np.arange(2048) / 512
        x = np.arange(len(t) * 89, dtype=np.float32).reshape(-1, 89)
        for i in range(0, len(t), 71):
            buffer.add(x[i:i + 71], t[i:i + 71])
        metadata = {"onset_lsl": 11., "kind": "standard"}
        epoch = buffer.extract(metadata)
        mask = (t >= 10.8) & (t <= 12.)
        np.testing.assert_array_equal(epoch.data, x[mask])
        np.testing.assert_array_equal(epoch.timestamps, t[mask])
        np.testing.assert_array_equal(epoch.time, t[mask] - 11.)
        np.testing.assert_array_equal(epoch.eeg_uv, x[mask][:, 1:65])
        self.assertTrue(epoch.metadata["valid_timing"])
        np.testing.assert_allclose(epoch.baseline_corrected_eeg()[epoch.time < 0].mean(axis=0), 0, atol=1e-8)

    def test_gaps_and_missing_data_are_saved_and_flagged(self):
        cfg, layout = load_config(), synthetic_layout()
        buffer = EpochBuffer(cfg, layout)
        for start in (10., 11.5):
            t = start + np.arange(200) / 512
            buffer.add(np.zeros((len(t), 89)), t)
        epoch = buffer.extract({"onset_lsl": 11.}, final=True)
        self.assertFalse(epoch.metadata["valid_timing"])
        self.assertIn("missing_baseline_start", epoch.metadata["timing_problems"])
        self.assertIn("missing_epoch_end", epoch.metadata["timing_problems"])
        self.assertIsNone(buffer.extract({"onset_lsl": 20.}))
        empty = buffer.extract({"onset_lsl": 20.}, final=True)
        self.assertEqual(empty.metadata["timing_problems"], ["no_eeg"])
        buffer = EpochBuffer(cfg, layout)
        t = 10 + np.arange(1600) / 512
        mask = (t < 11.2) | (t > 11.3)
        buffer.add(np.zeros((mask.sum(), 89)), t[mask])
        epoch = buffer.extract({"onset_lsl": 11.})
        self.assertIn("sample_gap", epoch.metadata["timing_problems"])

    def test_roundtrip_all_stimuli_and_unknown_attention(self):
        with tempfile.TemporaryDirectory() as directory:
            result, acquisition, epochs = run_simulation(directory)
            self.assertEqual(result["epochs"], 120)
            self.assertEqual(result["invalid_timing"], 0)
            self.assertEqual(result["decisions"], [])
            self.assertEqual(result["counts"][0], {
                "TAK_standard": 24, "NIE_standard": 24, "TAK_deviant": 6, "NIE_deviant": 6})
            for metadata in epochs:
                self.assertEqual(metadata["event"], "epoch")
                self.assertEqual(metadata["actual_attention"], "unknown")
                restored = Epoch.load(metadata["path"])
                self.assertEqual(restored.metadata["word"], metadata["word"])
            self.assertIsNone(acquisition.classifier)

    def test_optional_decoder_transport_has_no_training_step(self):
        with tempfile.TemporaryDirectory() as directory:
            result, _, _ = run_simulation(directory, "tests.fixture_decoder:create_classifier")
            self.assertEqual([d["choice"] for d in result["decisions"]], ["TAK", "TAK"])
            self.assertTrue(all(d["details"]["test_double"] for d in result["decisions"]))

    def test_duplicate_markers_cannot_export_duplicate_epochs(self):
        with tempfile.TemporaryDirectory() as directory:
            acq = Acquisition(load_config(), synthetic_layout(), directory, lambda m: None, lambda m: None)
            acq.event({"event": "hello", "session": "test"}, 10)
            acq.event({"event": "block_start", "session": "test", "block": "b", "mode": "free"}, 10)
            msg = {"event": "stimulus", "session": "test", "block": "b", **sequence(load_config(), new_rng(load_config()))[0]}
            acq.event(msg, 11)
            with self.assertRaises(ValueError):
                acq.event(msg, 11)
            self.assertEqual(len(acq.pending), 1)

    def test_abort_marks_scheduled_audio_that_may_not_have_played(self):
        with tempfile.TemporaryDirectory() as directory:
            acq = Acquisition(load_config(), synthetic_layout(), directory, lambda m: None, lambda m: None)
            acq.event({"event": "hello", "session": "test"}, 10)
            acq.event({"event": "block_start", "session": "test", "block": "b", "mode": "free"}, 10)
            acq.event({"event": "stimulus", "session": "test", "block": "b",
                       "audio_duration_seconds": 0.3,
                       **sequence(load_config(), new_rng(load_config()))[0]}, 11)
            acq.event({"event": "abort", "session": "test"}, 10.95)
            self.assertTrue(acq.pending[0]["audio_may_be_incomplete"])
            self.assertTrue(acq.pending[0]["block_aborted"])


if __name__ == "__main__":
    unittest.main()
