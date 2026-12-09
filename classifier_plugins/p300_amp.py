"""Training-free amplitude comparison of exactly three TA and three NI epochs.

Baseline is subtracted separately for every epoch and ROI channel, including
standards. P300-like scores are signed mean voltages, not probabilities or proof
of P300/attention. Acquisition/raw files remain unchanged.
"""
from collections import Counter

import numpy as np

from .interface import Decision
from p300.baseline import correct_baseline


class P300AmpClassifier:
    def __init__(self, context):
        cfg = context["config"]
        self.options = cfg["p300_amp"].copy()
        self.layout = context["layout"]
        self.blocks = {}
        if self.options["expected_deviants_per_choice"] != 3 or cfg["task"]["deviants_per_ear"] != 3:
            raise ValueError("p300-amp wymaga dokładnie 3 oddballi na każde ucho w bloku.")
        self.expected_epochs = 2 * cfg["task"]["trials_per_ear"]
        self.labels = [channel["label"] for channel in self.layout["channels"]]
        self.roi = self._indices(self.options["roi_channels"])
        self.reference = self._indices(self.options["reference_channels"])
        self.eog = [self._indices(pair) for pair in self.options["eog_pairs"]]
        if not self.roi or not self.reference or any(len(pair) != 2 for pair in self.eog):
            raise ValueError("p300-amp: ustaw ROI, referencję i pary EOG.")
        if any(index not in self.layout["eeg_indices"] for index in self.roi):
            raise ValueError("p300-amp: ROI może zawierać tylko kanały EEG.")
        if set(self.roi) & set(self.reference):
            raise ValueError("p300-amp: ROI i referencja muszą być rozłączne.")
        lo, hi = cfg["epochs"]["window_seconds"]
        b0, b1 = self.options["baseline_seconds"]
        p0, p1 = self.options["response_seconds"]
        if not (lo <= b0 < b1 <= 0 < p0 < p1 <= hi):
            raise ValueError("p300-amp: okno baseline/P300 nie mieści się w zapisywanych epokach.")
        for key in ("max_eeg_peak_to_peak_uv", "max_eog_peak_to_peak_uv"):
            if self.options[key] <= 0:
                raise ValueError(f"p300-amp: {key} musi być dodatnie.")
        for key in ("min_amplitude_uv", "min_difference_uv", "baseline_noise_multiplier"):
            if self.options[key] < 0:
                raise ValueError(f"p300-amp: {key} nie może być ujemne.")
        aliases = {"uv": 1., "µv": 1., "μv": 1., "microvolts": 1., "microvolt": 1.,
                   "v": 1e6, "volts": 1e6, "mv": 1e3, "millivolts": 1e3}
        used = set(self.roi + self.reference + [i for pair in self.eog for i in pair])
        self.factors = {}
        for i in used:
            unit = self.layout["channels"][i]["unit"].lower()
            if unit not in aliases:
                raise ValueError(f"p300-amp: nieznana jednostka kanału {self.labels[i]}: {unit}")
            self.factors[i] = aliases[unit]

    def _indices(self, names):
        if len(set(names)) != len(names):
            raise ValueError("p300-amp: powtórzona nazwa kanału.")
        try:
            return [self.labels.index(name) for name in names]
        except ValueError as exc:
            raise ValueError(f"p300-amp: brak kanału z listy {names}; sprawdź konfigurację.") from exc

    @staticmethod
    def _state():
        return {"seen": set(), "duplicates": 0, "aborted": False,
                "counts_seen": Counter(), "rejected": Counter(), "baseline_by_kind": Counter(),
                "baselines": [], "baseline_noise_samples": [], "baseline_sum_max_abs_uv": 0.,
                "responses": {"TAK": [], "NIE": []}}

    def _uv(self, epoch, indices, raw=False):
        data = epoch.raw_data if raw and epoch.raw_data is not None else epoch.data
        return data[:, indices].astype(float) * np.array([self.factors[i] for i in indices])

    def on_epoch(self, epoch):
        meta = epoch.metadata
        state = self.blocks.setdefault(meta["block"], self._state())
        if meta["trial"] in state["seen"]:
            state["duplicates"] += 1
            return None
        state["seen"].add(meta["trial"])
        state["aborted"] |= bool(meta.get("block_aborted") or meta.get("audio_may_be_incomplete"))
        choice, kind = meta["choice"], meta["kind"]
        if choice not in ("TAK", "NIE") or kind not in ("standard", "deviant"):
            raise ValueError("p300-amp: nieprawidłowa etykieta bodźca.")
        if kind == "deviant":
            state["counts_seen"][choice] += 1
        if not meta.get("valid_timing", False):
            state["rejected"]["invalid_timing"] += 1
            return None
        if not meta.get("valid_for_analysis", True):
            state["rejected"]["filter_warmup_or_reset"] += 1
            return None
        if meta.get("block_aborted") or meta.get("audio_may_be_incomplete"):
            state["rejected"]["aborted"] += 1
            return None
        if meta["layout"] != self.layout:
            state["rejected"]["layout_mismatch"] += 1
            return None
        time = epoch.time
        b0, b1 = self.options["baseline_seconds"]
        p0, p1 = self.options["response_seconds"]
        baseline = (time >= b0) & (time <= b1)
        response = (time >= p0) & (time <= p1)
        analysis = (time >= b0) & (time <= p1)
        if not baseline.any() or not response.any():
            state["rejected"]["missing_time_window"] += 1
            return None
        roi = self._uv(epoch, self.roi)
        reference = self._uv(epoch, self.reference).mean(axis=1, keepdims=True)
        eeg = roi - reference
        if not np.isfinite(eeg).all():
            state["rejected"]["nonfinite_eeg"] += 1
            return None
        if np.max(np.ptp(eeg[analysis], axis=0)) > self.options["max_eeg_peak_to_peak_uv"]:
            state["rejected"]["eeg_artifact"] += 1
            return None
        for pair in self.eog:
            # Use original EOG for artifact detection: low-pass must not hide a
            # blink while the EEG and mastoid reference use the filtered path.
            ocular = self._uv(epoch, pair, raw=True)
            difference = ocular[:, 0] - ocular[:, 1]
            if not np.isfinite(difference).all() or np.ptp(difference[analysis]) > self.options["max_eog_peak_to_peak_uv"]:
                state["rejected"]["eog_artifact"] += 1
                return None
        # Center THIS epoch/channel using only its own pre-stimulus samples.
        # Baselines from standards never shift any deviant's response.
        corrected, offsets = correct_baseline(eeg, time, (b0, b1))
        state["baselines"].append({"trial": meta["trial"], "kind": kind, "choice": choice,
                                   "offset_uv_by_channel": offsets.tolist()})
        state["baseline_sum_max_abs_uv"] = max(state["baseline_sum_max_abs_uv"],
            float(np.max(np.abs(corrected[baseline].sum(axis=0)))))
        state["baseline_by_kind"][kind] += 1
        # Estimate baseline fluctuations AFTER centering. Different DC offsets
        # between epochs must not increase the noise threshold. Half-window
        # means retain slow fluctuations; the full baseline mean is now zero.
        midpoint = (b0 + b1) / 2
        for half in (baseline & (time < midpoint), baseline & (time >= midpoint)):
            if half.any():
                state["baseline_noise_samples"].append(float(corrected[half].mean()))
        if kind == "deviant":
            state["responses"][choice].append(corrected[response].mean(axis=0))
        # Wait for the complete block and its three deviants per choice.
        return None

    def on_block_abort(self, block_id):
        self.blocks.setdefault(block_id, self._state())["aborted"] = True
        return self.on_block_end(block_id)

    def on_block_end(self, block_id):
        state = self.blocks.pop(block_id, self._state())
        counts = {choice: len(state["responses"][choice]) for choice in ("TAK", "NIE")}
        details = {"classifier": "p300-amp", "block": block_id,
            "counts_seen": {choice: state["counts_seen"][choice] for choice in counts},
            "counts_accepted": counts, "expected_per_choice": 3,
            "epochs_seen": len(state["seen"]), "baseline_epochs": len(state["baselines"]),
            "baseline_by_kind": dict(state["baseline_by_kind"]), "rejected": dict(state["rejected"]),
            "roi_channels": self.options["roi_channels"], "reference_channels": self.options["reference_channels"],
            "baseline_seconds": self.options["baseline_seconds"], "response_seconds": self.options["response_seconds"],
            "baseline_mode": "per_epoch_per_channel",
            "baseline_noise_method": "centered_half_window_mad",
            "baselines_uv_by_epoch": state["baselines"],
            "baseline_sum_max_abs_uv": state["baseline_sum_max_abs_uv"],
            "amplitudes_uv": None, "trial_amplitudes_uv": None,
            "baseline_noise_uv": None, "difference_uv": None}

        def abstain(reason, message):
            return Decision("BRAK_DECYZJI", {**details, "reason": reason, "message": message})

        if state["aborted"]:
            return abstain("aborted", "Blok został przerwany.")
        if state["duplicates"]:
            return abstain("duplicate_epochs", "Powtórzone okna EEG w bloku.")
        if len(state["seen"]) != self.expected_epochs:
            return abstain("incomplete_block", "Nie odebrano wszystkich bodźców bloku.")
        if any(state["counts_seen"][choice] != 3 for choice in counts):
            return abstain("wrong_deviant_count", "W bloku musi być dokładnie 3 TA i 3 NI.")
        if any(count != 3 for count in counts.values()):
            return abstain("insufficient_clean_deviants", "Brakuje 3 poprawnych oddballi dla obu odpowiedzi.")
        fluctuations = np.array(state["baseline_noise_samples"])
        # Robust spread of centered pre-stimulus half-window means, in µV;
        # a heuristic noise scale, not a confidence interval or probability.
        noise = float(1.4826 * np.median(np.abs(fluctuations - np.median(fluctuations)))) if len(fluctuations) else 0.
        scores = {choice: np.stack(state["responses"][choice]).mean(axis=1)
                  for choice in counts}
        means = {choice: float(values.mean()) for choice, values in scores.items()}
        delta = means["TAK"] - means["NIE"]
        threshold = max(self.options["min_difference_uv"], self.options["baseline_noise_multiplier"] * noise)
        details.update(amplitudes_uv=means, trial_amplitudes_uv={key: value.tolist() for key, value in scores.items()},
            baseline_noise_uv=noise, difference_uv=delta,
            required_difference_uv=threshold)
        if max(means.values()) < self.options["min_amplitude_uv"]:
            return abstain("no_positive_response", "Brak dostatecznej dodatniej odpowiedzi w oknie P300.")
        if abs(delta) <= threshold:
            return abstain("small_difference", "Różnica TAK/NIE jest zbyt mała względem progu i baseline.")
        return Decision("TAK" if delta > 0 else "NIE", {**details, "reason": "larger_mean_amplitude"})


def create_classifier(context):
    return P300AmpClassifier(context)
