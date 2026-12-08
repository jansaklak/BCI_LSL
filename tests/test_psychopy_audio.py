"""Verify old/new PTB constructor contracts without opening an audio device."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from p300.psychopy_audio import create_ptb_sounds


class LegacySound:
    # No 'speaker' keyword: reproduces the older PsychoPy API.
    def __init__(self, value, sampleRate, stereo, volume, hamming, autoLog):
        self.value = value
        self.sampleRate = sampleRate
        self.stereo = stereo
        self.volume = volume

    def stop(self):
        pass


class ModernSound(LegacySound):
    def __init__(self, value, sampleRate, stereo, volume, hamming, autoLog, speaker):
        super().__init__(value, sampleRate, stereo, volume, hamming, autoLog)
        self.speaker = speaker


class PsychoPyAudioTests(unittest.TestCase):
    def setUp(self):
        self.arrays = {"TAK_standard": np.ones((100, 2)), "NIE_deviant": np.zeros((100, 2))}
        self.task = {"sample_rate": 48000, "volume": 0.35}

    def test_legacy_backend_does_not_require_speaker_module_or_keyword(self):
        def load(name):
            if name == "psychopy.sound.backend_ptb":
                return SimpleNamespace(SoundPTB=LegacySound)
            raise ModuleNotFoundError("missing speaker", name="psychopy.hardware.speaker")
        with patch("p300.psychopy_audio.importlib.import_module", side_effect=load):
            sounds = create_ptb_sounds(self.arrays, self.task)
        self.assertEqual(set(sounds), set(self.arrays))
        for name, sound in sounds.items():
            self.assertIs(sound.value, self.arrays[name])
            self.assertEqual(sound.sampleRate, 48000)
            self.assertTrue(sound.stereo)

    def test_modern_backend_shares_one_stereo_speaker(self):
        speaker = SimpleNamespace(channels=2)
        factory = Mock(return_value=speaker)
        modules = {"psychopy.sound.backend_ptb": SimpleNamespace(SoundPTB=ModernSound),
                   "psychopy.hardware.speaker": SimpleNamespace(SpeakerDevice=factory)}
        with patch("p300.psychopy_audio.importlib.import_module", side_effect=modules.__getitem__):
            sounds = create_ptb_sounds(self.arrays, self.task)
        factory.assert_called_once_with(latencyClass=3)
        self.assertTrue(all(sound.speaker is speaker for sound in sounds.values()))

    def test_missing_dependency_is_not_treated_as_legacy_api(self):
        def load(name):
            if name == "psychopy.sound.backend_ptb":
                return SimpleNamespace(SoundPTB=ModernSound)
            raise ModuleNotFoundError("missing dependency", name="psychtoolbox")
        with patch("p300.psychopy_audio.importlib.import_module", side_effect=load):
            with self.assertRaises(ModuleNotFoundError) as error:
                create_ptb_sounds(self.arrays, self.task)
        self.assertEqual(error.exception.name, "psychtoolbox")

    def test_mono_output_is_rejected(self):
        modules = {"psychopy.sound.backend_ptb": SimpleNamespace(SoundPTB=ModernSound),
                   "psychopy.hardware.speaker": SimpleNamespace(
                       SpeakerDevice=lambda **kwargs: SimpleNamespace(channels=1))}
        with patch("p300.psychopy_audio.importlib.import_module", side_effect=modules.__getitem__):
            with self.assertRaisesRegex(RuntimeError, "stereo"):
                create_ptb_sounds(self.arrays, self.task)


if __name__ == "__main__":
    unittest.main()
