"""
Capture layer — streaming mikrofon ke dalam queue thread-safe.

Menghasilkan frame numpy.float32 mono (range -1..1) secara terus-menerus.
Mendukung dua pola pakai:

1. Continuous listening  : controller menjalankan thread yang memanggil read()
2. Push-to-talk          : mikrofon di start/stop mengikuti tombol user

Jika modul `sounddevice` tidak tersedia / tidak ada device audio
(headless/CI), kelas ini melempar AudioUnavailableError saat start(),
sehingga aplikasi tetap bisa berjalan untuk mode teks-only.
"""

from __future__ import annotations

import logging
import queue as queue_mod
import threading

import numpy as np

log = logging.getLogger(__name__)


class AudioUnavailableError(RuntimeError):
    """Dilempar bila perangkat audio tidak dapat diakses."""


class MicrophoneStream:
    """Callback-based streaming mikrofon menuju internal thread-safe Queue."""

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        frame_ms: int = 30,
        device: object | None = None,
        max_buffered_seconds: float = 6.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.frame_ms = frame_ms
        self.device = device
        self.chunk = int(sample_rate * frame_ms / 1000)
        max_items = max(10, int(max_buffered_seconds / (frame_ms / 1000.0)))
        self._queue: "queue_mod.Queue[np.ndarray]" = queue_mod.Queue(maxsize=max_items)
        self._stream = None  # type: ignore
        self._running = False
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Callback sounddevice (dipanggil dari thread audio)
    # ------------------------------------------------------------------
    def _callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        if status:
            log.debug("status audio: %s", status)
        mono = indata[:, 0] if indata.ndim > 1 and indata.shape[1] > 1 else indata
        frame = np.array(mono, dtype=np.float32).reshape(-1)
        try:
            self._queue.put_nowait(frame)
        except queue_mod.Full:
            # Buang frame terlama supaya latency tetap rendah.
            try:
                self._queue.get_nowait()
            except queue_mod.Empty:
                pass
            try:
                self._queue.put_nowait(frame)
            except queue_mod.Full:
                pass

    # ------------------------------------------------------------------
    # Siklus hidup
    # ------------------------------------------------------------------
    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            try:
                import sounddevice as sd  # lazy import agar headless aman
            except ImportError as exc:  # pragma: no cover - hard to hit in tests
                raise AudioUnavailableError(
                    "sounddevice tidak terpasang. Jalankan: pip install sounddevice"
                ) from exc
            try:
                self._stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=self.channels,
                    dtype="float32",
                    blocksize=self.chunk,
                    device=self.device,
                    callback=self._callback,
                )
                self._stream.start()
            except Exception as exc:
                self._stream = None
                raise AudioUnavailableError(
                    f"Tidak dapat membuka mikrofon (device={self.device}): {exc}"
                ) from exc
            self._running = True
            log.info("Mikrofon aktif: %d Hz, %d ch, chunk=%d", self.sample_rate, self.channels, self.chunk)

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            try:
                if self._stream is not None:
                    self._stream.stop()
                    self._stream.close()
            finally:
                self._stream = None
                self._running = False
            log.info("Mikrofon dimatikan.")

    @property
    def running(self) -> bool:
        return self._running

    # ------------------------------------------------------------------
    # Konsumsi
    # ------------------------------------------------------------------
    def read(self, timeout: float = 1.0) -> np.ndarray | None:
        """Kembalikan frame berikutnya; None bila kosong/melebihi timeout."""
        try:
            return self._queue.get(timeout=timeout)
        except queue_mod.Empty:
            return None

    def drain(self) -> None:
        """Kosongkan seluruh buffer (mis. setelah push-to-talk lepas)."""
        while True:
            try:
                self._queue.get_nowait()
            except queue_mod.Empty:
                break