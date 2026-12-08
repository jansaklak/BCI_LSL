"""Read XDF metadata without installing pyxdf or loading EEG into memory."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET


def read_varint(handle):
    size = handle.read(1)
    if not size:
        return None
    size = size[0]
    if size not in (1, 4, 8):
        raise ValueError(f"Nieprawidłowy rozmiar liczby XDF: {size}")
    value = handle.read(size)
    if len(value) != size:
        raise ValueError("Niekompletny plik XDF.")
    return int.from_bytes(value, "little")


def inspect(path):
    streams = {}
    size = Path(path).stat().st_size
    with open(path, "rb") as handle:
        if handle.read(4) != b"XDF:":
            raise ValueError("To nie jest plik XDF.")
        while True:
            length = read_varint(handle)
            if length is None:
                break
            end = handle.tell() + length
            if end > size or length < 2:
                raise ValueError("Ucięty lub uszkodzony fragment XDF.")
            tag = int.from_bytes(handle.read(2), "little")
            if tag in (2, 6):
                stream_id = int.from_bytes(handle.read(4), "little")
                root = ET.fromstring(handle.read(end - handle.tell()).rstrip(b"\0"))
                if tag == 2:
                    channels = [{key: channel.findtext(key, "")
                                 for key in ("label", "type", "unit")}
                                for channel in root.findall("./desc/channels/channel")]
                    streams[stream_id] = {
                        key: root.findtext(key, "") for key in
                        ("name", "type", "source_id", "hostname", "nominal_srate", "channel_count")}
                    streams[stream_id].update(channels=channels,
                        reference_subtracted=root.findtext("./desc/reference/subtracted"),
                        reference_labels=[x.text for x in root.findall("./desc/reference/label")],
                        acquisition={x.tag: x.text for x in root.findall("./desc/acquisition/*")})
                elif stream_id in streams:
                    footer = {key: root.findtext(key) for key in
                              ("first_timestamp", "last_timestamp", "sample_count")}
                    streams[stream_id]["footer"] = footer
                    if footer["first_timestamp"] and footer["last_timestamp"]:
                        streams[stream_id]["duration_seconds"] = (
                            float(footer["last_timestamp"]) - float(footer["first_timestamp"]))
            handle.seek(end)
    return list(streams.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", help="Domyślnie pierwszy XDF w Recordings/")
    parser.add_argument("--json", action="store_true", help="Pełne metadane jako JSON")
    args = parser.parse_args()
    path = Path(args.path) if args.path else next(Path("Recordings").rglob("*.xdf"))
    streams = inspect(path)
    if args.json:
        print(json.dumps(streams, ensure_ascii=False, indent=2))
        return
    print(path)
    for stream in streams:
        print(f"\n{stream['name']} | {stream['type']} | source_id={stream['source_id']}")
        print(f"{stream['channel_count']} kanałów, {stream['nominal_srate']} Hz, "
              f"{stream.get('duration_seconds', 0):.2f} s")
        for i, channel in enumerate(stream["channels"]):
            print(f"{i:2}: {channel['label']:8} {channel['type']:8} {channel['unit']}")
        print("Referencja:", stream["reference_labels"],
              "odjęta:", stream["reference_subtracted"])


if __name__ == "__main__":
    main()
