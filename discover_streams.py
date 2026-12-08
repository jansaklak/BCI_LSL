"""List live LSL streams and channel labels without recording EEG."""
from pylsl import StreamInlet, resolve_streams
import xml.etree.ElementTree as ET


def main():
    streams = resolve_streams(wait_time=4)
    if not streams:
        print("Brak strumieni LSL. Sprawdź BioSemi-App, sieć i uprawnienia sieci lokalnej.")
    for info in streams:
        print(f"\nname={info.name()!r}, source_id={info.source_id()!r}, type={info.type()}, "
              f"channels={info.channel_count()}, fs={info.nominal_srate():g}")
        inlet = StreamInlet(info)
        root = ET.fromstring(inlet.info(timeout=5).as_xml())
        for i, channel in enumerate(root.findall("./desc/channels/channel")):
            print(i, *(channel.findtext(key, "") for key in ("label", "type", "unit")))
        inlet.close_stream()


if __name__ == "__main__":
    main()
