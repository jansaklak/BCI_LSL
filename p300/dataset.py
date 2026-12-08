"""Read a portable exported session, with exact metadata filters."""
import json
from pathlib import Path

from .epochs import Epoch


def iter_metadata(session_directory, **filters):
    with (Path(session_directory) / "epochs.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            item = json.loads(line)
            if all(item.get(key) == value for key, value in filters.items()):
                yield item


def iter_epochs(session_directory, **filters):
    root = Path(session_directory)
    for metadata in iter_metadata(root, **filters):
        yield Epoch.load(root / metadata["relative_path"])
