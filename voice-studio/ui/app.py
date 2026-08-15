"""
GUI — aplikasi desktop dengan Tkinter.

Tampilan:
- "🎙️ Live"  : VU meter, SNR, transkrip, push-to-talk & fokus
- "📅 Jadwal" : daftar jadwal + tambah manual
- "📓 Notebook": daftar catatan + editor
- "⚙️ Settings": informasi pengaturan

Thread-safe via after() + callback dari controller.
"""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
from datetime import date, datetime
from typing import Optional

from core.controller import Controller, Event, EventType
from core.audio.enhancer import PipelineMetrics

log = logging.getLogger(__name__)


class VoiceStudioApp:
    def __init__(self, config_path: str = "config.yaml",
                 db_path: Optional[str] = None) -> None:
        self.controller = Controller(config_path, db_path)
        self.controller.set_event_callback(self._on_event_async)

        self._root = tk.Tk()
        self._root.title("🎙️ Voice Studio — STT, Jadwal & Notebook")
        self._root.geometry("1000x700")
        self._root.minsize(800, 500)
        self._root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_ui()
        self._poll_queue()
        self.controller.start()

    def run(self) -> None:
        self._root.mainloop()

    def _build_ui(self) -> None:
        self._notebook = ttk.Notebook(self._root)
        self._notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self._tab_live = ttk.Frame(self._notebook)
        self._notebook.add(self._tab_live, text="🎙️  Live")
        self._build_live_tab()

        self._tab_jadwal = ttk.Frame(self._notebook)
        self._notebook.add(self._tab_jadwal, text="📅  Jadwal")
        self._build_jadwal_tab()

        self._tab_note = ttk.Frame(self._notebook)
        self._notebook.add(self._tab_note, text="📓  Notebook")
        self._build_notebook_tab()

        self._tab_settings = ttk.Frame(self._notebook)
        self._notebook.add(self._tab_settings, text="⚙️  Settings")
        self._build_settings_tab()

        self._status_var = tk.StringVar(value="Memulai...")
        status_bar = ttk.Label(self._root, textvariable=self._status_var,
                               relief=tk.SUNKEN, anchor=tk.W)
# ------------------------------------------------------------------
    def _build_live_tab(self) -> None:
        parent = self._tab_live
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(3, weight=1)

        # VU Meter
        mf = ttk.LabelFrame(parent, text="📊  Real-time Audio", padding=5)
        mf.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        self._vu_canvas = tk.Canvas(mf, height=30, bg="black", highlightthickness=0)
        self._vu_canvas.pack(fill=tk.X, padx=5)
        self._vu_bar = self._vu_canvas.create_rectangle(0, 0, 2, 28, fill="lime", anchor=tk.NW)

        ir = ttk.Frame(mf)
        ir.pack(fill=tk.X, padx=5, pady=2)
        self._snr_label = ttk.Label(ir, text="SNR: -- dB")
        self._snr_label.pack(side=tk.LEFT, padx=(0, 15))
        self._noise_label = ttk.Label(ir, text="Noise: -- dB")
        self._noise_label.pack(side=tk.LEFT, padx=(0, 15))
        self._strength_label = ttk.Label(ir, text="Filter: --%")
        self._strength_label.pack(side=tk.LEFT, padx=(0, 15))
        self._focus_indicator = ttk.Label(ir, text="● Normal", foreground="green")
        self._focus_indicator.pack(side=tk.RIGHT)

        # Controls
        cf = ttk.LabelFrame(parent, text="🎛️  Kontrol", padding=5)
        cf.grid(row=1, column=0, sticky="ew", pady=5)
        self._focus_btn = ttk.Button(cf, text="🔇 Mode Fokus: OFF",
                                      command=self._toggle_focus)
        self._focus_btn.pack(side=tk.LEFT, padx=5)
        self._ptt_var = tk.BooleanVar(value=False)
        self._ptt_btn = ttk.Checkbutton(cf, text="Push-to-Talk",
                                          variable=self._ptt_var,
                                          command=self._toggle_ptt)
        self._ptt_btn.pack(side=tk.LEFT, padx=5)

        # Transcript
        tf = ttk.LabelFrame(parent, text="💬  Transkrip", padding=5)
        tf.grid(row=2, column=0, sticky="ew", pady=5)
        self._transcript_var = tk.StringVar(value="")
        ttk.Label(tf, textvariable=self._transcript_var,
                  wraplength=800, font=("", 11)).pack(fill=tk.X)

        # Manual input
        inp = ttk.LabelFrame(parent, text="⌨️  Input Teks Manual", padding=5)
        inp.grid(row=3, column=0, sticky="nsew", pady=5)
        inp.columnconfigure(1, weight=1)
# ------------------------------------------------------------------
    def _build_jadwal_tab(self) -> None:
        parent = self._tab_jadwal
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        top = ttk.Frame(parent)
        top.pack(fill=tk.X, pady=5)
        ttk.Button(top, text="🔄 Refresh", command=self._refresh_jadwal).pack(side=tk.LEFT, padx=5)
        ttk.Button(top, text="➕ Tambah Manual", command=self._manual_add_jadwal).pack(side=tk.LEFT, padx=5)

        self._jadwal_tree = ttk.Treeview(parent, columns=("tgl", "jam", "judul", "lokasi"),
                                          show="headings", selectmode="browse")
        for h, w in [("Tgl", 100), ("Jam", 80), ("Judul", 300), ("Lokasi", 150)]:
            self._jadwal_tree.heading(h.lower(), text=h)
            self._jadwal_tree.column(h.lower(), width=w)
        scroll = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=self._jadwal_tree.yview)
        self._jadwal_tree.configure(yscrollcommand=scroll.set)
        self._jadwal_tree.pack(fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def _refresh_jadwal(self) -> None:
        from datetime import timedelta
        items = self.controller.db.list_jadwal(from_date=date.today() - timedelta(days=30))
        for row in self._jadwal_tree.get_children():
            self._jadwal_tree.delete(row)
        for j in items:
            self._jadwal_tree.insert("", tk.END, values=(
                j["tanggal"], j["jam_mulai"], j["judul"], j["lokasi"],
            ))

    def _manual_add_jadwal(self) -> None:
        d = tk.Toplevel(self._root)
        d.title("Tambah Jadwal Manual")
        d.geometry("400x200")
        fields = {}
        for label, key, default in [("Judul:", "judul", ""),
                                     ("Tanggal (YYYY-MM-DD):", "tgl", str(date.today())),
                                     ("Jam (HH:MM):", "jam", ""),
                                     ("Lokasi:", "lokasi", "")]:
            ttk.Label(d, text=label).pack(anchor=tk.W, padx=10, pady=(5, 0))
# ------------------------------------------------------------------
    def _build_notebook_tab(self) -> None:
        parent = self._tab_note
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        parent.rowconfigure(1, weight=2)

        top = ttk.LabelFrame(parent, text="Daftar Catatan", padding=5)
        top.grid(row=0, column=0, sticky="nsew", pady=5)
        top.columnconfigure(0, weight=1)
        top.rowconfigure(1, weight=1)
        ttk.Button(top, text="🔄 Refresh", command=self._refresh_catatan).grid(row=0, column=0, sticky="w")
        self._catatan_list = tk.Listbox(top, height=6)
        self._catatan_list.grid(row=1, column=0, sticky="nsew", pady=2)
        self._catatan_list.bind("<<ListboxSelect>>", self._on_catatan_select)

        ed = ttk.LabelFrame(parent, text="Editor", padding=5)
        ed.grid(row=1, column=0, sticky="nsew")
        ed.columnconfigure(0, weight=1)
        ed.rowconfigure(1, weight=1)
        self._note_title = ttk.Entry(ed)
        self._note_title.grid(row=0, column=0, sticky="ew", pady=2)
        self._note_text = scrolledtext.ScrolledText(ed, height=10)
        self._note_text.grid(row=1, column=0, sticky="nsew", pady=2)
        bf = ttk.Frame(ed)
        bf.grid(row=2, column=0, sticky="ew", pady=2)
        ttk.Button(bf, text="Simpan", command=self._save_catatan).pack(side=tk.LEFT, padx=5)
        ttk.Button(bf, text="Hapus", command=self._delete_catatan).pack(side=tk.LEFT, padx=5)
        ttk.Button(bf, text="Baru", command=self._new_catatan).pack(side=tk.LEFT, padx=5)
        self._current_cid: Optional[int] = None

    def _refresh_catatan(self, search: str = "") -> None:
        self._catatan_list.delete(0, tk.END)
        for c in self.controller.db.list_catatan(search=search or None):
            self._catatan_list.insert(tk.END, f"[{c['id']}] {c['judul']}")

    def _on_catatan_select(self, evt: object) -> None:
        sel = self._catatan_list.curselection()
        if not sel:
            return
        line = self._catatan_list.get(sel[0])
        if "[" not in line:
            return
        cid = int(line.split("]")[0].lstrip("["))
        c = self.controller.db.get_catatan(cid)
        if c:
            self._current_cid = cid
            self._note_title.delete(0, tk.END)
            self._note_title.insert(0, c["judul"])
            self._note_text.delete("1.0", tk.END)
            self._note_text.insert("1.0", c["isi"])

    def _save_catatan(self) -> None:
        judul = self._note_title.get().strip()
        isi = self._note_text.get("1.0", tk.END).strip()
# ------------------------------------------------------------------
    def _build_settings_tab(self) -> None:
        info = """
⚙️  Pengaturan Aplikasi

• STT Engine: faster-whisper (primer) → Google Speech (fallback)
• Model Whisper: small (~244 MB)
• Bahasa: Indonesia (id)
• Noise Reduction: Adaptive Spectral Gating
• Mode Fokus: +6 dB threshold + filter agresif
• Push-to-Talk: rekam hanya saat tombol ditekan

📦  Data: data/voice_studio.db

🔄  Ubah pengaturan di: config.yaml
        """
        ttk.Label(self._tab_settings, text=info, justify=tk.LEFT, font=("", 10)).pack(
            anchor=tk.W, padx=20, pady=20)

    # ------------------------------------------------------------------
    def _on_event_async(self, event: Event) -> None:
        self._root.after(0, self._handle_event, event)

    def _handle_event(self, event: Event) -> None:
        if event.type == EventType.AUDIO_METRICS and isinstance(event.data, PipelineMetrics):
            self._update_metrics(event.data)
        elif event.type == EventType.SPEECH_START:
            self._update_transcript("🎤 Mendengarkan...")
        elif event.type == EventType.TRANSCRIPT:
            self._handle_transcript(event.data)
        elif event.type == EventType.STATUS:
            self._status_var.set(str(event.data))
        elif event.type == EventType.ERROR:
            self._status_var.set(f"⚠️  {event.data}")

    def _update_metrics(self, m: PipelineMetrics) -> None:
        self._snr_label.config(text=f"SNR: {m.snr_db:.1f} dB" if m.snr_db else "SNR: -- dB")
        self._noise_label.config(text=f"Noise: {m.noise_floor_db:.1f} dB" if m.noise_floor_db else "Noise: -- dB")
        self._strength_label.config(text=f"Filter: {m.strength*100:.0f}%")
        rms_norm = min(1.0, max(0.0, (m.rms_db + 60) / 60.0)) if m.rms_db else 0.0
        cw = self._vu_canvas.winfo_width() or 200
        self._vu_canvas.coords(self._vu_bar, 0, 0, cw * rms_norm, 28)
        color = "red" if m.strength > 0.6 else "gold" if m.strength > 0.3 else "lime"
        self._vu_canvas.itemconfig(self._vu_bar, fill=color)

    def _update_transcript(self, text: str) -> None:
        self._transcript_var.set(text)

    def _handle_transcript(self, data: dict) -> None:
        raw = data.get("raw", "")
        engine = data.get("engine", "")
        intent = data.get("intent", "")
        parsed = data.get("parsed")
        display = raw
        if parsed and hasattr(parsed, "description") and parsed.description:
            display = f"{raw}\n→ [{intent}] {parsed.title}"
            if parsed.description not in (parsed.title, ""):
                display += f"\n  {parsed.description[:200]}"
        self._update_transcript(display)
        self._manual_log.config(state=tk.NORMAL)
        ts = datetime.now().strftime("%H:%M:%S")
        self._manual_log.insert(tk.END, f"[{ts}] {raw}  ({engine}/{intent})\n")
        self._manual_log.see(tk.END)
        self._manual_log.config(state=tk.DISABLED)
        self._refresh_jadwal()
        self._refresh_catatan()

    def _poll_queue(self) -> None:
        while True:
            evt = self.controller.poll_event(timeout=0.001)
            if evt is None:
                break
            self._handle_event(evt)
        self._root.after(50, self._poll_queue)

    # ------------------------------------------------------------------
    def _toggle_focus(self) -> None:
        enabled = self.controller.toggle_focus_mode()
        self._focus_btn.config(text=f"🔇 Mode Fokus: {'ON' if enabled else 'OFF'}")
        self._focus_indicator.config(text="● Fokus ON" if enabled else "● Normal",
                                      foreground="red" if enabled else "green")

    def _toggle_ptt(self) -> None:
        self.controller.set_push_to_talk(self._ptt_var.get())

    def _on_text_enter(self, event: object = None) -> None:
        text = self._text_entry.get().strip()
        if text:
            self.controller.process_text(text)
            self._text_entry.delete(0, tk.END)

    def _on_close(self) -> None:
        self.controller.close()
        self._root.destroy()