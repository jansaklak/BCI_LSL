import copy
import tempfile
import unittest

import numpy as np

from pathlib import Path

from classifier_plugins.p300_amp import P300AmpClassifier
from p300.common import bci_questions, load_config, new_rng, sequence
from p300.epochs import Epoch
from simulate_session import run_simulation, synthetic_layout


class P300AmpTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()
        self.layout = synthetic_layout()
        self.decoder = self.new_decoder()

    def new_decoder(self, cfg=None):
        return P300AmpClassifier({"config": cfg or self.cfg, "layout": self.layout})

    def make_epochs(self, amps=None, block="b", standard_baseline=0., deviant_baseline=0.):
        amps = amps or {"TAK": [6., 6., 6.], "NIE": [2., 2., 2.]}
        counters = {choice: 0 for choice in amps}
        labels = [channel["label"] for channel in self.layout["channels"]]
        roi = [labels.index(name) for name in self.cfg["p300_amp"]["roi_channels"]]
        refs = [labels.index(name) for name in self.cfg["p300_amp"]["reference_channels"]]
        time = np.arange(615) / 512 - 0.2
        response = (time >= 0.3) & (time <= 0.6)
        epochs = []
        for trial in sequence(self.cfg, new_rng(self.cfg)):
            data = np.full((len(time), 89), 1000., dtype=np.float32)
            data[:, refs[0]] = 900.
            data[:, refs[1]] = 1100.
            base = deviant_baseline if trial["kind"] == "deviant" else standard_baseline
            data[:, roi] += base
            if trial["kind"] == "deviant":
                i = counters[trial["choice"]]
                data[np.ix_(response, roi)] += amps[trial["choice"]][i]
                counters[trial["choice"]] += 1
            meta = {**trial, "block": block, "layout": self.layout, "onset_lsl": 0.,
                    "valid_timing": True, "instructed_target": "NIE", "actual_attention": "unknown"}
            epochs.append(Epoch(data, time.copy(), meta))
        return epochs

    def decide(self, epochs, decoder=None, block="b"):
        decoder = decoder or self.decoder
        for epoch in epochs:
            self.assertIsNone(decoder.on_epoch(epoch))
        return decoder.on_block_end(block)

    def test_exactly_three_oddballs_and_both_labels_get_their_own_baseline(self):
        result = self.decide(self.make_epochs())
        self.assertEqual(result.choice, "TAK")  # Does not use instructed_target='NIE'.
        self.assertEqual(result.details["baseline_epochs"], 30)
        self.assertEqual(result.details["baseline_by_kind"], {"standard": 24, "deviant": 6})
        self.assertEqual(result.details["counts_accepted"], {"TAK": 3, "NIE": 3})
        self.assertEqual(result.details["trial_amplitudes_uv"]["TAK"], [6., 6., 6.])
        self.assertAlmostEqual(result.details["amplitudes_uv"]["NIE"], 2.)

    def test_standard_baselines_do_not_shift_deviant_amplitudes(self):
        result = self.decide(self.make_epochs(standard_baseline=10.,
            amps={"TAK": [15.] * 3, "NIE": [10.] * 3}))
        self.assertEqual(result.choice, "TAK")
        self.assertEqual(result.details["baseline_mode"], "per_epoch_per_channel")
        for item in result.details["baselines_uv_by_epoch"]:
            np.testing.assert_allclose(item["offset_uv_by_channel"], [10.] * 3 if item["kind"] == "standard" else [0.] * 3)
        self.assertAlmostEqual(result.details["amplitudes_uv"]["TAK"], 15.)
        self.assertAlmostEqual(result.details["amplitudes_uv"]["NIE"], 10.)
        self.assertLess(result.details["baseline_sum_max_abs_uv"], 1e-9)

    def test_three_values_are_averaged_rather_than_maximized(self):
        result = self.decide(self.make_epochs(amps={"TAK": [8., 0., 0.], "NIE": [4., 4., 4.]}))
        self.assertEqual(result.choice, "NIE")
        self.assertAlmostEqual(result.details["amplitudes_uv"]["TAK"], 8. / 3)

    def test_large_early_and_late_peaks_are_outside_response_window(self):
        epochs = self.make_epochs(amps={"TAK": [0.] * 3, "NIE": [4.] * 3})
        roi = self.decoder.roi
        for epoch in epochs:
            if epoch.metadata["kind"] == "deviant" and epoch.metadata["choice"] == "TAK":
                mask = ((epoch.time >= 0.1) & (epoch.time < 0.2)) | (epoch.time >= 0.8)
                epoch.data[np.ix_(mask, roi)] += 40
        self.assertEqual(self.decide(epochs).choice, "NIE")

    def test_common_mastoid_signal_is_subtracted_sample_by_sample(self):
        epochs = self.make_epochs()
        for epoch in epochs:
            shared = 30 * np.sin(2 * np.pi * 3 * epoch.time)
            epoch.data[:, self.decoder.roi + self.decoder.reference] += shared[:, None]
        result = self.decide(epochs)
        self.assertEqual(result.choice, "TAK")
        self.assertAlmostEqual(result.details["amplitudes_uv"]["TAK"], 6., places=4)

    def test_eog_artifact_prevents_decision_with_only_two_clean_deviants(self):
        epochs = self.make_epochs()
        bad = next(e for e in epochs if e.metadata["kind"] == "deviant")
        bad.data[(bad.time >= 0.4) & (bad.time < 0.45), 65] += 400  # EX1
        result = self.decide(epochs)
        self.assertEqual(result.choice, "BRAK_DECYZJI")
        self.assertEqual(result.details["reason"], "insufficient_clean_deviants")
        self.assertEqual(result.details["rejected"], {"eog_artifact": 1})

    def test_missing_timing_rejects_a_deviant(self):
        epochs = self.make_epochs()
        next(e for e in epochs if e.metadata["kind"] == "deviant").metadata["valid_timing"] = False
        self.assertEqual(self.decide(epochs).details["reason"], "insufficient_clean_deviants")

    def test_filter_warmup_is_not_accepted_as_a_clean_deviant(self):
        epochs = self.make_epochs()
        next(e for e in epochs if e.metadata["kind"] == "deviant").metadata["valid_for_analysis"] = False
        result = self.decide(epochs)
        self.assertEqual(result.details["reason"], "insufficient_clean_deviants")
        self.assertEqual(result.details["rejected"], {"filter_warmup_or_reset": 1})

    def test_raw_eog_artifact_is_not_hidden_by_filtered_epoch(self):
        epochs = self.make_epochs()
        bad = next(e for e in epochs if e.metadata["kind"] == "deviant")
        bad.raw_data = bad.data.copy()
        bad.raw_data[(bad.time >= 0.4) & (bad.time < 0.45), 65] += 400
        result = self.decide(epochs)
        self.assertEqual(result.details["reason"], "insufficient_clean_deviants")
        self.assertEqual(result.details["rejected"], {"eog_artifact": 1})

    def test_bad_standard_is_excluded_from_baseline_without_losing_deviants(self):
        epochs = self.make_epochs()
        standard = next(e for e in epochs if e.metadata["kind"] == "standard")
        standard.data[(standard.time >= 0.4) & (standard.time < 0.45), self.decoder.roi[0]] += 400
        result = self.decide(epochs)
        self.assertEqual(result.choice, "TAK")
        self.assertEqual(result.details["baseline_epochs"], 29)
        self.assertEqual(result.details["rejected"], {"eeg_artifact": 1})

    def test_tie_absence_or_negative_response_abstains(self):
        for amplitude in (0., -5., 5.):
            with self.subTest(amplitude=amplitude):
                result = self.decide(self.make_epochs(amps={"TAK": [amplitude] * 3, "NIE": [amplitude] * 3}),
                                     decoder=self.new_decoder())
                self.assertEqual(result.choice, "BRAK_DECYZJI")

    def test_small_difference_is_not_forced_into_a_choice(self):
        result = self.decide(self.make_epochs(amps={"TAK": [5.] * 3, "NIE": [4.8] * 3}))
        self.assertEqual(result.details["reason"], "small_difference")

    def test_epoch_dc_offsets_do_not_change_amplitudes_or_increase_noise(self):
        epochs = self.make_epochs()
        for i, epoch in enumerate(epochs):
            epoch.data[:, self.decoder.roi] += np.array([3 * i - 40, 100 - i, i + 20], dtype=np.float32)
        result = self.decide(epochs)
        self.assertEqual(result.choice, "TAK")
        self.assertAlmostEqual(result.details["amplitudes_uv"]["TAK"], 6.)
        self.assertAlmostEqual(result.details["amplitudes_uv"]["NIE"], 2.)
        self.assertAlmostEqual(result.details["baseline_noise_uv"], 0.)
        self.assertAlmostEqual(result.details["required_difference_uv"], self.cfg["p300_amp"]["min_difference_uv"])

    def test_within_epoch_baseline_fluctuations_can_increase_required_difference(self):
        epochs = self.make_epochs()
        for epoch in epochs:
            pre = (epoch.time >= -0.2) & (epoch.time <= 0)
            epoch.data[np.ix_(pre, self.decoder.roi)] += np.where(epoch.time[pre, None] < -0.1, -8., 8.)
        result = self.decide(epochs)
        self.assertGreater(result.details["required_difference_uv"], self.cfg["p300_amp"]["min_difference_uv"])

    def test_different_offsets_for_tak_and_nie_do_not_reverse_choice(self):
        epochs = self.make_epochs()
        for epoch in epochs:
            epoch.data[:, self.decoder.roi] += -50. if epoch.metadata["choice"] == "TAK" else 50.
        result = self.decide(epochs)
        self.assertEqual(result.choice, "TAK")
        self.assertEqual(result.details["trial_amplitudes_uv"], {"TAK": [6.] * 3, "NIE": [2.] * 3})

    def test_incomplete_block_duplicate_and_extra_deviant_abstain(self):
        epochs = self.make_epochs()
        self.assertEqual(self.decide(epochs[:-1]).details["reason"], "incomplete_block")
        self.assertEqual(self.decide(epochs + [epochs[0]], self.new_decoder()).details["reason"], "duplicate_epochs")
        extra = next(e for e in epochs if e.metadata["kind"] == "standard")
        extra.metadata["kind"] = "deviant"
        self.assertEqual(self.decide(epochs, self.new_decoder()).details["reason"], "wrong_deviant_count")

    def test_block_state_is_released_and_does_not_mix_answers(self):
        self.assertEqual(self.decide(self.make_epochs()).choice, "TAK")
        self.assertEqual(self.decoder.blocks, {})
        result = self.decide(self.make_epochs(block="next", amps={"TAK": [1.] * 3, "NIE": [8.] * 3}), block="next")
        self.assertEqual(result.choice, "NIE")

    def test_aborted_epoch_abstains(self):
        epochs = self.make_epochs()
        epochs[-1].metadata["block_aborted"] = True
        self.assertEqual(self.decide(epochs).details["reason"], "aborted")

    def test_abort_after_all_epochs_also_prevents_a_choice(self):
        for epoch in self.make_epochs():
            self.decoder.on_epoch(epoch)
        decision = self.decoder.on_block_abort("b")
        self.assertEqual(decision.choice, "BRAK_DECYZJI")
        self.assertEqual(decision.details["reason"], "aborted")
        self.assertEqual(self.decoder.blocks, {})

    def test_reference_and_roi_unit_conversion_preserves_microvolt_scores(self):
        layout = copy.deepcopy(self.layout)
        for channel in layout["channels"]:
            channel["unit"] = "V"
        decoder = P300AmpClassifier({"config": self.cfg, "layout": layout})
        epochs = self.make_epochs()
        for epoch in epochs:
            epoch.data = (epoch.data * 1e-6).astype(np.float32)
            epoch.metadata["layout"] = layout
        result = self.decide(epochs, decoder)
        self.assertEqual(result.choice, "TAK")
        self.assertAlmostEqual(result.details["amplitudes_uv"]["TAK"], 6., places=3)

    def test_incorrect_configuration_is_rejected_at_start(self):
        for section, key, value in (("task", "deviants_per_ear", 4),
                                    ("p300_amp", "roi_channels", ["unknown"]),
                                    ("p300_amp", "response_seconds", [0.3, 2.])):
            cfg = copy.deepcopy(self.cfg)
            cfg[section][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.new_decoder(cfg)

    def test_real_plugin_in_acquisition_emits_both_synthetic_answers(self):
        with tempfile.TemporaryDirectory() as directory:
            result, _, _ = run_simulation(directory, "p300-amp", attended_choices=("TAK", "NIE"))
        self.assertEqual([decision["choice"] for decision in result["decisions"]], ["TAK", "NIE"])
        self.assertTrue(all(decision["details"]["baseline_epochs"] == 30 for decision in result["decisions"]))

    def test_continuously_filtered_synthetic_erp_reaches_classifier(self):
        options = {**self.cfg["filters"], "enabled": True}
        with tempfile.TemporaryDirectory() as directory:
            result, _, epochs = run_simulation(directory, "p300-amp", attended_choices=("TAK", "NIE"),
                                               filter_options=options)
            self.assertTrue(all(epoch["data_kind"] == "continuously_filtered" for epoch in epochs))
            self.assertTrue(all(epoch["valid_for_analysis"] for epoch in epochs))
            for decision in result["decisions"]:
                plot_path = Path(decision["details"]["plot_path"])
                self.assertTrue(plot_path.is_file())
                self.assertGreater(plot_path.stat().st_size, 1000)
                self.assertEqual(plot_path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual([decision["choice"] for decision in result["decisions"]], ["TAK", "NIE"])

    def test_supports_six_and_nine_deviants_and_plots_abstain(self):
        for count in (6, 9):
            with self.subTest(count=count), tempfile.TemporaryDirectory() as directory:
                cfg = copy.deepcopy(self.cfg)
                cfg["task"]["deviants_per_ear"] = count
                cfg["task"]["trials_per_ear"] = count * 5
                cfg["p300_amp"]["expected_deviants_per_choice"] = count
                decoder = P300AmpClassifier({"config": cfg, "layout": self.layout, "output_directory": directory})
                labels = [channel["label"] for channel in self.layout["channels"]]
                roi = [labels.index(name) for name in cfg["p300_amp"]["roi_channels"]]
                refs = [labels.index(name) for name in cfg["p300_amp"]["reference_channels"]]
                time = np.arange(615) / 512 - 0.2
                response = (time >= 0.3) & (time <= 0.6)
                for block, tak_amp, expected_choice in (("q1", 6., "TAK"), ("q2", 0., "BRAK_DECYZJI")):
                    for trial in sequence(cfg, new_rng(cfg)):
                        data = np.full((len(time), 89), 1000., dtype=np.float32)
                        data[:, refs] = 1000.
                        if trial["kind"] == "deviant" and trial["choice"] == "TAK":
                            data[np.ix_(response, roi)] += tak_amp
                        meta = {**trial, "block": block, "layout": self.layout, "onset_lsl": 0.,
                                "valid_timing": True, "instructed_target": None, "actual_attention": "unknown"}
                        self.assertIsNone(decoder.on_epoch(Epoch(data, time.copy(), meta)))
                    decision = decoder.on_block_end(block)
                    self.assertEqual(decision.choice, expected_choice)
                    self.assertEqual(decision.details["expected_per_choice"], count)
                    plot_path = Path(decision.details["plot_path"])
                    self.assertTrue(plot_path.is_file())
                    self.assertEqual(plot_path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_bci_questions_normalization(self):
        questions = bci_questions(self.cfg)
        self.assertGreaterEqual(len(questions), 1)
        self.assertTrue(all("id" in q and "text" in q and q["text"] for q in questions))
        normalized = bci_questions({"questions": ["Pytanie A?", {"id": "custom", "text": "Pytanie B?"}]})
        self.assertEqual(normalized, [{"id": "q1", "text": "Pytanie A?"}, {"id": "custom", "text": "Pytanie B?"}])


if __name__ == "__main__":
    unittest.main()
