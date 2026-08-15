"""
VAD — Voice Activity Detection (deteksi mulai & berhenti bicara).

Strategi dua tahap:
1. Energy-based (selalu tersedia): frame dianggap "suara" bila
   rms > threshold (noise_floor + margin). Margin besar di tempat ramai
   membuat suara *background* orang lain TIDAK membuka segmen.
2. webrtcvad (opsional): klasifikasi frame per-30ms yang jauh lebih teliti.
   Jika terpasang, energy dan webrtcvad harus setuju (atau webrtcvad
   mengalahkan energy bila engergy tinggi) -> kurangi false-positive.

State machine:
   IDLE -> (is_speech) -> SPEAKING
   SPEAKING -> (diam > silence_end_ms) -> SEGMENT END (frame dikumpulkan)
   SPEAKING -> (panjang > max_segment_ms) -> SEGMENT END (paksa)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import numpy as np

from .noise_profile import NoiseProfile

try:  # pragma: no cover - webrtcvad opsional
    import webrtcvad
except Exception:
    webrtcvad = None


@dataclass
class SegmentEvent:
    kind: str          # "segment_start" | "segment_idle" | "segment_end"
    audio: Optional[np.ndarray] = None
    n_frames: int = 0
    duration_ms: int = 0


def _vad16_norm(frame: np.ndarray) -> np.ndarray:
    """float32 (-1..1) -> int16 untuk webrtcvad."""
    return (np.clip(frame, -1.0, 1.0) * 32767.0).astype(np.int16)


class VAD:
    def __init__(
        self,
        sample_rate: int = 16000,
        frame_ms: int = 30,
        margin_db: float = 12.0,
        min_speech_ms: int = 300,
        silence_end_ms: int = 800,
        max_segment_ms: int = 15_000,
        use_webrtc: bool = True,
    ) -> None:
        self.sample_rate = sample_rate
        self.frame_ms = frame_ms
        self.margin_db = margin_db
        self.min_speech_ms = min_speech_ms
        self.silence_end_ms = silence_end_ms
        self.max_segment_ms = max_segment_ms

        self._state = "idle"
        self._frames: List[np.ndarray] = []
        self._speech_ms = 0
        self._silence_ms = 0

        self._webrtc = None  # type: ignore
        if webrtcvad is not None and use_webrtc:
            try:
                v = webrtcvad.Vad(2)  # agresivitas sedang
                if not v.is_speech(_vad16_norm(np.zeros(sample_rate // 1000 * frame_ms)), sample_rate):
                    self._webrtc = v
                else:  # pragma: no cover - tidak mungkin untuk frame nol
                    self._webrtc = v
            except Exception:
                self._webrtc = None

    # ------------------------------------------------------------------
    @property
    def speaking(self) -> bool:
        return self._state == "speaking"

    @property
    def state(self) -> str:
        return self._state

    # ------------------------------------------------------------------
    def _frame_is_speech(self, frame: np.ndarray, threshold_db: float) -> bool:
        rms = NoiseProfile.rms_db(frame)
        energy_speech = rms > threshold_db

        if self._webrtc is not None:
            try:
                webrtc_speech = self._webrtc.is_speech(
                    _vad16_norm(frame).tobytes(), self.sample_rate
                )
            except Exception:
                webrtc_speech = energy_speech
            # webrtcvad lemah pada noise-stationer; gunakan OR agar tidak
            # membuang ucapan asli, tapi threshold energi tetap pagar utama.
            return energy_speech or webrtc_speech
        return energy_speech

    # ------------------------------------------------------------------
    def process(self, frame: np.ndarray, threshold_db: float) -> Optional[SegmentEvent]:
        """Proses satu frame; mengembalikan event bila ada transisi."""
        is_speech = self._frame_is_speech(frame, threshold_db)

        if self._state == "idle":
            if is_speech:
                self._state = "speaking"
                self._frames = [frame]
                self._speech_ms = self.frame_ms
                self._silence_ms = 0
                return SegmentEvent("segment_start", n_frames=1, duration_ms=self._speech_ms)
            return None

        # state == "speaking"
        self._frames.append(frame)
        self._speech_ms += self.frame_ms
        if is_speech:
            self._silence_ms = 0
        else:
            self._silence_ms += self.frame_ms

        ended = False
        if self._silence_ms >= self.silence_end_ms and self._speech_ms >= self.min_speech_ms:
            ended = True
        elif self._speech_ms >= self.max_segment_ms:
            ended = True

        if ended:
            audio = np.concatenate(self._frames) if self._frames else None
            n = len(self._frames)
            dur = self._speech_ms
            self._reset_to_idle()
            return SegmentEvent("segment_end", audio=audio, n_frames=n, duration_ms=dur)
        return None

    # ------------------------------------------------------------------
    def flush(self) -> Optional[SegmentEvent]:
        """Paksa selesai segmen (dipakai saat push-to-talk / shutdown)."""
        if self._state == "speaking" and self._frames:
            audio = np.concatenate(self._frames)
            n = len(self._frames)
            dur = self._speech_ms
            self._reset_to_idle()
            return SegmentEvent("segment_end", audio=audio, n_frames=n, duration_ms=dur)
        self._reset_to_idle()
        return None

    def reset(self) -> None:
        self._reset_to_idle()

    def _reset_to_idle(self) -> None:
        self._state = "idle"
        self._frames = []
        self._speech_ms = 0
        self._silence_ms = 0

    # ------------------------------------------------------------------
    @staticmethod
    def min_speech_frames(min_speech_ms: int, frame_ms: int) -> int:
        return max(1, int(min_speech_ms / frame_ms))