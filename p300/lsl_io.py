"""LSL helpers. Every inlet uses clocksync exactly once, never wall time."""
import json

from pylsl import (StreamInfo, StreamInlet, StreamOutlet, cf_string,
                   local_clock, proc_clocksync, resolve_byprop)


def outlet(name, stream_type, source_id):
    info = StreamInfo(name, stream_type, 1, 0, cf_string, source_id)
    info.desc().append_child_value("protocol", "p300-json-v1")
    return StreamOutlet(info)


def inlet_by_name(name, timeout=30, eeg=False, source_id=None):
    matches = resolve_byprop("name", name, minimum=1, timeout=timeout)
    if source_id:
        matches = [s for s in matches if s.source_id() == source_id]
    if len(matches) != 1:
        raise RuntimeError(f"LSL {name!r}: znaleziono {len(matches)} strumieni. "
                           "Sprawdź nazwę i wyłącz duplikaty.")
    flags = proc_clocksync
    inlet = StreamInlet(matches[0], max_buflen=120, processing_flags=flags)
    # Discovery can be brief; initial clock-offset estimation needs more time.
    # A 0.2 s discovery timeout must not repeatedly cancel that estimation.
    try:
        inlet.open_stream(timeout=max(timeout, 5.))
        inlet.time_correction(timeout=max(timeout, 5.))
    except Exception:
        inlet.close_stream()
        raise
    return inlet


class ResultClient:
    def __init__(self, inlet, session):
        self.inlet, self.session, self.messages = inlet, session, []

    def poll(self):
        while True:
            sample, _ = self.inlet.pull_sample(timeout=0)
            if sample is None:
                return
            try:
                msg = json.loads(sample[0])
            except (ValueError, IndexError):
                continue
            if msg.get("session") == self.session:
                self.messages.append(msg)

    def take(self, event, block=None):
        self.poll()
        for i, msg in enumerate(self.messages):
            if msg.get("event") == "error":
                raise RuntimeError(self.messages.pop(i).get("message", "Błąd klasyfikatora"))
            if msg.get("event") == event and (block is None or msg.get("block") == block):
                return self.messages.pop(i)
        return None


def send(out, message, timestamp=None):
    from .common import encode
    out.push_sample([encode(message)], timestamp=local_clock() if timestamp is None else timestamp)
