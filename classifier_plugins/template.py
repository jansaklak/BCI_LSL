"""Replace this module with your own decoder; this template makes no decisions.

Run: python3 eeg_receiver.py --classifier classifier_plugins.template:create_classifier
This is an integration boundary, not a P300 classifier.
"""


class ClassifierTemplate:
    def __init__(self, context):
        self.context = context
        # Load a persistent pretrained model here, once. No session training.

    def on_epoch(self, epoch):
        # epoch.eeg_uv                   -> samples × 64 (A1…B32), µV
        # epoch.time                     -> actual times relative to audio onset
        # epoch.data                     -> samples × 89, possibly filtered continuously
        # epoch.raw_data                 -> original samples, or None without filtering
        # epoch.raw_eeg_uv                -> original EEG in µV in both cases
        # epoch.metadata['kind']         -> standard / deviant
        # epoch.metadata['choice']       -> TAK / NIE (stimulus stream, NOT prediction)
        # epoch.metadata['instructed_target'] -> TAK / NIE / None; not ground truth attention
        # epoch.metadata['valid_timing'] -> completeness/gaps, not artifact quality
        # epoch.metadata['valid_for_analysis'] -> also excludes filter warmup
        # epoch.metadata['filters']      -> actual continuous-filter settings
        # Referencing, artifact checks and inference belong here.
        return None

    def on_block_end(self, block_id):
        # Aggregate repeated responses, then optionally return Decision('TAK').
        return None


def create_classifier(context):
    return ClassifierTemplate(context)
