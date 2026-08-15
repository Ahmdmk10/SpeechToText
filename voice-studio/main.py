#!/usr/bin/env python3
"""
Voice Studio — Aplikasi Speech-to-Text + Jadwal + Notebook

Jalankan:
    python main.py               # GUI (butuh Tkinter)
    python main.py --cli         # Mode console (tanpa GUI)

Dependencies dipasang via requirements.txt.
"""

import argparse
import logging
import sys


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(name)-28s %(message)s",
        datefmt="%H:%M:%S",
    )


def run_cli(config_path: str) -> None:
    """Mode console: input teks manual sederhana (untuk server/CI)."""
    from core.controller import Controller

    ctrl = Controller(config_path)
    print("🎙️  Voice Studio CLI")
    print("Ketik perintah Bahasa Indonesia.  'exit'/'quit' untuk keluar.\n")
    try:
        while True:
            try:
                line = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not line:
                continue
            if line.lower() in ("exit", "quit", "keluar"):
                break
            if line.lower() in ("jadwal", "daftar jadwal", "liat jadwal"):
                for j in ctrl.db.list_jadwal():
                    print(f"  📅 {j['tanggal']} {j['jam_mulai'] or '--:--'}  "
                          f"{j['judul']}  @ {j['lokasi']}")
                continue
            if line.lower() in ("catatan", "daftar catatan"):
                for c in ctrl.db.list_catatan():
                    print(f"  📓 [{c['id']}] {c['judul']}: {c['isi'][:60]}")
                continue
            ctrl.process_text(line)
            print("  ✔ tersimpan\n")
    finally:
        ctrl.close()


def run_gui(config_path: str, db_path: str | None = None) -> None:
    """Mode GUI (Tkinter)."""
    try:
        import tkinter  # noqa: F401
    except ImportError as exc:
        raise SystemExit(
            "Tkinter tidak tersedia. Instal python3-tk, atau gunakan --cli."
        ) from exc

    from ui.app import VoiceStudioApp

    app = VoiceStudioApp(config_path, db_path)
    app.run()


def main() -> int:
    parser = argparse.ArgumentParser(description="Voice Studio")
    parser.add_argument("--cli", action="store_true", help="Mode console tanpa GUI")
    parser.add_argument("--config", default="config.yaml", help="Path config")
    parser.add_argument("--db", default=None, help="Path database SQLite")
    parser.add_argument("--verbose", action="store_true", help="Log level DEBUG")
    args = parser.parse_args()

    setup_logging(logging.DEBUG if args.verbose else logging.INFO)

    if args.cli:
        run_cli(args.config)
    else:
        run_gui(args.config, args.db)
    return 0


if __name__ == "__main__":
    sys.exit(main())