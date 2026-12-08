"""Minimal classifier boundary; no training or per-session calibration required."""
from dataclasses import dataclass, field
from typing import Optional, Protocol

from p300.epochs import Epoch


@dataclass
class Decision:
    choice: str  # TAK, NIE, BRAK_DECYZJI
    details: dict = field(default_factory=dict)


class Classifier(Protocol):
    def on_epoch(self, epoch: Epoch) -> Optional[Decision]: ...
    def on_block_end(self, block_id: str) -> Optional[Decision]: ...


# A plugin exports create_classifier(context: dict) -> Classifier.
# Called once, at receiver startup: load a previously trained model there.
# context contains config, layout and output_directory.
