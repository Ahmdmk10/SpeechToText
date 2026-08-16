"""
CLI Menu — Voice Studio dengan opsi Speech-to-Text & Notebook.
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime

import yaml

from core.storage.database import Database
from core.stt.engine import STTEngine
from core.audio.capture import MicrophoneStream, AudioUnavailableError
from core.nlp.date_parser import parse_schedule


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


def _simpan_transkrip_teks(teks: str) -> str:
    """Simpan hasil transkrip ke file teks (folder 'hasil_transkrip/')."""
    folder = os.path.join(os.getcwd(), "hasil_transkrip")
    os.makedirs(folder, exist_ok=True)
    nama = datetime.now().strftime("%Y-%m-%d_%H%M%S") + ".txt"
    path = os.path.join(folder, nama)
    with open(path, "w", encoding="utf-8") as f:
        f.write(teks.strip() + "\n")
    return path


def menu_speech_to_text(stt: STTEngine, config: dict) -> None:
    """Opsi 1 — tampilkan hasil transkrip dan simpan ke file teks."""
    print("\n=== SPEECH TO TEXT ===")
    teks = rekam_dan_transkrip(stt, config)
    if teks:
        print(f"\n📝 Hasil transkrip:\n{teks}\n")
        path = _simpan_transkrip_teks(teks)
        print(f"💾 Hasil tersimpan ke: {path}\n")
    else:
        print("Tidak ada teks yang terdeteksi. Hasil kosong tidak disimpan.")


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
            judul = teks[:80] + ("..." if len(teks) > 80 else "")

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
        print(f"[{c['id']}] {c['judul'] or '(tanpa judul)'}")
        preview = c["isi"].replace("\n", " ")
        print(f"    {preview[:80]}{'...' if len(preview) > 80 else ''}")
        print(f"    Dibuat: {c['dibuat_at']}\n")

    # Opsi melihat isi catatan secara PENUH berdasarkan ID
    id_input = input("Lihat isi penuh suatu catatan? Masukkan ID (kosongkan untuk kembali): ").strip()
    if id_input:
        try:
            id_lihat = int(id_input)
        except ValueError:
            print("❌ ID harus berupa angka.")
            return
        c = db.get_catatan(id_lihat)
        if not c:
            print(f"❌ Catatan dengan ID {id_lihat} tidak ditemukan.")
            return
        print("\n" + "=" * 40)
        print(f"📓 {c['judul'] or '(tanpa judul)'}")
        if c.get("tag"):
            print(f"🏷️  Tag: {c['tag']}")
        print("-" * 40)
        print(c["isi"])
        print("=" * 40)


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


def menu_edit_catatan(db: Database) -> None:
    """Opsi 6 — edit judul/isi/tag catatan yang sudah ada."""
    print("\n=== EDIT CATATAN ===")
    catatan_list = db.list_catatan()
    if not catatan_list:
        print("Belum ada catatan tersimpan.")
        return

    for c in catatan_list:
        print(f"[{c['id']}] {c['judul'] or '(tanpa judul)'}")

    id_input = input("\nID catatan yang ingin diedit (kosongkan untuk batal): ").strip()
    if not id_input:
        print("Dibatalkan.")
        return

    try:
        id_edit = int(id_input)
    except ValueError:
        print("❌ ID harus berupa angka.")
        return

    cat = db.get_catatan(id_edit)
    if not cat:
        print(f"❌ Catatan dengan ID {id_edit} tidak ditemukan.")
        return

    print("\nBiarkan kosong untuk mempertahankan nilai lama.")
    judul = input(f"Judul [{cat['judul'] or '(kosong)'}]: ").strip()
    isi = input(f"Isi [{cat['isi'][:30]}{'...' if len(cat['isi']) > 30 else ''}]: ").strip()
    tag = input(f"Tag [{cat['tag'] or '(kosong)'}]: ").strip()

    perbarui = {}
    if judul:
        perbarui["judul"] = judul
    if isi:
        perbarui["isi"] = isi
    if tag:
        perbarui["tag"] = tag

    if not perbarui:
        print("Tidak ada perubahan yang dilakukan.")
        return

    if db.update_catatan(id_edit, **perbarui):
        print("✅ Catatan berhasil diperbarui.")
    else:
        print("❌ Gagal memperbarui catatan.")


def menu_cari_statistik(db: Database) -> None:
    """Opsi 7 — statistik singkat + pencarian catatan."""
    print("\n=== STATISTIK & PENCARIAN ===")
    catatans = db.list_catatan()
    jadwals = db.list_jadwal()

    tag_counter: dict[str, int] = {}
    for c in catatans:
        t = (c.get("tag") or "").strip()
        if t:
            tag_counter[t] = tag_counter.get(t, 0) + 1

    print(f"📓 Jumlah catatan : {len(catatans)}")
    print(f"📅 Jumlah jadwal  : {len(jadwals)}")
    if tag_counter:
        top = sorted(tag_counter.items(), key=lambda x: -x[1])[:5]
        print("🏷️  Tag terpopuler : " + ", ".join(f"{k} ({v})" for k, v in top))
    print()

    keyword = input("Cari catatan dengan kata kunci (kosongkan untuk batal): ").strip()
    if not keyword:
        print("Dibatalkan.")
        return

    hasil = db.list_catatan(search=keyword)
    if not hasil:
        print(f"Tidak ada catatan yang cocok dengan '{keyword}'.")
        return

    print(f"\n{len(hasil)} hasil untuk '{keyword}':")
    for c in hasil:
        print(f"[{c['id']}] {c['judul'] or '(tanpa judul)'}")
        print(f"    {c['isi'][:80]}{'...' if len(c['isi']) > 80 else ''}\n")


def _read_audio_file(path: str) -> tuple:
    """Baca file audio menjadi (float32 mono, sample_rate)."""
    import numpy as np  # lazy import

    data = None
    # Prioritas: soundfile (wav/flac/ogg/mp3) → av (m4a dan lainnya)
    try:
        import soundfile as sf
        data, sr = sf.read(path, dtype="float32")
    except Exception:
        data = None

    if data is None:
        import av
        container = av.open(path)
        chunks: list = []
        for frame in container.decode(audio=0):
            chunks.append(frame.to_ndarray().reshape(-1))
        data = np.concatenate(chunks).astype("float32")
        sr = container.streams.audio[0].rate or 16000
        container.close()

    if data.ndim > 1:
        data = data.mean(axis=1)
    return data.astype("float32"), int(sr)


def menu_transkrip_file(stt: STTEngine) -> None:
    """Opsi 8 — transkripsi file audio (bukan perlu mic)."""
    print("\n=== TRANSCRIPT FILE AUDIO ===")
    path = input("Path ke file audio (wav/mp3/m4a/flac/ogg): ").strip()
    if not path:
        print("Dibatalkan.")
        return
    if not os.path.isfile(path):
        print(f"❌ File tidak ditemukan: {path}")
        return

    try:
        audio, sr = _read_audio_file(path)
    except Exception as exc:
        print(f"❌ Gagal membaca file audio: {exc}")
        return

    if audio.size == 0:
        print("File audio kosong atau tidak dapat dibaca.")
        return

    print(f"⏳ Memproses '{os.path.basename(path)}' ({len(audio) / sr:.1f} detik)...")
    result = stt.transcribe(audio, sample_rate=sr)
    if result and result.text:
        print(f"\n📝 Hasil transkrip:\n{result.text}\n")
    else:
        print("Tidak ada teks yang terdeteksi dari file.")


def _tambah_jadwal_suara(stt: STTEngine, config: dict, db: Database) -> None:
    teks = rekam_dan_transkrip(stt, config)
    if not teks:
        print("Tidak ada teks terdeteksi, jadwal tidak dibuat.")
        return

    print(f"\n📝 Ucapan terdeteksi: {teks}\n")
    parsed = parse_schedule(teks)

    if parsed.error or not parsed.title or parsed.title in ("Tanpa judul",):
        print("❌ Tidak dapat mengenali jadwal. Contoh: 'rapat Senin jam 2 siang di kantor'.")
        return

    tgl = parsed.date or date.today()
    jam = parsed.time.strftime("%H:%M") if parsed.time else ""
    lokasi = parsed.location or ""

    print("📅 Jadwal terdeteksi:")
    print(f"   Judul  : {parsed.title}")
    print(f"   Tanggal: {tgl.isoformat()}")
    print(f"   Jam    : {jam or '-'}")
    print(f"   Lokasi : {lokasi or '-'}")

    if input("Simpan jadwal ini? (y/n): ").strip().lower() != "y":
        print("Dibatalkan.")
        return

    id_baru = db.add_jadwal(judul=parsed.title, tanggal=tgl, jam_mulai=jam or None,
                            lokasi=lokasi or None, deskripsi=parsed.description or "")
    print(f"✅ Jadwal tersimpan dengan ID: {id_baru}")


def _tambah_jadwal_manual(db: Database) -> None:
    print("\n--- Tambah Jadwal (Manual) ---")
    judul = input("Judul: ").strip()
    if not judul:
        print("❌ Judul tidak boleh kosong.")
        return

    tgl_input = input("Tanggal (YYYY-MM-DD, kosongkan = hari ini): ").strip()
    if tgl_input:
        try:
            tgl = date.fromisoformat(tgl_input)
        except ValueError:
            print("❌ Format tanggal salah. Gunakan YYYY-MM-DD.")
            return
    else:
        tgl = date.today()

    jam = input("Jam mulai (HH:MM, opsional): ").strip()
    lokasi = input("Lokasi (opsional): ").strip()
    deskripsi = input("Deskripsi (opsional): ").strip()

    id_baru = db.add_jadwal(judul=judul, tanggal=tgl, jam_mulai=jam or None,
                            lokasi=lokasi or None, deskripsi=deskripsi)
    print(f"✅ Jadwal tersimpan dengan ID: {id_baru}")


def _lihat_jadwal(db: Database) -> None:
    jadwals = db.list_jadwal()
    if not jadwals:
        print("Belum ada jadwal tersimpan.")
        return
    for j in jadwals:
        garis = f"[{j['id']}] {j['tanggal']} {j['jam_mulai'] or '--:--'}  {j['judul']}"
        if j.get("lokasi"):
            garis += f"  @ {j['lokasi']}"
        print(garis)


def _hapus_jadwal(db: Database) -> None:
    jadwals = db.list_jadwal()
    if not jadwals:
        print("Belum ada jadwal tersimpan.")
        return
    for j in jadwals:
        print(f"[{j['id']}] {j['tanggal']} {j['jam_mulai'] or '--:--'}  {j['judul']}")
    id_input = input("\nID jadwal yang dihapus (kosongkan untuk batal): ").strip()
    if not id_input:
        print("Dibatalkan.")
        return
    try:
        id_hapus = int(id_input)
    except ValueError:
        print("❌ ID harus berupa angka.")
        return
    if db.delete_jadwal(id_hapus):
        print("✅ Jadwal berhasil dihapus.")
    else:
        print("❌ Jadwal tidak ditemukan.")


def menu_jadwal(stt: STTEngine, config: dict, db: Database) -> None:
    """Opsi 9 — menu pengingat/jadwal."""
    while True:
        print("\n=== JADWAL / PENGINGAT (Reminder) ===")
        print("1. Tambah jadwal (via suara)")
        print("2. Tambah jadwal (manual/ketik)")
        print("3. Lihat semua jadwal")
        print("4. Hapus jadwal")
        print("0. Kembali ke menu utama")
        pilihan = input("Pilih opsi (0-4): ").strip()

        if pilihan == "1":
            _tambah_jadwal_suara(stt, config, db)
        elif pilihan == "2":
            _tambah_jadwal_manual(db)
        elif pilihan == "3":
            _lihat_jadwal(db)
        elif pilihan == "4":
            _hapus_jadwal(db)
        elif pilihan == "0":
            return
        else:
            print("Pilihan tidak valid.")


def _sanitasi_latin(text: str) -> str:
    return "".join(ch if ord(ch) < 256 else "?" for ch in text)


def _export_txt(db: Database, path: str) -> int:
    catatans = db.list_catatan()
    jadwals = db.list_jadwal()
    with open(path, "w", encoding="utf-8") as f:
        f.write("VOICE STUDIO - EKSPOR DATA\n")
        f.write(f"Diekspor: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("=" * 50 + "\n\n")
        f.write("=== CATATAN ===\n")
        for c in catatans:
            f.write(f"[{c['id']}] {c['judul'] or '(tanpa judul)'}\n")
            f.write(f"  Isi: {c['isi']}\n")
            f.write(f"  Tag: {c['tag'] or '-'}\n")
            f.write(f"  Dibuat: {c['dibuat_at']}\n\n")
        f.write("\n=== JADWAL ===\n")
        for j in jadwals:
            f.write(f"[{j['id']}] {j['tanggal']} {j['jam_mulai'] or '--:--'}  {j['judul']}\n")
            f.write(f"  Lokasi: {j.get('lokasi') or '-'}\n")
            f.write(f"  Deskripsi: {j.get('deskripsi') or '-'}\n\n")
    return len(catatans) + len(jadwals)


def _export_pdf(db: Database, path: str) -> int:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    catatans = db.list_catatan()
    jadwals = db.list_jadwal()

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 9, "VOICE STUDIO - EKSPOR DATA",
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 6, f"Diekspor: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    pdf.set_font("Helvetica", "B", 13)
    pdf.multi_cell(0, 7, f"CATATAN ({len(catatans)})",
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    for c in catatans:
        pdf.multi_cell(0, 5, "[" + str(c["id"]) + "] "
                             + _sanitasi_latin(c["judul"] or "(tanpa judul)"),
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.multi_cell(0, 5, "   " + _sanitasi_latin(c["isi"]),
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)

    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 13)
    pdf.multi_cell(0, 7, f"JADWAL ({len(jadwals)})",
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    for j in jadwals:
        pdf.multi_cell(0, 5, f"[{j['id']}] {j['tanggal']} {j['jam_mulai'] or '--:--'}  "
                             f"{_sanitasi_latin(j['judul'])}",
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if j.get("lokasi"):
            pdf.multi_cell(0, 5, "   Lokasi: " + _sanitasi_latin(j["lokasi"]),
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)

    pdf.output(path)
    return len(catatans) + len(jadwals)


def menu_export(db: Database) -> None:
    """Opsi 10 — ekspor semua catatan & jadwal ke TXT/PDF."""
    print("\n=== EKSPOR DATA ===")
    print("Format tujuan:")
    print("1. TXT")
    print("2. PDF")
    print("0. Batal")
    fmt = input("Pilih format (0-2): ").strip()
    if fmt == "0":
        print("Dibatalkan.")
        return
    if fmt not in ("1", "2"):
        print("Pilihan tidak valid.")
        return

    nama = input("Nama file (tanpa ekstensi, kosongkan = 'ekspor_data'): ").strip() or "ekspor_data"

    if fmt == "1":
        path = os.path.join(os.getcwd(), nama + ".txt")
        try:
            total = _export_txt(db, path)
            print(f"✅ Diekspor {total} item ke {path}")
        except Exception as exc:
            print(f"❌ Gagal mengekspor TXT: {exc}")
    else:
        try:
            import fpdf  # noqa: F401
        except ImportError:
            print("❌ Library 'fpdf2' belum terpasang. Jalankan: pip install fpdf2")
            return
        path = os.path.join(os.getcwd(), nama + ".pdf")
        try:
            total = _export_pdf(db, path)
            print(f"✅ Diekspor {total} item ke {path}")
        except Exception as exc:
            print(f"❌ Gagal mengekspor PDF: {exc}")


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
        print("6. Edit catatan")
        print("7. Cari & statistik")
        print("8. Transkripsi file audio")
        print("9. Jadwal / Pengingat (reminder)")
        print("10. Ekspor data (TXT/PDF)")
        print("11. Keluar")
        print("-" * 40)

        pilihan = input("Pilih opsi (1-11): ").strip()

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
            menu_edit_catatan(db)
        elif pilihan == "7":
            menu_cari_statistik(db)
        elif pilihan == "8":
            menu_transkrip_file(stt)
        elif pilihan == "9":
            menu_jadwal(stt, config, db)
        elif pilihan == "10":
            menu_export(db)
        elif pilihan == "11":
            print("Sampai jumpa!")
            db.close()
            sys.exit(0)
        else:
            print("Pilihan tidak valid, coba lagi.")


if __name__ == "__main__":
    main()