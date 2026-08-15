"""
CLI Menu — Voice Studio dengan opsi Speech-to-Text & Notebook.
"""

from __future__ import annotations

import sys
from datetime import date

from core.storage.database import Database
from core.stt.engine import STTEngine
from core.audio.capture import MicrophoneStream, AudioUnavailableError
import yaml


def load_config(path: str = "config.yaml") -> dict:
    with open(path) as f:
        return dict(yaml.safe_load(f))


def rekam_dan_transkrip(stt: STTEngine, config: dict) -> str:
    """Rekam dari mic, transkrip jadi teks. Return teks hasil."""
    print("\n🎤 Bicara sekarang (tekan Ctrl+C untuk berhenti merekam)...")

    cfg = config["audio"]
    try:
        mic = MicrophoneStream(
            sample_rate=cfg["sample_rate"],
            channels=cfg["channels"],
            frame_ms=cfg["frame_ms"],
            device=cfg.get("device"),
        )
        mic.start()
    except AudioUnavailableError:
        print("❌ Mikrofon tidak terdeteksi di environment ini.")
        return ""

    frames = []
    try:
        while True:
            frame = mic.read(timeout=0.5)
            if frame is not None:
                frames.append(frame)
    except KeyboardInterrupt:
        pass
    finally:
        mic.stop()

    if not frames:
        print("Tidak ada audio terekam.")
        return ""

    import numpy as np
    audio = np.concatenate(frames)

    print("⏳ Memproses transkrip...")
    result = stt.transcribe(audio)
    return result.text


def menu_speech_to_text(stt: STTEngine, config: dict) -> None:
    """Opsi 1 — hanya tampilkan hasil transkrip, tidak disimpan."""
    print("\n=== SPEECH TO TEXT ===")
    teks = rekam_dan_transkrip(stt, config)
    if teks:
        print(f"\n📝 Hasil transkrip:\n{teks}\n")
    else:
        print("Tidak ada teks yang terdeteksi.")


def menu_notebook(stt: STTEngine, config: dict, db: Database) -> None:
    """Opsi 2 — rekam suara, simpan sebagai catatan."""
    print("\n=== NOTEBOOK (Voice Note) ===")
    teks = rekam_dan_transkrip(stt, config)

    if not teks:
        print("Tidak ada teks yang terdeteksi, catatan tidak disimpan.")
        return

    print(f"\n📝 Hasil transkrip:\n{teks}\n")
    konfirmasi = input("Simpan sebagai catatan? (y/n): ").strip().lower()

    if konfirmasi == "y":
        judul = input("Judul catatan (kosongkan untuk otomatis): ").strip()
        if not judul:
            judul = teks[:30] + ("..." if len(teks) > 30 else "")

        id_baru = db.add_catatan(judul=judul, isi=teks)
        print(f"✅ Catatan tersimpan dengan ID: {id_baru}")
    else:
        print("Dibatalkan, catatan tidak disimpan.")


def menu_lihat_notebook(db: Database) -> None:
    """Lihat semua catatan tersimpan."""
    print("\n=== DAFTAR CATATAN ===")
    catatan_list = db.list_catatan()

    if not catatan_list:
        print("Belum ada catatan tersimpan.")
        return

    for c in catatan_list:
        print(f"[{c['id']}] {c['judul']}")
        print(f"    {c['isi'][:60]}{'...' if len(c['isi']) > 60 else ''}")
        print(f"    Dibuat: {c['dibuat_at']}\n")


def menu_tambah_catatan_manual(db: Database) -> None:
    """Tambah catatan langsung lewat ketikan, tanpa suara."""
    print("\n=== TAMBAH CATATAN (Manual) ===")
    judul = input("Judul catatan: ").strip()
    isi = input("Isi catatan: ").strip()
    tag = input("Tag (opsional, kosongkan jika tidak ada): ").strip()

    if not isi:
        print("❌ Isi catatan tidak boleh kosong.")
        return

    id_baru = db.add_catatan(judul=judul or "(tanpa judul)", isi=isi, tag=tag)
    print(f"✅ Catatan tersimpan dengan ID: {id_baru}")


def menu_hapus_catatan(db: Database) -> None:
    """Hapus catatan berdasarkan ID."""
    print("\n=== HAPUS CATATAN ===")
    catatan_list = db.list_catatan()

    if not catatan_list:
        print("Belum ada catatan tersimpan.")
        return

    for c in catatan_list:
        print(f"[{c['id']}] {c['judul']}")

    id_input = input("\nMasukkan ID catatan yang mau dihapus (kosongkan untuk batal): ").strip()

    if not id_input:
        print("Dibatalkan.")
        return

    try:
        id_hapus = int(id_input)
    except ValueError:
        print("❌ ID harus berupa angka.")
        return

    catatan = db.get_catatan(id_hapus)
    if not catatan:
        print(f"❌ Catatan dengan ID {id_hapus} tidak ditemukan.")
        return

    konfirmasi = input(f"Yakin hapus '{catatan['judul']}'? (y/n): ").strip().lower()
    if konfirmasi == "y":
        berhasil = db.delete_catatan(id_hapus)
        if berhasil:
            print("✅ Catatan berhasil dihapus.")
        else:
            print("❌ Gagal menghapus catatan.")
    else:
        print("Dibatalkan.")


def main() -> None:
    print("=" * 40)
    print("   VOICE STUDIO")
    print("=" * 40)

    config = load_config()
    db = Database()
    stt = STTEngine(config)

    while True:
        print("\n" + "-" * 40)
        print("1. Speech to Text")
        print("2. Notebook (rekam & simpan)")
        print("3. Lihat semua catatan")
        print("4. Tambah catatan (manual/ketik)")
        print("5. Hapus catatan")
        print("6. Keluar")
        print("-" * 40)

        pilihan = input("Pilih opsi (1-6): ").strip()

        if pilihan == "1":
            menu_speech_to_text(stt, config)
        elif pilihan == "2":
            menu_notebook(stt, config, db)
        elif pilihan == "3":
            menu_lihat_notebook(db)
        elif pilihan == "4":
            menu_tambah_catatan_manual(db)
        elif pilihan == "5":
            menu_hapus_catatan(db)
        elif pilihan == "6":
            print("Sampai jumpa!")
            db.close()
            sys.exit(0)
        else:
            print("Pilihan tidak valid, coba lagi.")


if __name__ == "__main__":
    main()