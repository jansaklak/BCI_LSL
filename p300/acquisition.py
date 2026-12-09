"""Event-aligned window export. All stimulus kinds use the same path."""
from collections import Counter
import importlib
from pathlib import Path

from .common import CHOICES, CODES, EARS, WORDS, encode
from .epochs import EpochBuffer
from .filters import ContinuousFilter, filter_settings


class Acquisition:
    def __init__(self, cfg, layout, directory, emit_status, emit_epoch, emit_decision=None, plugin=None):
        self.cfg, self.layout = cfg, layout
        self.directory = Path(directory)
        if self.directory.exists() and any(self.directory.iterdir()):
            raise FileExistsError("Katalog sesji nie jest pusty. Wybierz nowy katalog, aby nie nadpisać okien.")
        self.directory.mkdir(parents=True, exist_ok=True)
        self.emit_status, self.emit_epoch, self.emit_decision = emit_status, emit_epoch, emit_decision
        self.buffer = EpochBuffer(cfg, layout)
        self.filters = ContinuousFilter(cfg.get("filters"), layout, cfg["epochs"]["max_gap_samples"])
        self.cfg["filters"] = self.filters.settings.copy()
        self.waiting_for_filters = False
        self.blocks, self.pending = {}, []
        self.session = None
        self.counter = 0
        self.classifier = None
        for name, value in (("config", cfg), ("layout", layout)):
            (self.directory / f"{name}.json").write_text(encode(value), encoding="utf-8")
        if plugin:
            if plugin == "p300-amp":
                plugin = "classifier_plugins.p300_amp:create_classifier"
            module, factory = plugin.split(":", 1)
            self.classifier = getattr(importlib.import_module(module), factory)({
                "config": cfg, "layout": layout, "output_directory": str(self.directory)})

    def log(self, filename, message):
        with (self.directory / filename).open("a", encoding="utf-8") as handle:
            handle.write(encode(message) + "\n")

    def status(self, event, **payload):
        message = {"session": self.session, "event": event, **payload}
        self.log("status.jsonl", message)
        self.emit_status(message)

    def filters_ready(self):
        return self.filters.ready_for_epoch(max(0., -self.cfg["epochs"]["window_seconds"][0]))

    def classify(self, method, value):
        if self.classifier is None:
            return
        try:
            decision = getattr(self.classifier, method)(value)
            if decision is not None:
                if decision.choice not in (*CHOICES, "BRAK_DECYZJI"):
                    raise ValueError("Nieprawidłowa odpowiedź klasyfikatora.")
                block = value.metadata["block"] if method == "on_epoch" else value
                message = {"session": self.session, "event": "decision", "block": block,
                           "choice": decision.choice, "details": decision.details}
                self.log("decisions.jsonl", message)
                if self.emit_decision:
                    self.emit_decision(message)
        except Exception as exc:
            # Decoder failure must not stop raw data export.
            self.status("classifier_error", message=str(exc))

    def event(self, msg, timestamp):
        self.log("markers.jsonl", {**msg, "timestamp": timestamp})
        event = msg["event"]
        if event == "hello":
            if self.session and self.session != msg["session"]:
                raise ValueError("Odbiornik ma już inną sesję. Uruchom go ponownie dla nowej procedury.")
            self.session = msg["session"]
            self.status("ready", classifier_attached=self.classifier is not None,
                        filters=self.filters.describe(), filters_ready=self.filters_ready())
            return
        if self.session is None or msg.get("session") != self.session:
            return
        if event == "configure_filters":
            if self.pending or any(not block["done"] for block in self.blocks.values()):
                raise ValueError("Nie można zmieniać filtrów w trakcie bloku ani przy oczekujących epokach.")
            settings = filter_settings(msg["filters"], self.layout["sample_rate"])
            if settings != self.filters.settings:
                # Construct/validate before discarding the old state and buffer.
                filters = ContinuousFilter(settings, self.layout, self.cfg["epochs"]["max_gap_samples"])
                self.filters = filters
                self.buffer = EpochBuffer(self.cfg, self.layout)
            self.cfg["filters"] = settings.copy()
            (self.directory / "config.json").write_text(encode(self.cfg), encoding="utf-8")
            self.waiting_for_filters = True
            self.status("filters_configured", filters=self.filters.describe(), ready=self.filters_ready())
        elif event == "wait_filters":
            self.waiting_for_filters = True
        elif event == "block_start":
            if not self.filters_ready():
                raise ValueError("Filtry czekają na ciągłe EEG i rozgrzewkę przed pierwszą epoką.")
            block = msg["block"]
            if not isinstance(block, str) or not block or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in block):
                raise ValueError("Niepoprawny identyfikator bloku.")
            if block in self.blocks:
                raise ValueError("Powtórzony blok.")
            instructed_target = msg.get("instructed_target")
            if instructed_target is not None and instructed_target not in CHOICES:
                raise ValueError("Nieprawidłowa instrukcja.")
            self.blocks[block] = {"instructed_target": instructed_target, "mode": msg["mode"],
                "end": None, "done": False, "aborted": False,
                "seen": set(), "counts": Counter(), "invalid": 0}
        elif event == "stimulus":
            block = self.blocks[msg["block"]]
            if block["done"] or block["end"] is not None or msg["trial"] in block["seen"]:
                raise ValueError("Powtórzony bodziec lub bodziec poza blokiem.")
            if msg["choice"] not in CHOICES or msg["kind"] not in ("standard", "deviant"):
                raise ValueError("Nieprawidłowy opis bodźca.")
            key = f"{msg['choice']}_{msg['kind']}"
            if (msg["stimulus"] != key or msg["ear"] != EARS[msg["choice"]]
                    or msg["word"] != WORDS[key] or msg["code"] != CODES[key]):
                raise ValueError("Niespójne etykiety bodźca.")
            block["seen"].add(msg["trial"])
            target = block["instructed_target"]
            same_stream = None if target is None else target == msg["choice"]
            offset = self.cfg["epochs"]["audio_onset_offset_seconds"]
            metadata = {**msg, "mode": block["mode"], "instructed_target": target,
                        "is_instructed_stream": same_stream,
                        "is_instructed_oddball": None if same_stream is None else same_stream and msg["kind"] == "deviant",
                        "actual_attention": "unknown", "marker_lsl": timestamp,
                        "block_aborted": False, "audio_may_be_incomplete": False,
                        "onset_lsl": timestamp + offset, "audio_onset_offset_seconds": offset,
                        "timing_reference": "scheduled_audio_onset; acoustic onset not measured"}
            metadata["filters"] = self.filters.describe()
            # Standards AND oddballs are queued here, with identical windows.
            self.pending.append(metadata)
        elif event == "block_end":
            self.blocks[msg["block"]]["end"] = timestamp
        elif event == "abort":
            for block in self.blocks.values():
                if not block["done"]:
                    block["end"] = timestamp
                    block["aborted"] = True
            for metadata in self.pending:
                metadata["block_aborted"] = True
                metadata["audio_may_be_incomplete"] = (
                    metadata["marker_lsl"] + metadata.get("audio_duration_seconds", 0) > timestamp)

    def eeg(self, samples, timestamps):
        if not len(timestamps):
            return
        previous_resets = self.filters.reset_count
        data, valid = self.filters.process(samples, timestamps)
        self.buffer.add(data, timestamps,
                        raw_samples=samples if self.filters.active else None, filter_valid=valid)
        if self.filters.reset_count != previous_resets:
            self.status("filter_reset", filters=self.filters.describe())

    def tick(self, now):
        if self.waiting_for_filters and self.filters_ready():
            self.waiting_for_filters = False
            self.status("filters_ready", filters=self.filters.describe())
        waiting = []
        for metadata in self.pending:
            deadline = (metadata["onset_lsl"] + self.cfg["epochs"]["window_seconds"][1]
                        + self.cfg["epochs"]["wait_for_eeg_seconds"])
            epoch = self.buffer.extract(metadata, final=now > deadline)
            if epoch is None:
                waiting.append(metadata)
                continue
            self.counter += 1
            relative_path = Path("epochs") / metadata["block"] / f"{self.counter:06d}.npz"
            path = self.directory / relative_path
            epoch.save(path)
            summary = {**epoch.metadata, "session": self.session, "event": "epoch",
                       "path": str(path.resolve()), "relative_path": str(relative_path)}
            self.log("epochs.jsonl", summary)
            self.emit_epoch(summary)
            block = self.blocks[metadata["block"]]
            block["counts"][metadata["stimulus"]] += 1
            block["invalid"] += not epoch.metadata["valid_for_analysis"]
            self.classify("on_epoch", epoch)
        self.pending = waiting
        pending_blocks = {metadata["block"] for metadata in waiting}
        for block_id, block in self.blocks.items():
            if block["done"] or block["end"] is None or block_id in pending_blocks:
                continue
            block["done"] = True
            if block["aborted"]:
                if self.classifier is not None and hasattr(self.classifier, "on_block_abort"):
                    self.classify("on_block_abort", block_id)
            else:
                self.classify("on_block_end", block_id)
            self.status("block_complete", block=block_id, counts=dict(block["counts"]),
                        saved=sum(block["counts"].values()), invalid_timing=block["invalid"], aborted=block["aborted"])
