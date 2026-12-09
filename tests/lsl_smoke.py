"""Exercise the actual receiver process over local LSL (no audio/real EEG)."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import numpy as np
from pylsl import StreamInfo, StreamOutlet, local_clock

from p300.common import ROOT, load_config, new_rng, sequence
from p300.epochs import Epoch
from p300.lsl_io import ResultClient, inlet_by_name, outlet, send
from simulate_session import synthetic_layout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classifier", choices=["p300-amp"])
    args = parser.parse_args()
    cfg = load_config()
    unique = uuid.uuid4().hex[:8]
    cfg["eeg"].update(name=f"Synthetic-{unique}", source_id=f"synthetic-{unique}")
    for key in ("markers", "status", "epochs", "results"):
        cfg["lsl"][key] += f"_{unique}"
    info = StreamInfo(cfg["eeg"]["name"], "EEG", 89, 512, "float32", cfg["eeg"]["source_id"])
    channels = info.desc().append_child("channels")
    for values in synthetic_layout()["channels"]:
        channel = channels.append_child("channel")
        for key, value in values.items():
            channel.append_child_value(key, value)
    eeg = StreamOutlet(info)
    markers = outlet(cfg["lsl"]["markers"], "Markers", f"marker-{unique}")
    stop = threading.Event()

    def produce():
        rng = np.random.default_rng(42)
        next_timestamp = local_clock()
        while not stop.wait(0.0625):
            stamps = next_timestamp + np.arange(32) / 512
            next_timestamp += 32 / 512
            eeg.push_chunk(rng.normal(size=(32, 89)).astype(np.float32).tolist(), timestamp=stamps.tolist())

    worker = threading.Thread(target=produce, daemon=True)
    worker.start()
    try:
        with tempfile.TemporaryDirectory() as workdir:
            config_path = Path(workdir) / "config.json"
            config_path.write_text(json.dumps(cfg))
            output = Path(workdir) / "session"
            with (Path(workdir) / "receiver.log").open("w+") as log:
                command = [sys.executable, str(ROOT / "eeg_receiver.py"),
                           "--config", str(config_path), "--output", str(output)]
                if args.classifier:
                    command.extend(["--classifier", args.classifier])
                process = subprocess.Popen(command, stdout=log, stderr=log, cwd=ROOT)
                decision_inlet = None
                try:
                    status_inlet = inlet_by_name(cfg["lsl"]["status"], 10)
                    client = ResultClient(status_inlet, unique)
                    deadline = time.perf_counter() + 10
                    while time.perf_counter() < deadline:
                        send(markers, {"session": unique, "event": "hello"})
                        time.sleep(0.1)
                        if client.take("ready"):
                            break
                    else:
                        raise RuntimeError("Brak handshake LSL")
                    if args.classifier:
                        decision_inlet = inlet_by_name(cfg["lsl"]["results"], 10)
                        decision_client = ResultClient(decision_inlet, unique)
                    send(markers, {"session": unique, "event": "block_start", "block": "smoke", "mode": "free"})
                    time.sleep(0.4)
                    trials = sequence(cfg, new_rng(cfg))
                    if not args.classifier:
                        trials = list({trial["stimulus"]: trial for trial in trials}.values())
                    for trial in trials:
                        send(markers, {"session": unique, "event": "stimulus", "block": "smoke", **trial},
                             timestamp=local_clock() + 0.1)
                        time.sleep(0.02 if args.classifier else 0.2)
                    send(markers, {"session": unique, "event": "block_end", "block": "smoke"})
                    deadline = time.perf_counter() + 10
                    while time.perf_counter() < deadline:
                        result = client.take("block_complete", "smoke")
                        if result:
                            break
                        time.sleep(0.05)
                    else:
                        raise RuntimeError("Brak zakończenia bloku")
                    self_check = [Epoch.load(path) for path in sorted(output.rglob("*.npz"))]
                    assert len(self_check) == len(trials), result
                    assert {epoch.metadata["stimulus"] for epoch in self_check} == {trial["stimulus"] for trial in trials}
                    assert all(epoch.data.shape[1] == 89 for epoch in self_check)
                    assert all(epoch.metadata["valid_timing"] for epoch in self_check), [e.metadata["timing_problems"] for e in self_check]
                    if args.classifier:
                        deadline = time.perf_counter() + 5
                        decision = None
                        while time.perf_counter() < deadline and decision is None:
                            decision = decision_client.take("decision", "smoke")
                            time.sleep(0.01)
                        assert decision is not None, "Brak wyniku przez P300_Results"
                        assert decision["choice"] == "BRAK_DECYZJI", decision  # White noise, no inserted ERP.
                        assert decision["details"]["counts_accepted"] == {"TAK": 3, "NIE": 3}, decision
                        assert decision["details"]["baseline_epochs"] == 30, decision
                        print("p300-amp LSL OK: baseline z 30 bodźców, 3 TA + 3 NI, brak pozorowanej decyzji z szumu.")
                    print("LSL OK: prawdziwy proces odbiornika, 4 kategorie bodźców, 89 kanałów, zapis NPZ i odpowiedź do klienta.")
                    status_inlet.close_stream()
                except Exception:
                    log.flush()
                    log.seek(0)
                    print(log.read())
                    raise
                finally:
                    if decision_inlet is not None:
                        decision_inlet.close_stream()
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
    finally:
        stop.set()
        worker.join(timeout=2)


if __name__ == "__main__":
    main()
