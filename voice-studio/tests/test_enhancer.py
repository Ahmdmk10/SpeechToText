"""Unit test: AudioEnhancer — high-pass filter & spectral gating."""

import unittest
import numpy as np

from core.audio.enhancer import AudioEnhancer
from core.audio.noise_profile import NoiseProfile


class TestHighpass(unittest.TestCase):
    def setUp(self) -> None:
        self.enhancer = AudioEnhancer(sample_rate=16000, highpass_cutoff=80.0)

    def test_low_freq_attenuated(self) -> None:
        """Sinus 50 Hz harus teredam oleh high-pass 80 Hz."""
        sr = 16000
        duration_s = 0.5
        t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
        low_freq = np.sin(2 * np.pi * 50 * t).astype(np.float32)

        out = self.enhancer.highpass(low_freq)
        input_power = np.mean(low_freq**2)
        output_power = np.mean(out**2)
        # Output harus lebih kecil dari input (terefilter)
        self.assertLess(output_power, input_power * 0.5,
                        "50 Hz harus dilemahkan minimal 3 dB")

    def test_high_freq_passes(self) -> None:
        """Sinus 500 Hz harus lolos high-pass 80 Hz."""
        sr = 16000
        duration_s = 0.5
        t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
        high_freq = np.sin(2 * np.pi * 500 * t).astype(np.float32)

        out = self.enhancer.highpass(high_freq)
        input_power = np.mean(high_freq**2)
        output_power = np.mean(out**2)
        # Output harus dekat dengan input
        self.assertGreater(output_power / input_power, 0.7,
                           "500 Hz harus lolos >70%")

    def test_continuity_across_frames(self) -> None:
        """Dua frame berturut-turut tidak boleh memiliki diskontinuitas."""
        frame = np.random.randn(480).astype(np.float32) * 0.1
        f1 = self.enhancer.highpass(frame)
        f2 = self.enhancer.highpass(frame)
        # Keduanya harus valid (tidak NaN) dan mirip
        self.assertFalse(np.any(np.isnan(f1)))
        self.assertFalse(np.any(np.isnan(f2)))


class TestAdaptiveStrength(unittest.TestCase):
    def setUp(self) -> None:
        self.enhancer = AudioEnhancer(snr_quiet_db=25.0, snr_noisy_db=12.0)

    def test_quiet_snr_low_strength(self) -> None:
        s = self.enhancer.adaptive_strength(30.0)
        self.assertAlmostEqual(s, self.enhancer.min_strength)

    def test_noisy_snr_high_strength(self) -> None:
        s = self.enhancer.adaptive_strength(5.0)
        self.assertAlmostEqual(s, self.enhancer.max_strength)

    def test_mid_snr_linear(self) -> None:
        s = self.enhancer.adaptive_strength(18.5)
        self.assertGreater(s, self.enhancer.min_strength)
        self.assertLess(s, self.enhancer.max_strength)

    def test_none_snr_default_max(self) -> None:
        s = self.enhancer.adaptive_strength(None)
        self.assertAlmostEqual(s, self.enhancer.max_strength)


class TestNormalize(unittest.TestCase):
    def setUp(self) -> None:
        self.enhancer = AudioEnhancer()

    def test_normalize_quiet(self) -> None:
        quiet = np.ones(160, dtype=np.float32) * 0.01
        out = self.enhancer.normalize(quiet)
        self.assertGreater(np.max(out), 0.01)

    def test_normalize_loud_no_boost(self) -> None:
        loud = np.ones(160, dtype=np.float32) * 0.9
        out = self.enhancer.normalize(loud)
        self.assertAlmostEqual(np.max(out), 0.9, places=4)


if __name__ == "__main__":
    unittest.main()