"""Unit test: NoiseProfile — estimasi noise floor & SNR adaptif."""

import unittest

import numpy as np

from core.audio.noise_profile import NoiseProfile


class TestNoiseProfile(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = NoiseProfile(
            profile_hist_seconds=1.0,   # jendela kecil agar cepat terisi
            frame_ms=10.0,
        )
        self.sr = 16000
        self.frame = np.zeros(160, dtype=np.float32)

    def test_quiet_environment_low_floor(self) -> None:
        # Masukkan banyak frame senyap (noise -60 dB)
        for _ in range(50):
            noise = np.random.randn(160).astype(np.float32) * 1e-3
            self.profile.update(noise)
        self.assertIsNotNone(self.profile.noise_floor_db)
        self.assertLess(self.profile.noise_floor_db, -50.0)

    def test_noisy_environment_high_floor(self) -> None:
        # Masukkan noise keras (-20 dB)
        for _ in range(50):
            noise = np.random.randn(160).astype(np.float32) * 0.1
            self.profile.update(noise)
        self.assertIsNotNone(self.profile.noise_floor_db)
        self.assertGreater(self.profile.noise_floor_db, -35.0)

    def test_snr_positive_for_loud_speech(self) -> None:
        for _ in range(30):
            self.profile.update(np.random.randn(160).astype(np.float32) * 0.01)
        loud = np.random.randn(160).astype(np.float32) * 0.5
        snr = self.profile.snr_db(loud)
        self.assertIsNotNone(snr)
        self.assertGreater(snr, 5.0)  # suara keras mendominasi noise

    def test_adaptive_threshold_follows_floor(self) -> None:
        for _ in range(30):
            self.profile.update(np.random.randn(160).astype(np.float32) * 0.1)
        base = self.profile.adaptive_threshold_db(12.0)
        self.assertAlmostEqual(base, self.profile.noise_floor_db + 12.0, places=4)

    def test_spectrum_ema_created(self) -> None:
        for _ in range(30):
            self.profile.update(np.random.randn(160).astype(np.float32) * 0.01)
        self.assertIsNotNone(self.profile.spectrum_ema)


if __name__ == "__main__":
    unittest.main()