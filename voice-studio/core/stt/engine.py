"""
STTEngine — speech-to-text dengan strategi ganda & engine yang bisa dibalik:

- primary = "google"  (default): Google Speech API dulu (akurat utk id-ID,
  butuh internet). Kalau offline/gagal -> faster-whisper sebagai cadangan.
- primary = "whisper": faster-whisper offline dulu; Google dipanggil bila
  Whisper ragu (avg_logprob di bawah threshold) ATAU Whisper gagal.

Pemanggilan Whisper/Google bisa lambat; controller wajib memanggil
transcribe() dari worker/executor, bukan dari thread UI.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import wave
from dataclasses import dataclass

import numpy as np

log = logging.getLogger(__name__)


@dataclass
class STTResult:
    text: str
    confidence: float          # 0..1 (~avg_logprob dinormalisasi)
    engine: str                # "whisper" | "google" | "empty"
    language: str = "id"
    duration_ms: int = 0


def _confidence_from_logprob(avg_logprob: float) -> float:
    """avg_logprob whisper ~ -0.0..-2.5. Dinormalisasi ke 0..1."""
    return float(np.clip(-avg_logprob, 0.0, 1.0))


def has_internet(host: str = "8.8.8.8", timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, 53), timeout=timeout):
            return True
    except OSError:
        return False


class STTEngine:
    def __init__(self, config: dict, lazy: bool = True) -> None:
        stt_cfg = config.get("stt", {})
        self.primary = str(stt_cfg.get("primary", "google")).strip().lower()
        self.fallback = str(stt_cfg.get("fallback", "whisper")).strip().lower()
        self.whisper_model_name = stt_cfg.get("whisper_model", "small")
        self.whisper_device = stt_cfg.get("whisper_device", "auto")
        self.whisper_threads = int(stt_cfg.get("whisper_threads", 4))
        self.beam_size = int(stt_cfg.get("whisper_beam_size", 5))
        self.whisper_vad_filter = bool(stt_cfg.get("whisper_vad_filter", True))
        self.initial_prompt = stt_cfg.get("initial_prompt", "") or None
        self.confidence_threshold = float(stt_cfg.get("confidence_threshold", 0.60))
        self.google_lang = stt_cfg.get("google_language", "id-ID")
        self.language = stt_cfg.get("language", "id")

        self._whisper = None  # type: ignore[assignment]
        self._recognizer = None  # type: ignore[assignment]
        self._load_lock = threading.Lock()
        if not lazy:
            self._ensure_primary()
# ------------------------------------------------------------------
    def _ensure_primary(self) -> None:
        """Load faster-whisper sekali (unduh model dari HF cache saat pertama)."""
        with self._load_lock:
            if self._whisper is not None:
                return
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                log.error("faster-whisper tidak terpasang: %s", exc)
                return
            try:
                self._whisper = WhisperModel(
                    self.whisper_model_name,
                    device=self.whisper_device,
                    compute_type="auto",
                    cpu_threads=self.whisper_threads,
                )
                log.info("Whisper '%s' siap.", self.whisper_model_name)
            except Exception as exc:
                self._whisper = None
                log.error("Gagal memuat model Whisper '%s': %s", self.whisper_model_name, exc)

    @property
    def whisper_ready(self) -> bool:
        return self._whisper is not None

    # ------------------------------------------------------------------
    def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        allow_fallback: bool = True,
    ) -> STTResult:
        """Transkripsi satu segmen audio float32. Return hasil terbaik.

        Urutan engine mengikuti config `stt.primary` / `stt.fallback`:
        - google -> whisper : Google dulu (akurat id-ID); Whisper bila offline.
        - whisper -> google : Whisper dulu; Google bila ragu/gagal.
        """
        if audio is None or len(audio) == 0:
            return STTResult(text="", confidence=0.0, engine="empty")
        if audio.ndim > 1:
            audio = audio[:, 0]

        if self.primary == "google":
            google = self._transcribe_google(audio, sample_rate)
            if google.text:
                return google
            # Google offline / tidak mengenali -> cadangan Whisper
            whisper = self._transcribe_whisper(audio, sample_rate)
            if whisper.text:
                log.info("Google kosong -> pakai Whisper (conf=%.2f)", whisper.confidence)
                return whisper
            return google or whisper

        # ---- mode whisper primary (default lama) ----
        primary = self._transcribe_whisper(audio, sample_rate)

        if primary.text and primary.confidence >= self.confidence_threshold:
            return primary

        # ---- Whisper ragu / gagal: coba Google sebagai fallback ----
        if allow_fallback and self.fallback == "google":
            fallback = self._transcribe_google(audio, sample_rate)
            if primary.text and fallback.text:
                better = primary if primary.confidence >= fallback.confidence else fallback
                log.info("Whisper ragu (%.2f) -> pilih %s", primary.confidence, better.engine)
                return better
            if fallback.text:
                return fallback

        return primary

    # ------------------------------------------------------------------
    # Faster-whisper (offline, primer)
    # ------------------------------------------------------------------
    def _transcribe_whisper(self, audio: np.ndarray, sample_rate: int) -> STTResult:
        self._ensure_primary()
        stt = self._whisper
        if stt is None:
            return STTResult(text="", confidence=0.0, engine="whisper")
        try:
            segments, _info = stt.transcribe(
                audio,
                language=self.language,
                beam_size=self.beam_size,
                condition_on_previous_text=False,
                vad_filter=self.whisper_vad_filter,
                initial_prompt=self.initial_prompt,
            )
            texts: list[str] = []
            logprobs: list[float] = []
            for seg in segments:
                texts.append(seg.text.strip())
                logprobs.append(float(seg.avg_logprob))
            if not texts:
                return STTResult(text="", confidence=0.0, engine="whisper")
            raw = " ".join(texts).strip()
            conf = _confidence_from_logprob(float(np.mean(logprobs))) if logprobs else 0.0
            return STTResult(text=raw, confidence=conf, engine="whisper")
        except Exception as exc:
            log.warning("Whisper gagal: %s", exc)
            return STTResult(text="", confidence=0.0, engine="whisper")

    # ------------------------------------------------------------------
    # Google Speech Recognition (online, fallback)
    # ------------------------------------------------------------------
    def _transcribe_google(self, audio: np.ndarray, sample_rate: int) -> STTResult:
        if not has_internet():
            log.info("Fallback Google dilewati: tanpa internet.")
            return STTResult(text="", confidence=0.0, engine="google")
        try:
            import speech_recognition as sr  # lazy
        except ImportError:
            return STTResult(text="", confidence=0.0, engine="google")

        if self._recognizer is None:
            self._recognizer = sr.Recognizer()
        try:
            pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
            sr_audio = sr.AudioData(pcm.tobytes(), sample_rate, sample_width=2)
            text = self._recognizer.recognize_google(sr_audio, language=self.google_lang)
            return STTResult(text=text.strip(), confidence=0.7, engine="google")
        except sr.RequestError:
            return STTResult(text="", confidence=0.0, engine="google")
        except sr.UnknownValueError:
            return STTResult(text="", confidence=0.0, engine="google")
        except Exception as exc:
            log.warning("Google gagal: %s", exc)
            return STTResult(text="", confidence=0.0, engine="google")

    # ------------------------------------------------------------------
    # Utilitas
    # ------------------------------------------------------------------
    @staticmethod
    def save_wav(audio: np.ndarray, path: str, sample_rate: int = 16000) -> str:
        """Simpan segmen ke WAV (untuk debugging / pending)."""
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
        with wave.open(path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm.tobytes())
        return path