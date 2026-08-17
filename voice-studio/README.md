# 🎙️ Voice Studio — Aplikasi Speech-to-Text + Jadwal + Notebook

Satu aplikasi Python (GUI) dengan:

- **Speech-to-Text** tahan noise (faster-whisper offline + fallback Google)
- **Noise reduction adaptif** yang menyesuaikan kekuatan filter di tempat ramai
- **Mode Fokus** untuk keramaian (postek filtering agresif + push-to-talk)
- **Tambah jadwal & notebook lewat suara** dengan parser tanggal/jam Bahasa Indonesia
- Penyimpanan **SQLite** lokal (tanpa server)

## Instalasi

```bash
cd voice-studio
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Model spaCy Bahasa Indonesia (sekali saja)
python -m spacy download id_core_news_sm
```

> Model Whisper (~150–250MB untuk size `small`) otomatis diunduh ke cache
> HuggingFace saat pertama kali `STTEngine` diinstansiasi. Tidak termasuk
> dalam repo GitHub.

## Menjalankan

```bash
python main.py
```

> Butuh mikrofon. Tanpa mikrofon (server/CI), jalankan test:
> `python -m pytest tests/`

## Perintah Suara (Bahasa Indonesia)

| Ucapkan | Hasil |
|---|---|
| "Tambah jadwal rapat Senin jam 2 siang" | Membuat jadwal "Rapat" Senin 14:00 |
| "Jadwalkan meeting besok pukul sembilan pagi di kantor" | Jadwal besok 09:00, lokasi "kantor" |
| "Catat ide: bikin aplikasi ngoding" | Menyimpan catatan baru |
| "Tampilkan jadwal besok" | Menampilkan jadwal besok di GUI |
| "Hapus jadwal rapat" | Menghapus jadwal yang cocok |

## Ringkasan Pipeline

```
Mic → 30ms frame → RMS/SNR → Noise Profile
   → High-pass 80Hz → Spectral Gate adaptif (8%/40%/85%)
   → VAD → segmen bicara bersih
   → faster-whisper (primer) ↓ ragu? → Google (fallback)
   → Intent ("jadwal"/"catatan") → dateparser tanggal/jam ID
   → Konfirmasi suara → SQLite → GUI
```

## Fitur Media — Transkripsi YouTube & Ekstraksi File

Halaman **/media** menerima dua jenis input:

| Input | Proses | Hasil |
|---|---|---|
| Link YouTube (video / stream selesai / VOD) | Coba ambil **subtitle** yang sudah ada (instan) → jika tidak ada, **download audio** (yt-dlp) → transkripsi **faster-whisper** lokal | Teks transkrip + link sumber |
| File PDF / DOCX / PPTX / TXT / MD | **Ekstraksi teks** (PyMuPDF / python-docx / python-pptx). PDF hasil scan otomatis di-**OCR** (pytesseract, butuh binary `tesseract`) | Teks file + file asli tersimpan |

- Transkripsi YouTube berjalan **di latar belakang** (status: `menunggu → proses → selesai/gagal`)
- Teks hasil ikut **tercari** dan **terekspor** bersama catatan & jadwal (TXT/PDF)
- Audio hasil download bersifat sementara (folder `data/uploads/` hanya untuk file asli)
