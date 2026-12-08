"""Receive BioSemi EEG and export labeled raw windows for every stimulus."""
import argparse
from datetime import datetime
import json

from pylsl import local_clock

from p300.acquisition import Acquisition
from p300.common import ROOT, load_config
from p300.epochs import stream_layout
from p300.lsl_io import inlet_by_name, outlet, send


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config")
    parser.add_argument("--classifier", help="Opcjonalny plugin module:create_classifier; bez uczenia w odbiorniku")
    parser.add_argument("--output", help="Katalog zapisu sesji; domyślnie data/data-czas")
    args = parser.parse_args()
    cfg = load_config(args.config)
    timeout = cfg["lsl"]["resolve_timeout"]
    print(f"Czekam na EEG: {cfg['eeg']['name']} / {cfg['eeg']['source_id']}", flush=True)
    eeg = inlet_by_name(cfg["eeg"]["name"], timeout, eeg=True, source_id=cfg["eeg"]["source_id"])
    info = eeg.info(timeout=timeout)
    layout = stream_layout(info, cfg)
    from pathlib import Path
    directory = Path(args.output) if args.output else ROOT / "data" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    status_out = outlet(cfg["lsl"]["status"], "BCIStatus", "p300-acquisition-status")
    epochs_out = outlet(cfg["lsl"]["epochs"], "BCIEpochs", "p300-acquisition-epochs")
    results_out = outlet(cfg["lsl"]["results"], "BCIResults", "p300-classifier") if args.classifier else None

    def status(msg):
        send(status_out, msg)
        print(json.dumps(msg, ensure_ascii=False), flush=True)

    acquisition = Acquisition(cfg, layout, directory, status,
        lambda msg: send(epochs_out, msg),
        (lambda msg: send(results_out, msg)) if results_out else None, args.classifier)
    (directory / "eeg_stream.xml").write_text(info.as_xml(), encoding="utf-8")
    print(f"{len(layout['channels'])} kanałów; {layout['sample_rate']:g} Hz. Zapis: {directory}", flush=True)
    print("Uruchom psychopy_task.py. Czekam na znaczniki…", flush=True)
    markers = None
    next_resolve = 0.
    try:
        while True:
            samples, timestamps = eeg.pull_chunk(timeout=0.01, max_samples=1024)
            acquisition.eeg(samples, timestamps)
            now = local_clock()
            if markers is None and now >= next_resolve:
                try:
                    markers = inlet_by_name(cfg["lsl"]["markers"], timeout=0.2)
                except (RuntimeError, TimeoutError):
                    next_resolve = now + 1
            if markers is not None:
                for _ in range(512):
                    sample, timestamp = markers.pull_sample(timeout=0)
                    if sample is None:
                        break
                    try:
                        acquisition.event(json.loads(sample[0]), timestamp)
                    except (ValueError, KeyError, TypeError) as exc:
                        acquisition.status("error", message=str(exc))
            acquisition.tick(local_clock())
    except KeyboardInterrupt:
        print("\nKończę zapis oczekujących okien…", flush=True)
        acquisition.tick(local_clock() + 3600)
    finally:
        eeg.close_stream()
        if markers is not None:
            markers.close_stream()


if __name__ == "__main__":
    main()
