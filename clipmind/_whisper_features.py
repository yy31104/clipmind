"""Bound FFT working memory for long faster-whisper inputs."""
from faster_whisper.feature_extractor import FeatureExtractor
import numpy as np


_FEATURE_BLOCK_FRAMES = 4096


class BoundedFeatureExtractor(FeatureExtractor):
    def __call__(self, waveform: np.ndarray, padding=160, chunk_length=None):
        frame_count = (waveform.size + padding) // self.hop_length
        if frame_count <= _FEATURE_BLOCK_FRAMES:
            return super().__call__(waveform, padding=padding, chunk_length=chunk_length)
        if chunk_length is not None:
            self.n_samples = chunk_length * self.sampling_rate
            self.nb_max_frames = self.n_samples // self.hop_length

        samples = waveform.astype(np.float32, copy=False)
        if padding:
            samples = np.pad(samples, (0, padding))
        # Reflect only the original endpoints. Adjacent blocks share samples
        # across their seam, so the Fourier windows keep the original clock.
        samples = np.pad(samples, self.n_fft // 2, mode="reflect")
        frame_count = (samples.size - self.n_fft) // self.hop_length
        window = np.hanning(self.n_fft + 1)[:-1].astype(np.float32)
        log_spec = np.empty((self.mel_filters.shape[0], frame_count), dtype=np.float32)
        for first in range(0, frame_count, _FEATURE_BLOCK_FRAMES):
            end = min(first + _FEATURE_BLOCK_FRAMES, frame_count)
            stop_sample = (end - 1) * self.hop_length + self.n_fft
            spectrum = self.stft(
                samples[first * self.hop_length:stop_sample], self.n_fft, self.hop_length,
                window=window, center=False, return_complex=True,
            ).astype(np.complex64)
            mel = self.mel_filters @ (np.abs(spectrum) ** 2)
            np.maximum(mel, 1e-10, out=mel)
            np.log10(mel, out=log_spec[:, first:end])

        # Whisper uses a single 80 dB floor across the entire spectrogram.
        np.maximum(log_spec, log_spec.max() - 8.0, out=log_spec)
        log_spec += 4.0
        log_spec /= 4.0
        return log_spec
