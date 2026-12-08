"""Transport test double. Never use as an EEG classifier."""
from classifier_plugins.interface import Decision


class TestDecoder:
    def on_epoch(self, epoch):
        return None

    def on_block_end(self, block_id):
        return Decision("TAK", {"test_double": True})


def create_classifier(context):
    return TestDecoder()
