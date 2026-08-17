"""
Media — Transkripsi link YouTube (video / stream yang sudah selesai / VOD).

Strategi dua jalur:
1. CEPAT  : ambil caption/subtitle yang SUDAH tersedia di YouTube
            (youtube-transcript-api) — tanpa download, selesai dalam detik.
2. LENGKAP: jika caption tidak ada → download audio (yt-dlp) → decode ke
            mono 16 kHz via PyAV → transkripsi faster-whisper (mesin STT
            lokal yang sudah dipakai aplikasi). Bekerja untuk SEMUA video,
            bahkan yang tanpa caption sama sekali.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Callable, Optional

import numpy as np

log = logging.getLogger(__name__)

_YOUTUBE_RE = re.compile(
    r"^https?://(www\.|m\.|music\.)?("
    r"youtube\.com/(watch\?v=|shorts/|live/|embed/)|"
    r"youtu\.be/)"
)

_MAX_AUDIO_SECONDS = 2 * 3600  # proteksi: maks 2 jam audio per video


def is_youtube_url(url: str) -> bool:
    """Validasi sederhana: URL harus domain youtube.com / youtu.be."""
    return bool(url and bool(_YOUTUBE_RE.match(url.strip())))


def _video_id(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|live/|embed/)([\w-]{11})", url)
    return m.group(1) if m else ""


def fetch_captions(url: str) -> Optional[str]:
    """Ambil subtitle YouTube (manual/auto-generated) tanpa download.

    Mengembalikan teks lengkap, atau None bila caption tidak tersedia /
    pustaka tidak terpasang / gagal (mis. video tanpa CC).
    """
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        log.info("youtube-transcript-api tidak terpasang; lewati jalur caption.")
        return None

    vid = _video_id(url)
    if not vid:
        return None
    try:
        api = YouTubeTranscriptApi()
        snippets = api.fetch(vid)  # API v1: objek Snippet ber-atribut .text
        parts = [s.text.strip() for s in snippets if getattr(s, "text", "")]
        text = " ".join(parts).strip()
        if not text:
            return None
        log.info("Caption tersedia untuk %s (%d kata).", vid, len(text.split()))
        return text
    except Exception as exc:
        log.info("Caption tidak tersedia untuk %s: %s", vid, exc)
        return None

def download_audio(url: str, out_dir: str) -> tuple[str, str]:
    """Download audio saja dari URL via yt-dlp.

    Returns (path_audio, judul_video).
    Tidak butuh ffmpeg: file m4a/webm hasil download bisa langsung
    didecode via PyAV.
    """
    import yt_dlp

    os.makedirs(out_dir, exist_ok=True)
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(out_dir, "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)

    title = str(info.get("title") or "").strip()
    vid = str(info.get("id") or "")
    # Lokasi file: coba prepare_filename lalu scan folder sebagai fallback
    # (ext asli kadang beda dari yang diminta tanpa ffmpeg).
    req = ydl.prepare_filename(info)
    candidates = [req] if os.path.isfile(req) else []
    if not candidates and vid:
        for fn in sorted(os.listdir(out_dir)):
            if fn.startswith(vid):
                candidates.append(os.path.join(out_dir, fn))
    if not candidates:
        raise RuntimeError("File audio tidak ditemukan setelah download.")
    return candidates[0], title


def decode_audio_16k(path: str) -> np.ndarray:
    """Decode file audio (m4a/webm/wav/mp3) → float32 mono 16 kHz via PyAV."""
    import av

    container = av.open(path)
    try:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise RuntimeError(f"Tidak ada stream audio di {path}")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        chunks: list[np.ndarray] = []
        for frame in container.decode(stream):
            for rframe in resampler.resample(frame):
                chunks.append(rframe.to_ndarray().reshape(-1))
        for rframe in resampler.resample(None):  # flush sisa buffer
            chunks.append(rframe.to_ndarray().reshape(-1))
        if not chunks:
            raise RuntimeError("Audio kosong (0 sampel).")
        pcm = np.concatenate(chunks)
    finally:
        container.close()

    audio = pcm.astype(np.float32) / 32768.0
    if audio.size == 0:
        raise RuntimeError("Audio kosong (0 sampel).")
    if len(audio) / 16000 > _MAX_AUDIO_SECONDS:
        audio = audio[: _MAX_AUDIO_SECONDS * 16000]
        log.warning("Audio dipotong ke %d detik.", _MAX_AUDIO_SECONDS)
    return audio


def transcribe_youtube(
    url: str,
    stt,
    work_dir: str,
    on_status: Optional[Callable[[str, str], None]] = None,
) -> dict:
    """Transkripsi video YouTube. Mengembalikan dict:
    {"judul": str, "isi": str, "metode": str}.

    `stt` = instance core.stt.engine.STTEngine (sudah ada di aplikasi).
    `on_status(stage, msg)` dipanggil untuk laporan progres di background.
    """
    result: dict = {"judul": "", "isi": "", "metode": ""}

    # ---- Jalur 1: caption (instan, tanpa download) ----
    if on_status:
        on_status("caption", "Mencari subtitle yang tersedia…")
    caption = fetch_captions(url)
    if caption:
        result["metode"] = "caption"
        result["isi"] = caption
        return result

    # ---- Jalur 2: download audio → transkripsi whisper lokal ----
    if on_status:
        on_status("download", "Caption tidak ada; mengunduh audio…")
    path, title = download_audio(url, work_dir)
    result["judul"] = title

    if on_status:
        on_status("decode", f"Memproses audio ({os.path.basename(path)})…")
    audio = decode_audio_16k(path)

    if on_status:
        detik = int(len(audio) / 16000)
        on_status("stt", f"Transkripsi {detik} detik audio dengan Whisper…")
    stt_res = stt.transcribe(audio, sample_rate=16000)

    result["metode"] = f"whisper ({stt_res.engine})"
    result["isi"] = (stt_res.text or "").strip()
    return result

