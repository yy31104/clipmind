import unittest
from unittest.mock import patch

import numpy as np

try:
    from clipmind import _whisper_features
except ModuleNotFoundError as exc:
    if exc.name != "faster_whisper":
        raise
    _whisper_features = None


@unittest.skipIf(_whisper_features is None, "faster-whisper is not installed")
class BoundedFeatureTests(unittest.TestCase):
    def test_global_floor_and_fft_windows_match_stock_across_blocks(self):
        rng = np.random.default_rng(29)
        quiet = rng.normal(0, 1e-6, size=1539)
        loud = rng.normal(0, 0.5, size=4095)
        waveform = np.concatenate([quiet, loud, quiet[:469]])

        for padding, chunk_length, mels in [(160, None, 80), (0, 10, 128), (317, 2, 128)]:
            with self.subTest(padding=padding, chunk_length=chunk_length, mels=mels):
                stock = _whisper_features.FeatureExtractor(feature_size=mels)
                bounded = _whisper_features.BoundedFeatureExtractor(feature_size=mels)
                with patch.object(_whisper_features, "_FEATURE_BLOCK_FRAMES", 11):
                    actual = bounded(waveform, padding=padding, chunk_length=chunk_length)
                expected = stock(waveform, padding=padding, chunk_length=chunk_length)
                self.assertEqual(actual.dtype, expected.dtype)
                self.assertEqual(bounded.nb_max_frames, stock.nb_max_frames)
                np.testing.assert_allclose(actual, expected, rtol=0, atol=2e-7)

    def test_portable_model_uses_bounded_extractor(self):
        from types import SimpleNamespace
        from clipmind import asr

        model = SimpleNamespace(feat_kwargs={"feature_size": 128, "chunk_length": 17})
        with patch("faster_whisper.WhisperModel", return_value=model) as build:
            self.assertIs(asr._new_faster_model("tiny"), model)
        build.assert_called_once_with("tiny", device="auto", compute_type="auto")
        self.assertIsInstance(model.feature_extractor, _whisper_features.BoundedFeatureExtractor)
        self.assertEqual(model.feature_extractor.mel_filters.shape[0], 128)
        self.assertEqual(model.feature_extractor.chunk_length, 17)
