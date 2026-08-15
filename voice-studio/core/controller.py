"""
Controller — otak aplikasi yang mengorkestrasi seluruh pipeline.

Thread audio:  mic → highpass → noise_profile → VAD → segment
Thread STT:    segment → STT engine (whisper ± Google)
Thread NLP:    transkrip → intent → parsed result
UI thread:     menerima event, menampilkan & menyimpan

Komunikasi antar thread via event queue.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import date
from enum import Enum, auto
from queue import Queue
from typing import Any, Callable, Optional

import yaml

from core.audio.capture import MicrophoneStream, AudioUnavailableError
from core.audio.enhancer import AudioEnhancer, PipelineMetrics
from core.audio.noise_profile import NoiseProfile
from core.audio.vad import VAD, SegmentEvent
from core.nlp.date_parser import parse_schedule, parse_note, ParseResult
from core.nlp.intents import detect_intent, detect_confirmation, IntentResult
from core.storage.database import Database
from core.stt.engine import STTEngine, STTResult

log = logging.getLogger(__name__)


class EventType(Enum):
    AUDIO_METRICS = auto()
    SPEECH_START = auto()
    SPEECH_END = auto()
    TRANSCRIPT = auto()
    CONFIRMATION = auto()
    ERROR = auto()
    STATUS = auto()
    SHUTDOWN = auto()


@dataclass
class Event:
    type: EventType
    data: Any = None
    meta: dict[str, Any] = field(default_factory=dict)


class Controller:
    """Orkestrasi pipeline audio → STT → NLP → DB → UI."""

    def __init__(
        self,
        config_path: str = "config.yaml",
        db_path: Optional[str] = None,
    ) -> None:
        self.config: dict = self._load_config(config_path)
        self.db = Database(db_path or self.config.get("storage", {}).get("db_path"))
        self.stt = STTEngine(self.config)
        noise_cfg = self.config["noise"]
        self.enhancer = AudioEnhancer(
            sample_rate=self.config["audio"]["sample_rate"],
            highpass_cutoff=noise_cfg.get("highpass_cutoff", 80.0),
            min_gate_strength=noise_cfg.get("min_gate_strength", 0.08),
            max_gate_strength=noise_cfg.get("max_gate_strength", 0.85),
            snr_quiet_db=noise_cfg.get("snr_quiet_db", noise_cfg.get("snr_quiet", 25.0)),
            snr_noisy_db=noise_cfg.get("snr_noisy_db", noise_cfg.get("snr_noisy", 12.0)),
        )
        self.noise_profile = NoiseProfile(
            profile_hist_seconds=self.config["noise"]["profile_hist_seconds"],
            frame_ms=self.config["audio"]["frame_ms"],
            floor_percentile=self.config["noise"]["noise_floor_percentile"],
        )
        self.vad = VAD(
            sample_rate=self.config["audio"]["sample_rate"],
            frame_ms=self.config["audio"]["frame_ms"],
            margin_db=self.config["vad"]["margin_db"],
            min_speech_ms=self.config["vad"]["min_speech_ms"],
            silence_end_ms=self.config["vad"]["silence_end_ms"],
            max_segment_ms=self.config["vad"]["max_segment_ms"],
        )
        self.focus_mode: bool = False
        self.push_to_talk: bool = False
        self.is_listening: bool = False
        self._event_queue: Queue[Event] = Queue()
        self._on_event: Optional[Callable[[Event], None]] = None
        self._audio_thread: Optional[threading.Thread] = None
        self._stt_thread: Optional[threading.Thread] = None
        self._running = threading.Event()
        self._mic: Optional[MicrophoneStream] = None

    @staticmethod
    def _load_config(path: str) -> dict:
        with open(path) as f:
            return dict(yaml.safe_load(f))
# ------------------------------------------------------------------
    def start(self) -> None:
        if self._running.is_set():
            return
        self._running.set()
        self._init_mic()
        self._audio_thread = threading.Thread(target=self._audio_loop, daemon=True)
        self._audio_thread.start()
        self.is_listening = True
        self.emit(Event(EventType.STATUS, data="Aplikasi siap. Mode: Normal"))

    def stop(self) -> None:
        self._running.clear()
        if self._mic:
            self._mic.stop()
        self.emit(Event(EventType.SHUTDOWN))
        self.is_listening = False

    def _init_mic(self) -> None:
        if self._mic is not None:
            return
        cfg = self.config["audio"]
        try:
            self._mic = MicrophoneStream(
                sample_rate=cfg["sample_rate"],
                channels=cfg["channels"],
                frame_ms=cfg["frame_ms"],
                device=cfg.get("device"),
            )
            self._mic.start()
        except AudioUnavailableError:
            log.warning("Tanpa mikrofon — hanya mode teks")
            self._mic = None

    # ------------------------------------------------------------------
    def _audio_loop(self) -> None:
        margin = self.config["vad"]["margin_db"]
        while self._running.is_set():
            if self._mic is None or not self._mic.running:
                self._running.wait(0.1)
                continue
            frame = self._mic.read(timeout=0.5)
            if frame is None:
                continue

            frame = self.enhancer.highpass(frame)
            self.noise_profile.update(frame)
            threshold = self.noise_profile.adaptive_threshold_db(margin_db=margin)
            if self.focus_mode:
                threshold += 6.0
            evt = self.vad.process(frame, threshold_db=threshold)
            if evt:
                self._handle_vad_event(evt)

            if self.noise_profile._frame_count % 10 == 0:
                rms = self.noise_profile.rms_db(frame)
                snr = self.noise_profile.snr_db(frame)
                strength = self.enhancer.adaptive_strength(snr)
                self.emit(Event(EventType.AUDIO_METRICS, data=PipelineMetrics(
                    rms_db=rms, snr_db=snr, strength=strength,
                    noise_floor_db=self.noise_profile.noise_floor_db,
                )))

    def _handle_vad_event(self, evt: SegmentEvent) -> None:
        if evt.kind == "segment_start":
            self.emit(Event(EventType.SPEECH_START))
        elif evt.kind == "segment_end" and evt.audio is not None:
            threading.Thread(target=self._process_segment, args=(evt.audio,), daemon=True).start()

    # ------------------------------------------------------------------
    def _process_segment(self, audio: Any) -> None:
        try:
            snr = self.noise_profile.snr_db(audio) if self.noise_profile.ready else None
            strength = self.enhancer.adaptive_strength(snr)
            clean = self.enhancer.spectral_gate(audio, profile=self.noise_profile,
                                                 strength=strength, snr_db=snr)
            clean = self.enhancer.normalize(clean)
            result: STTResult = self.stt.transcribe(clean)
            if not result.text:
                return

            intent: IntentResult = detect_intent(result.text)
            parsed = None
            if intent.intent in ("tambah_jadwal",):
                parsed = parse_schedule(result.text)
                self._save_schedule(parsed)
            elif intent.intent in ("tambah_catatan",):
                parsed = parse_note(result.text)
                self._save_note(parsed)
            elif intent.intent == "lihat_jadwal":
                parsed = self._query_jadwal(result.text)
            elif intent.intent == "lihat_catatan":
                parsed = self._query_catatan(result.text)
            elif intent.intent == "hapus_jadwal":
                self._delete_schedule_by_title(result.text)
                parsed = ParseResult(title="Jadwal dihapus")
            elif intent.intent == "hapus_catatan":
                self._delete_note_by_title(result.text)
                parsed = ParseResult(title="Catatan dihapus")

            self.emit(Event(EventType.TRANSCRIPT, data={
                "raw": result.text, "engine": result.engine,
                "confidence": result.confidence, "intent": intent.intent,
                "parsed": parsed,
            }))
        except Exception as exc:
            log.exception("Gagal proses segmen")
            self.emit(Event(EventType.ERROR, data=str(exc)))

    # ------------------------------------------------------------------
    def _save_schedule(self, parsed: ParseResult) -> None:
        if parsed.error or parsed.title == "Tanpa judul":
            return
        jam = parsed.time.strftime("%H:%M") if parsed.time else ""
        tgl = parsed.date or date.today()
        self.db.add_jadwal(judul=parsed.title, tanggal=tgl, jam_mulai=jam,
                           lokasi=parsed.location, deskripsi=parsed.description)

    def _save_note(self, parsed: ParseResult) -> None:
        if parsed.title == "Catatan baru" and not parsed.description.strip():
            return
        self.db.add_catatan(judul=parsed.title, isi=parsed.description)

    def _query_jadwal(self, text: str) -> ParseResult:
        from core.nlp.date_parser import _find_date
        today = date.today()
        found_d, _ = _find_date(text, today)
        items = self.db.list_jadwal(from_date=found_d or today, to_date=found_d or today)
        desc = "\n".join(f"• {j['judul']} jam {j['jam_mulai'] or '—'}" for j in items[:10]
                         ) if items else "Tidak ada jadwal"
        return ParseResult(title="📅 Jadwal", description=desc)

    def _query_catatan(self, text: str) -> ParseResult:
        items = self.db.list_catatan()
        desc = "\n".join(f"• {c['judul'] or '(tanpa judul)'}" for c in items[:10]
                         ) if items else "Tidak ada catatan"
        return ParseResult(title="📓 Notebook", description=desc)

    def _delete_schedule_by_title(self, text: str) -> None:
        query = text.replace("hapus", "").replace("jadwal", "").strip()
        for j in self.db.list_jadwal():
            if query.lower() in j["judul"].lower():
                self.db.delete_jadwal(j["id"])

    def _delete_note_by_title(self, text: str) -> None:
        query = text.replace("hapus", "").replace("catatan", "").strip()
        for c in self.db.list_catatan():
            if query.lower() in c["judul"].lower():
                self.db.delete_catatan(c["id"])

    # ------------------------------------------------------------------
    def toggle_focus_mode(self) -> bool:
        self.focus_mode = not self.focus_mode
        status = "Aktif" if self.focus_mode else "Non-aktif"
        self.emit(Event(EventType.STATUS, data=f"Mode Fokus: {status}"))
        return self.focus_mode

    def set_push_to_talk(self, enabled: bool) -> None:
        self.push_to_talk = enabled
        self.emit(Event(EventType.STATUS, data=f"Push-to-Talk: {'ON' if enabled else 'OFF'}"))

    def process_text(self, text: str) -> None:
        intent = detect_intent(text)
        parsed = None
        if intent.intent in ("tambah_jadwal",):
            parsed = parse_schedule(text)
            self._save_schedule(parsed)
        elif intent.intent in ("tambah_catatan",):
            parsed = parse_note(text)
            self._save_note(parsed)
        else:
            parsed = ParseResult(title=text)
        self.emit(Event(EventType.TRANSCRIPT, data={
            "raw": text, "engine": "manual", "intent": intent.intent, "parsed": parsed,
        }))

    def close(self) -> None:
        self.stop()
        self.db.close()

    def set_event_callback(self, cb: Callable[[Event], None]) -> None:
        self._on_event = cb

    def emit(self, event: Event) -> None:
        self._event_queue.put(event)
        if self._on_event:
            self._on_event(event)

    def poll_event(self, timeout: float = 0.05) -> Optional[Event]:
        try:
            return self._event_queue.get(timeout=timeout)
        except Exception:
            return None