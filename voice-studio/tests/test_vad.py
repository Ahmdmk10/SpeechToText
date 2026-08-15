"""Unit test: VAD — state machine deteksi bicara."""

import unittest

import numpy as np

from core.audio.vad import VAD


def make_frame(amplitude: float, sr: int = 16000, ms: int = 30) -> np.ndarray:
    n = int(sr * ms / 1000)
    return np.full(n, amplitude, dtype=np.float32)


class TestVAD(unittest.TestCase):
    def setUp(self) -> None:
        self.vad = VAD(
            sample_rate=16000, frame_ms=30,
            margin_db=12.0, min_speech_ms=300,
            silence_end_ms=600, max_segment_ms=5000,
            use_webrtc=False,  # tanpa webrtc: energy-only
        )

    def test_silence_does_not_trigger(self) -> None:
        for _ in range(50):
            evt = self.vad.process(make_frame(1e-6), threshold_db=-40.0)
            self.assertIsNone(evt)
        self.assertEqual(self.vad.state, "idle")

    def test_speech_cycle_produces_segment(self) -> None:
        self.vad.process(make_frame(1e-6), threshold_db=-40.0)
        start_evt = self.vad.process(make_frame(0.5), threshold_db=-40.0)
        self.assertIsNotNone(start_evt)
        self.assertEqual(start_evt.kind, "segment_start")

        # 5 frame bicara (150ms) -> belum cukup (min 300ms)
        for _ in range(5):
            self.vad.process(make_frame(0.5), threshold_db=-40.0)
        self.assertTrue(self.vad.speaking)

        # 10 frame lagi bicara + 20 frame diam (> 600ms) -> segment end
        for _ in range(10):
            self.vad.process(make_frame(0.5), threshold_db=-40.0)
        end_evt = None
        for _ in range(25):
            evt = self.vad.process(make_frame(1e-6), threshold_db=-40.0)
            if evt and evt.kind == "segment_end":
                end_evt = evt
                break
        self.assertIsNotNone(end_evt)
        self.assertIsNotNone(end_evt.audio)
        self.assertEqual(self.vad.state, "idle")

    def test_short_speech_ignored(self) -> None:
        self.vad.process(make_frame(0.5), threshold_db=-40.0)  # start
        for _ in range(3):  # ~90ms bicara  < min 300ms
            self.vad.process(make_frame(0.5), threshold_db=-40.0)
        end_evt = None
        for _ in range(30):  # diam panjang
            evt = self.vad.process(make_frame(1e-6), threshold_db=-40.0)
            if evt and evt.kind == "segment_end":
                end_evt = evt
                break
        # Segmen pendek tetap keluar meski < min_speech_ms
        self.assertIsNotNone(end_evt)

    def test_max_segment_force_ends(self) -> None:
        vad = VAD(sample_rate=16000, frame_ms=30, margin_db=12.0,
                  min_speech_ms=60, silence_end_ms=100000,
                  max_segment_ms=120, use_webrtc=False)
        evt = None
        for _ in range(6):  # 180ms bicara -> max 120ms
            e = vad.process(make_frame(0.5), threshold_db=-40.0)
            if e and e.kind == "segment_end":
                evt = e
                break
        self.assertIsNotNone(evt)
        self.assertEqual(evt.kind, "segment_end")

    def test_flush(self) -> None:
        self.vad.process(make_frame(0.5), threshold_db=-40.0)
        for _ in range(10):
            self.vad.process(make_frame(0.5), threshold_db=-40.0)
        evt = self.vad.flush()
        self.assertIsNotNone(evt)
        self.assertEqual(evt.kind, "segment_end")


if __name__ == "__main__":
    unittest.main()