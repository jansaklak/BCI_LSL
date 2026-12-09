import copy
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from scipy import signal

from p300.acquisition import Acquisition
from p300.common import load_config, new_rng, sequence
from p300.epochs import Epoch, EpochBuffer
from p300.filters import ContinuousFilter, filter_settings
from simulate_session import synthetic_layout


def settings(**overrides):
    return {"enabled": True, "highpass_hz": 1., "lowpass_hz": 30., "notch_hz": 50.,
            "notch_q": 30., "order": 2, "warmup_seconds": 0., **overrides}


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.layout = {"sample_rate": 512., "eeg_indices": [0, 1], "channels": [
            {"label": name, "type": kind, "unit": "microvolts"} for name, kind in
            (("A1", "EEG"), ("A2", "EEG"), ("EX7", "EXG"), ("Trig1", "Trigger"), ("AUX1", "AUX"))]}

    def test_packet_boundaries_do_not_change_filtered_signal_or_warmup(self):
        x = np.random.default_rng(42).normal(size=(3500, 5)).astype(np.float32) + 1000
        t = 100 + np.arange(len(x)) / 512
        whole = ContinuousFilter(settings(), self.layout)
        expected, expected_valid = whole.process(x, t)
        chunks = ContinuousFilter(settings(), self.layout)
        actual, masks = [], []
        for i in range(0, len(t), 37):
            data, valid = chunks.process(x[i:i + 37], t[i:i + 37])
            actual.append(data)
            masks.append(valid)
        np.testing.assert_array_equal(np.concatenate(actual), expected)
        np.testing.assert_array_equal(np.concatenate(masks), expected_valid)
        self.assertEqual(chunks.reset_count, 0)
        np.testing.assert_allclose(chunks.zi, whole.zi)

    def test_untouched_trigger_aux_and_matched_exg_filtering(self):
        t = np.arange(2048) / 512
        waveform = np.sin(2 * np.pi * 10 * t) + np.sin(2 * np.pi * 50 * t)
        x = np.column_stack([waveform] * 5).astype(np.float32)
        filtered, _ = ContinuousFilter(settings(), self.layout).process(x, t)
        np.testing.assert_array_equal(filtered[:, 3:], x[:, 3:])
        np.testing.assert_array_equal(filtered[:, 0], filtered[:, 2])
        self.assertGreater(np.max(np.abs(filtered[:, 0] - x[:, 0])), 0.1)

    def test_frequency_response_rejects_drift_line_noise_and_high_frequencies(self):
        filt = ContinuousFilter(settings(), self.layout)
        _, response = signal.sosfreqz(filt.sos, worN=[0.05, 10., 50., 100.], fs=512)
        gains = np.abs(response)
        self.assertLess(gains[0], 0.01)
        self.assertGreater(gains[1], 0.9)
        self.assertLess(gains[2], 1e-6)
        self.assertLess(gains[3], 0.1)

    def test_all_stages_can_be_disabled_and_bypass_is_lossless(self):
        x = np.random.default_rng(5).normal(size=(100, 5)).astype(np.float32)
        t = np.arange(100) / 512
        for options in (settings(enabled=False), settings(highpass_hz=0, lowpass_hz=0, notch_hz=None)):
            filt = ContinuousFilter(options, self.layout)
            data, valid = filt.process(x, t)
            np.testing.assert_array_equal(data, x)
            self.assertTrue(valid.all())
            self.assertFalse(filt.active)
            self.assertTrue(filt.ready_for_epoch(1.))

    def test_gap_resets_state_and_restarts_warmup(self):
        filt = ContinuousFilter(settings(), self.layout)
        x = np.random.default_rng(8).normal(size=(1024, 5)).astype(np.float32)
        filt.process(x, np.arange(1024) / 512)
        t = 4 + np.arange(800) / 512
        y = np.full((800, 5), 500., dtype=np.float32)
        after_gap, valid = filt.process(y, t)
        fresh, fresh_valid = ContinuousFilter(settings(), self.layout).process(y, t)
        np.testing.assert_array_equal(after_gap, fresh)
        np.testing.assert_array_equal(valid, fresh_valid)
        self.assertEqual(filt.reset_count, 1)
        self.assertFalse(valid[0])
        self.assertTrue(valid[-1])

    def test_gap_inside_packet_matches_gap_between_packets(self):
        x = np.random.default_rng(9).normal(size=(1000, 5)).astype(np.float32)
        t = np.arange(1000) / 512
        t[500:] += 1.
        whole, _ = ContinuousFilter(settings(), self.layout).process(x, t)
        split = ContinuousFilter(settings(), self.layout)
        first, _ = split.process(x[:500], t[:500])
        second, _ = split.process(x[500:], t[500:])
        np.testing.assert_array_equal(np.concatenate([first, second]), whole)

    def test_nonfinite_sample_does_not_poison_later_filter_output(self):
        filt = ContinuousFilter(settings(), self.layout)
        x = np.ones((1600, 5), dtype=np.float32)
        x[200, 0] = np.nan
        data, valid = filt.process(x, np.arange(1600) / 512)
        self.assertFalse(valid[200])
        self.assertTrue(np.isfinite(data[201:]).all())
        self.assertTrue(valid[-1])
        self.assertEqual(filt.last_reset_reason, "nonfinite_sample")

    def test_invalid_frequencies_order_and_q_are_rejected(self):
        for overrides in ({"lowpass_hz": 256}, {"highpass_hz": 40}, {"notch_hz": 256},
                          {"notch_q": 0}, {"order": 2.5}, {"order": 9}, {"highpass_hz": float("nan")}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                filter_settings(settings(**overrides), 512)

    def test_causal_processing_does_not_depend_on_future_samples(self):
        x = np.random.default_rng(10).normal(size=(2000, 5)).astype(np.float32)
        changed = x.copy()
        changed[1000:, :3] += 500
        a, _ = ContinuousFilter(settings(), self.layout).process(x, np.arange(2000) / 512)
        b, _ = ContinuousFilter(settings(), self.layout).process(changed, np.arange(2000) / 512)
        np.testing.assert_array_equal(a[:1000], b[:1000])


class FilterAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()
        self.cfg["filters"] = settings()
        self.layout = synthetic_layout()

    def test_epochs_equal_filtered_continuous_slice_and_raw_is_portable(self):
        with tempfile.TemporaryDirectory() as directory:
            emitted = []
            acq = Acquisition(self.cfg, self.layout, directory, lambda m: None, emitted.append)
            t = 100 + np.arange(4096) / 512
            x = np.random.default_rng(11).normal(size=(4096, 89)).astype(np.float32) + 1000
            expected, _ = ContinuousFilter(self.cfg["filters"], self.layout).process(x, t)
            acq.event({"event": "hello", "session": "s"}, 100)
            acq.eeg(x[:1024], t[:1024])
            acq.event({"event": "block_start", "session": "s", "block": "b", "mode": "free"}, 102)
            trial = sequence(self.cfg, new_rng(self.cfg))[0]
            acq.event({"event": "stimulus", "session": "s", "block": "b", **trial}, 103)
            for i in range(1024, len(t), 41):
                acq.eeg(x[i:i + 41], t[i:i + 41])
                acq.tick(float(t[min(i + 40, len(t) - 1)]))
            self.assertEqual(len(emitted), 1)
            epoch = Epoch.load(emitted[0]["path"])
            mask = (t >= 102.8) & (t <= 104.)
            np.testing.assert_array_equal(epoch.data, expected[mask])
            np.testing.assert_array_equal(epoch.raw_data, x[mask])
            np.testing.assert_array_equal(epoch.timestamps, t[mask])
            np.testing.assert_array_equal(epoch.raw_eeg_uv, x[mask][:, 1:65])
            self.assertTrue(epoch.metadata["valid_for_analysis"])
            self.assertEqual(epoch.metadata["data_kind"], "continuously_filtered")
            self.assertEqual(epoch.metadata["filters"]["phase"], "causal")

    def test_warmup_samples_are_marked_unusable_without_changing_timestamps(self):
        filt = ContinuousFilter(self.cfg["filters"], self.layout)
        buffer = EpochBuffer(self.cfg, self.layout)
        t = 100 + np.arange(1600) / 512
        x = np.ones((1600, 89), dtype=np.float32)
        data, valid = filt.process(x, t)
        buffer.add(data, t, raw_samples=x, filter_valid=valid)
        epoch = buffer.extract({"onset_lsl": 100.5, "filters": filt.describe()})
        self.assertTrue(epoch.metadata["valid_timing"])
        self.assertFalse(epoch.metadata["valid_for_analysis"])
        self.assertEqual(epoch.metadata["filter_problems"], ["filter_warmup_or_reset"])

    def test_psychopy_configuration_is_acknowledged_and_waits_for_real_samples(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["filters"]["enabled"] = False
        statuses = []
        with tempfile.TemporaryDirectory() as directory:
            acq = Acquisition(cfg, self.layout, directory, statuses.append, lambda m: None)
            acq.event({"event": "hello", "session": "s"}, 100)
            acq.event({"event": "configure_filters", "session": "s", "filters": settings()}, 100)
            acq.tick(100)
            self.assertEqual(statuses[-1]["event"], "filters_configured")
            self.assertFalse(statuses[-1]["ready"])
            with self.assertRaisesRegex(ValueError, "rozgrzewkę"):
                acq.event({"event": "block_start", "session": "s", "block": "b", "mode": "free"}, 100)
            t = 100 + np.arange(800) / 512
            acq.eeg(np.ones((800, 89)), t)
            acq.tick(float(t[-1]))
            self.assertEqual(statuses[-1]["event"], "filters_ready")
            saved = json.loads((Path(directory) / "config.json").read_text())
            self.assertTrue(saved["filters"]["enabled"])
            acq.event({"event": "block_start", "session": "s", "block": "b", "mode": "free"}, 102)
            previous = acq.filters
            with self.assertRaisesRegex(ValueError, "trakcie bloku"):
                acq.event({"event": "configure_filters", "session": "s", "filters": settings(lowpass_hz=20)}, 102)
            self.assertIs(acq.filters, previous)

    def test_same_settings_preserve_history_and_new_settings_clear_old_buffer(self):
        with tempfile.TemporaryDirectory() as directory:
            acq = Acquisition(self.cfg, self.layout, directory, lambda m: None, lambda m: None)
            acq.event({"event": "hello", "session": "s"}, 100)
            acq.eeg(np.ones((800, 89)), 100 + np.arange(800) / 512)
            old = acq.filters
            acq.event({"event": "configure_filters", "session": "s", "filters": settings()}, 102)
            self.assertIs(acq.filters, old)
            self.assertTrue(acq.buffer.chunks)
            acq.event({"event": "configure_filters", "session": "s", "filters": settings(lowpass_hz=20)}, 102)
            self.assertIsNot(acq.filters, old)
            self.assertFalse(acq.buffer.chunks)
            self.assertFalse(acq.filters_ready())


if __name__ == "__main__":
    unittest.main()
