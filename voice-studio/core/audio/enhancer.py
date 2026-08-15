"""
Enhancer — pipeline peningkatan kualitas audio (noise reduction).

Dua tahap:

1. **High-pass filter** (per-frame, murah) — membuang dengung frekuensi
   rendah (getaran, AC, tumble dryer). Menggunakan butterworth SOS + state
   `zi` agar kontinu antar-frame.

2. **Spectral gating** (per-segmen, mahal) — diaplikasikan hanya ketika
   segmen bicara SELESAI, dengan spektrum noise dari NoiseProfile sebagai
   referensi. Kekuatan filter *adaptif* terhadap SNR:
       SNR >= quiet   -> kekuatan minimum (8%)
       SNR <= noisy   -> kekuatan maksimum (85%)
   Linear di antaranya.

3. **Adaptive strength** — kunci dari "fokus di tempat ramai".
"""

from __future__ import annotations

import numpy as np
from scipy import signal as sig

from .noise_profile import NoiseProfile

try:  # noisereduce opsional agar tes ringan tetap jalan
    import noisereduce as nr
except Exception:  # pragma: no cover
    nr = None


class AudioEnhancer:
    def __init__(
        self,
        sample_rate: int = 16000,
        highpass_cutoff: float = 80.0,
        min_gate_strength: float = 0.08,
        max_gate_strength: float = 0.85,
        snr_quiet_db: float = 25.0,
        snr_noisy_db: float = 12.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.min_strength = min_gate_strength
        self.max_strength = max_gate_strength
        self.snr_quiet_db = snr_quiet_db
        self.snr_noisy_db = snr_noisy_db

        nyq = sample_rate / 2.0
        self._sos = sig.butter(4, highpass_cutoff / nyq, btype="high", output="sos")
        self._zi = None  # state filter lintas frame; dibuat saat frame pertama

    # ------------------------------------------------------------------
    def highpass(self, frame: np.ndarray) -> np.ndarray:
        """Terapkan high-pass pada satu frame, mempertahankan kontinuitas.

        Untuk input 1D berapa pun panjangnya, state `zi` selalu
        berbentuk (n_sections, 2) — menyimpan 2 sampel sejarah per seksi.
        """
        n_sections = self._sos.shape[0]
        if self._zi is None or self._zi.shape != (n_sections, 2):
            self._zi = np.zeros((n_sections, 2), dtype=np.float64)
        out, self._zi = sig.sosfilt(self._sos, frame, zi=self._zi)
        return np.asarray(out, dtype=np.float32)

    # ------------------------------------------------------------------
    def adaptive_strength(self, snr_db: float | None) -> float:
        """Interpolasi kekuatan spectral gate berdasarkan SNR."""
        if snr_db is None:
            return self.max_strength  # belum tahu -> anggap ramai, dulu
        if snr_db >= self.snr_quiet_db:
            return float(self.min_strength)
        if snr_db <= self.snr_noisy_db:
            return float(self.max_strength)
        t = (self.snr_quiet_db - snr_db) / (self.snr_quiet_db - self.snr_noisy_db)
        return float(self.min_strength + t * (self.max_strength - self.min_strength))

    # ------------------------------------------------------------------
    def spectral_gate(
        self,
        segment: np.ndarray,
        profile: NoiseProfile | None = None,
        strength: float | None = None,
        snr_db: float | None = None,
    ) -> np.ndarray:
        """
        Spectral gating menggunakan noisereduce.

        - `profile`  : sumber spektrum noise. Jika None, noisereduce memakai
                       estimasi stationary internal dari segmen itu sendiri.
        - `strength` : kekuatan (0..1). Default: adaptif dari `snr_db`.
        """
        if nr is None:  # pragma: no cover
            return segment
        if strength is None:
            strength = self.adaptive_strength(snr_db)

        y_noise = None
        if profile is not None and profile.spectrum_ema is not None:
            # Rekonstruksi sinyal noise sintetis dari spektrum EMA agar
            # noisereduce mendapat referensi noise yang akurat.
            noise_spectrum = np.asarray(profile.spectrum_ema, dtype=np.float64)
            y_noise = np.fft.irfft(noise_spectrum, n=len(segment))
            y_noise = y_noise / (np.sqrt(np.mean(y_noise**2)) + 1e-10)
            y_noise = y_noise * 10 ** (profile.noise_floor_db / 20.0) if profile.noise_floor_db else y_noise

        try:
            clean = nr.reduce_noise(
                y=segment,
                y_noise=y_noise,
                sr=self.sample_rate,
                stationary=True,
                prop_decrease=strength,
            )
            return np.asarray(clean, dtype=np.float32)
        except Exception:  # noisereduce bisa sensitif ke panjang ganjil
            return segment

    # ------------------------------------------------------------------
    def normalize(self, segment: np.ndarray, target_peak: float = 0.9) -> np.ndarray:
        """Normalisasi puncak ringan agar STT mendapat level suara konsisten."""
        peak = float(np.max(np.abs(segment)))
        if peak < 1e-4:
            return segment
        gain = min(target_peak / peak, 4.0)  # batasi boost agar noise tidak meledak
        return np.asarray(segment * gain, dtype=np.float32)


class PipelineMetrics:
    """Metrik real-time untuk ditampilkan di UI (VU meter & indikator ramai)."""

    __slots__ = ("rms_db", "snr_db", "strength", "noise_floor_db")

    def __init__(self, rms_db=0.0, snr_db=None, strength=0.0, noise_floor_db=None):
        self.rms_db = rms_db
        self.snr_db = snr_db
        self.strength = strength
        self.noise_floor_db = noise_floor_db