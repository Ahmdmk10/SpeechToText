"""
NoiseProfile — memantau tingkat kebisingan lingkungan secara berkelanjutan.

Prinsip:
- Kita tidak bisa tahu "kapan user diam" tanpa bentuk deteksi. Solusinya:
  simpan histogram RMS beberapa detik terakhir.
- `noise_floor_db` = persentil rendah histogram  => level suara ruangan.
- `speech_level_db` = persentil tinggi histogram  => perkiraan level bicara.
- SNR = rms sekarang - noise_floor. SNR rendah => tempat ramai.

Selain itu modul ini memelihara estimasi *spektrum* noise (EMA dari frame
berenergi rendah) yang dipakai spectral gating saat segmen selesai.
"""

from __future__ import annotations

from collections import deque

import numpy as np


class NoiseProfile:
    def __init__(
        self,
        profile_hist_seconds: float = 10.0,
        frame_ms: float = 30.0,
        floor_percentile: float = 20.0,
        speech_percentile: float = 90.0,
    ) -> None:
        self._window_size = max(4, int(profile_hist_seconds * 1000.0 / frame_ms))
        self._floor_percentile = floor_percentile
        self._speech_percentile = speech_percentile
        self._rms_db_history: "deque[float]" = deque(maxlen=self._window_size)
        self.noise_floor_db: float | None = None
        self.speech_level_db: float = -70.0
        self.spectrum_ema: np.ndarray | None = None
        self._eps = 1e-10
        self._frame_count = 0

    # ------------------------------------------------------------------
    @staticmethod
    def rms_db(frame: np.ndarray) -> float:
        return float(20.0 * np.log10(np.sqrt(np.mean(frame**2)) + 1e-10))

    # ------------------------------------------------------------------
    def update(self, frame: np.ndarray) -> None:
        """Update histogram & estimasi spektrum noise dari satu frame."""
        rms = self.rms_db(frame)
        self._rms_db_history.append(rms)
        self._frame_count += 1

        if len(self._rms_db_history) >= 5:
            arr = np.asarray(self._rms_db_history)
            self.noise_floor_db = float(np.percentile(arr, self._floor_percentile))
            self.speech_level_db = float(np.percentile(arr, self._speech_percentile))

        # Update spektrum noise hanya utk frame berenergi rendah (kemungkinan
        # besar berisi noise bukan suara). Gunakan here sebagai noise-floor.
        floor = self.noise_floor_db
        if floor is not None and rms < floor + 3.0:
            windowed = frame * np.hanning(len(frame))
            spec = np.abs(np.fft.rfft(windowed)) + 1e-10
            if self.spectrum_ema is None:
                self.spectrum_ema = spec
            else:
                # pastikan panjang sama (bisa beda 1 pada rfft ganjil)
                n = min(len(self.spectrum_ema), len(spec))
                self.spectrum_ema = np.resize(self.spectrum_ema, len(spec))
                self.spectrum_ema[:n] = 0.99 * self.spectrum_ema[:n] + 0.01 * spec[:n]

    # ------------------------------------------------------------------
    @property
    def ready(self) -> bool:
        return self.noise_floor_db is not None

    def snr_db(self, frame: np.ndarray) -> float | None:
        if self.noise_floor_db is None:
            return None
        return self.rms_db(frame) - self.noise_floor_db

    def adaptive_threshold_db(self, margin_db: float = 12.0) -> float:
        """Threshold VAD = noise floor + margin (dB)."""
        if self.noise_floor_db is None:
            return -50.0  # belum siap -> sangat sensitif (= aktif semua)
        return self.noise_floor_db + margin_db

    def reset(self) -> None:
        self._rms_db_history.clear()
        self.noise_floor_db = None
        self.speech_level_db = -70.0
        self.spectrum_ema = None
        self._frame_count = 0