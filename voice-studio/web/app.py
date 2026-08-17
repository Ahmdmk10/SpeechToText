"""
Voice Studio — Web App (Flask)

Menjalankan:
    cd voice-studio
    source/bin/python web/app.py
    lalu buka http://127.0.0.1:5000
"""
from __future__ import annotations

import io
import logging
import os
import sys
import tempfile
import threading
from datetime import date, datetime

import yaml
from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, jsonify, send_file,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # = voice-studio
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core.storage.database import Database
from core.stt.engine import STTEngine
from core.nlp.date_parser import parse_schedule
from core.media.youtube import is_youtube_url
from core.media.files import extract_text, save_upload, UnsupportedFileError

logging.basicConfig(level=logging.INFO)

app = Flask(__name__)
app.secret_key = "voice-studio-secret-change-me"


# ------------------------------------------------------------------ #
# Inisialisasi komponen inti (dipakai ulang dari core/)
# ------------------------------------------------------------------ #
def _load_config() -> dict:
    path = os.path.join(BASE_DIR, "config.yaml")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return dict(yaml.safe_load(f) or {})
    return {}


config = _load_config()
db = Database()
stt = STTEngine(config, lazy=True)

log = logging.getLogger(__name__)
UPLOAD_DIR = os.path.join(BASE_DIR, "data", "uploads")


# ------------------------------------------------------------------ #
# Utilitas
# ------------------------------------------------------------------ #
def _sanitasi_latin(text: str) -> str:
    return "".join(ch if ord(ch) < 256 else "?" for ch in text)


def _parse_tanggal(raw: str) -> date:
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    return date.today()


# ------------------------------------------------------------------ #
# Halaman utama
# ------------------------------------------------------------------ #
@app.route("/")
def dashboard():
    return render_template("dashboard.html",
                           n_note=len(db.list_catatan()),
                           n_jadwal=len(db.list_jadwal()),
                           n_media=len(db.list_media()))


# ------------------------------------------------------------------ #
# Catatan
# ------------------------------------------------------------------ #
@app.route("/catatan", methods=["GET", "POST"])
def catatan():
    if request.method == "POST":
        judul = request.form.get("judul", "").strip()
        isi = request.form.get("isi", "").strip()
        tag = request.form.get("tag", "").strip()
        if not isi:
            flash("Isi catatan tidak boleh kosong.", "error")
        else:
            db.add_catatan(judul=judul, isi=isi, tag=tag)
            flash("✅ Catatan tersimpan.")
        return redirect(url_for("catatan"))
    return render_template("catatan.html", notes=db.list_catatan())


@app.route("/catatan/<int:cid>/edit", methods=["POST"])
def catatan_edit(cid: int):
    cat = db.get_catatan(cid)
    if cat:
        perbarui = {}
        judul = request.form.get("judul", "").strip()
        isi = request.form.get("isi", "").strip()
        tag = request.form.get("tag", "").strip()
        if judul:
            perbarui["judul"] = judul
        if isi:
            perbarui["isi"] = isi
        if tag:
            perbarui["tag"] = tag
        if perbarui:
            db.update_catatan(cid, **perbarui)
            flash("✏️ Catatan diperbarui.")
    return redirect(url_for("catatan"))


@app.route("/catatan/<int:cid>/delete", methods=["POST"])
def catatan_delete(cid: int):
    db.delete_catatan(cid)
    flash("🗑️ Catatan dihapus.")
    return redirect(url_for("catatan"))


@app.route("/api/catatan", methods=["POST"])
def api_catatan():
    data = request.get_json(silent=True) or {}
    judul = (data.get("judul") or "").strip()
    isi = (data.get("isi") or "").strip()
    tag = (data.get("tag") or "").strip()
    if not isi:
        return jsonify({"ok": False, "error": "Isi kosong"}), 400
    new_id = db.add_catatan(judul=judul, isi=isi, tag=tag)
    return jsonify({"ok": True, "id": new_id})


# ------------------------------------------------------------------ #
# Jadwal
# ------------------------------------------------------------------ #
@app.route("/jadwal", methods=["GET", "POST"])
def jadwal():
    if request.method == "POST":
        judul = request.form.get("judul", "").strip()
        if judul:
            tgl = _parse_tanggal(request.form.get("tanggal"))
            jam = request.form.get("jam_mulai", "").strip() or None
            lokasi = request.form.get("lokasi", "").strip() or None
            deskripsi = request.form.get("deskripsi", "").strip()
            db.add_jadwal(judul=judul, tanggal=tgl, jam_mulai=jam,
                          lokasi=lokasi, deskripsi=deskripsi)
            flash("✅ Jadwal tersimpan.")
        return redirect(url_for("jadwal"))
    return render_template("jadwal.html", jadwals=db.list_jadwal())


@app.route("/jadwal/<int:jid>/delete", methods=["POST"])
def jadwal_delete(jid: int):
    db.delete_jadwal(jid)
    flash("🗑️ Jadwal dihapus.")
    return redirect(url_for("jadwal"))


@app.route("/api/jadwal", methods=["POST"])
def api_jadwal():
    """Terima teks suara 'rapat Senin jam 2 sore di kantor' → bikin jadwal."""
    data = request.get_json(silent=True) or {}
    teks = (data.get("text") or "").strip()
    parsed = parse_schedule(teks)
    if parsed.error or not parsed.title or parsed.title == "Tanpa judul":
        return jsonify({"ok": False, "error": "Tidak dapat mengenali jadwal"}), 400
    tgl = parsed.date or date.today()
    jam = parsed.time.strftime("%H:%M") if parsed.time else None
    new_id = db.add_jadwal(judul=parsed.title, tanggal=tgl, jam_mulai=jam,
                           lokasi=parsed.location or None,
                           deskripsi=parsed.description or "")
    return jsonify({"ok": True, "id": new_id, "judul": parsed.title,
                    "tanggal": tgl.isoformat(), "jam_mulai": jam or "",
                    "lokasi": parsed.location or ""})


# ------------------------------------------------------------------ #
# Statistik & pencarian
# ------------------------------------------------------------------ #
@app.route("/statistik")
def statistik():
    q = request.args.get("q", "").strip()
    catatans = db.list_catatan()
    jadwals = db.list_jadwal()
    tag_counter: dict[str, int] = {}
    for c in catatans:
        t = (c.get("tag") or "").strip()
        if t:
            tag_counter[t] = tag_counter.get(t, 0) + 1
    top_tags = sorted(tag_counter.items(), key=lambda x: -x[1])[:5]
    results = db.list_catatan(search=q) if q else []
    return render_template("statistik.html", n_note=len(catatans),
                           n_jadwal=len(jadwals), top_tags=top_tags,
                           q=q, results=results)


# ------------------------------------------------------------------ #
# Speech to Text (API — terima file audio dari browser)
# ------------------------------------------------------------------ #
def _decode_audio(file_storage):
    """Simpan upload ke temp, lalu decode jadi (float32 mono, sr)."""
    import numpy as np

    ext = os.path.splitext(file_storage.filename or "rekaman.webm")[1] or ".webm"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    try:
        file_storage.save(tmp.name)
        data, sr = None, 16000
        try:
            import soundfile as sf
            data, sr = sf.read(tmp.name, dtype="float32")
        except Exception:
            data = None
        if data is None:
            import av
            container = av.open(tmp.name)
            chunks = []
            for frame in container.decode(audio=0):
                chunks.append(frame.to_ndarray().reshape(-1))
            data = np.concatenate(chunks).astype("float32")
            sr = container.streams.audio[0].rate or 16000
            container.close()
        if data.ndim > 1:
            data = data.mean(axis=1)
        return data.astype("float32"), int(sr)
    finally:
        try:
            os.remove(tmp.name)
        except OSError:
            pass


@app.route("/stt")
def stt_page():
    return render_template("stt.html")


@app.route("/api/stt", methods=["POST"])
def api_stt():
    f = request.files.get("audio")
    if not f:
        return jsonify({"ok": False, "error": "Tidak ada file audio"}), 400
    try:
        audio, sr = _decode_audio(f)
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal decode audio: {exc}"}), 400
    if audio.size == 0:
        return jsonify({"ok": False, "error": "Audio kosong"}), 400

    result = stt.transcribe(audio, sample_rate=sr)
    if result and result.text:
        return jsonify({"ok": True, "text": result.text,
                        "engine": result.engine,
                        "durasi_detik": round(len(audio) / sr, 1)})
    return jsonify({"ok": False, "error": "Tidak ada teks terdeteksi"})


# ------------------------------------------------------------------ #
# Media — link YouTube & file (PDF/DOCX/PPTX/TXT)
# ------------------------------------------------------------------ #
@app.route("/media")
def media_page():
    return render_template("media.html", items=db.list_media())


def _proses_youtube_background(mid: int, url: str) -> None:
    """Transkripsi YouTube di thread latar agar request HTTP tidak menggantung."""
    from core.media.youtube import transcribe_youtube

    try:
        db.update_media(mid, status="proses", pesan="Menyiapkan…")

        def _status(stage: str, msg: str) -> None:
            db.update_media(mid, status="proses", pesan=f"{stage}: {msg}")

        with tempfile.TemporaryDirectory(prefix="ytaudio_") as tmp:
            res = transcribe_youtube(url, stt, tmp, on_status=_status)

        isi = (res.get("isi") or "").strip()
        if not isi:
            raise RuntimeError("Tidak ada teks yang berhasil ditranskripsi.")
        judul = (res.get("judul") or "").strip() or url
        db.update_media(mid, status="selesai", judul=judul, isi=isi,
                        pesan=f"Selesai via {res.get('metode', '')}")
    except Exception as exc:
        log.exception("Gagal transkripsi YouTube media id=%s", mid)
        db.update_media(mid, status="gagal", pesan=str(exc)[:300])


@app.route("/media/youtube", methods=["POST"])
def media_youtube():
    url = (request.form.get("link") or "").strip()
    if not url:
        flash("Link YouTube tidak boleh kosong.", "error")
        return redirect(url_for("media_page"))
    if not is_youtube_url(url):
        flash("Link bukan URL YouTube yang valid.", "error")
        return redirect(url_for("media_page"))

    mid = db.add_media(jenis="youtube", judul="(memproses…)",
                       link_url=url, status="menunggu",
                       pesan="Dalam antrean. Transkripsi berjalan di latar belakang.")
    threading.Thread(target=_proses_youtube_background,
                     args=(mid, url), daemon=True).start()
    flash("✅ Transkripsi YouTube dimulai di latar belakang. Cek status di daftar.")
    return redirect(url_for("media_page"))


@app.route("/media/file", methods=["POST"])
def media_file():
    f = request.files.get("file")
    if f is None or not (f.filename or "").strip():
        flash("Pilih file terlebih dahulu.", "error")
        return redirect(url_for("media_page"))

    try:
        path, original = save_upload(f, UPLOAD_DIR)
    except UnsupportedFileError as exc:
        flash(f"❌ {exc}", "error")
        return redirect(url_for("media_page"))

    try:
        isi = extract_text(path)
    except Exception as exc:
        try:
            os.remove(path)
        except OSError:
            pass
        flash(f"❌ Gagal mengekstrak teks: {exc}", "error")
        return redirect(url_for("media_page"))

    db.add_media(jenis="file", judul=original, isi=isi,
                 filename=original, filepath=path,
                 status="selesai", pesan="Ekstraksi teks selesai.")
    if isi.strip():
        flash(f"✅ File '{original}' disimpan & teks berhasil diekstrak.")
    else:
        flash(f"⚠️ File '{original}' disimpan, tapi tidak ada teks yang bisa diekstrak.")
    return redirect(url_for("media_page"))


@app.route("/media/<int:mid>/file")
def media_file_download(mid: int):
    m = db.get_media(mid)
    if not m or not m.get("filepath") or not os.path.isfile(m["filepath"]):
        flash("File asli tidak ditemukan.", "error")
        return redirect(url_for("media_page"))
    return send_file(m["filepath"], as_attachment=True,
                     download_name=m.get("filename") or os.path.basename(m["filepath"]))


@app.route("/media/<int:mid>/delete", methods=["POST"])
def media_delete(mid: int):
    m = db.get_media(mid)
    if m and m.get("filepath") and os.path.isfile(m["filepath"]):
        try:
            os.remove(m["filepath"])
        except OSError:
            pass
    db.delete_media(mid)
    flash("🗑️ Media dihapus.")
    return redirect(url_for("media_page"))


@app.route("/media/<int:mid>/status")
def media_status(mid: int):
    m = db.get_media(mid)
    if not m:
        return jsonify({"ok": False, "error": "not found"}), 404
    return jsonify({"ok": True, "status": m.get("status", ""),
                    "pesan": m.get("pesan", "")})


# ------------------------------------------------------------------ #
# Ekspor TXT / PDF
# ------------------------------------------------------------------ #
def _export_txt() -> str:
    buf = io.StringIO()
    buf.write("VOICE STUDIO - EKSPOR DATA\n")
    buf.write(f"Diekspor: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    buf.write("=" * 50 + "\n\n=== CATATAN ===\n")
    for c in db.list_catatan():
        buf.write(f"[{c['id']}] {c['judul'] or '(tanpa judul)'}\n")
        buf.write(f"  Isi: {c['isi']}\n  Tag: {c['tag'] or '-'}\n\n")
    buf.write("\n=== JADWAL ===\n")
    for j in db.list_jadwal():
        buf.write(f"[{j['id']}] {j['tanggal']} {j['jam_mulai'] or '--:--'}  {j['judul']}\n")
        buf.write(f"  Lokasi: {j.get('lokasi') or '-'}\n\n")
    buf.write("\n=== MEDIA (YOUTUBE & FILE) ===\n")
    for m in db.list_media():
        buf.write(f"[{m['id']}] {m['judul'] or '(tanpa judul)'}  [{m['jenis']}/{m['status']}]\n")
        if m.get("link_url"):
            buf.write(f"  Sumber: {m['link_url']}\n")
        if m.get("filename"):
            buf.write(f"  File: {m['filename']}\n")
        if m.get("isi"):
            buf.write(f"  Isi: {m['isi'][:500]}\n\n")
    return buf.getvalue()


def _export_pdf(path: str) -> None:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    catatans = db.list_catatan()
    jadwals = db.list_jadwal()
    medias = db.list_media()
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 9, "VOICE STUDIO - EKSPOR DATA", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 6, f"Diekspor: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 13)
    pdf.multi_cell(0, 7, f"CATATAN ({len(catatans)})", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    for c in catatans:
        pdf.multi_cell(0, 5, "[" + str(c["id"]) + "] " + _sanitasi_latin(c["judul"] or "(tanpa judul)"),
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.multi_cell(0, 5, "   " + _sanitasi_latin(c["isi"]),
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 13)
    pdf.multi_cell(0, 7, f"JADWAL ({len(jadwals)})", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    for j in jadwals:
        pdf.multi_cell(0, 5, f"[{j['id']}] {j['tanggal']} {j['jam_mulai'] or '--:--'}  "
                             f"{_sanitasi_latin(j['judul'])}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if j.get("lokasi"):
            pdf.multi_cell(0, 5, "   Lokasi: " + _sanitasi_latin(j["lokasi"]),
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 13)
    pdf.multi_cell(0, 7, f"MEDIA ({len(medias)})", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    for m in medias:
        pdf.multi_cell(0, 5, f"[{m['id']}] {_sanitasi_latin(m['judul'] or '(tanpa judul)')}  "
                             f"[{m['jenis']}/{m['status']}]",
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if m.get("link_url"):
            pdf.multi_cell(0, 5, "   Sumber: " + _sanitasi_latin(m["link_url"]),
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if m.get("filename"):
            pdf.multi_cell(0, 5, "   File: " + _sanitasi_latin(m["filename"]),
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if m.get("isi"):
            pdf.multi_cell(0, 5, "   " + _sanitasi_latin(m["isi"][:500]),
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)
    pdf.output(path)


@app.route("/ekspor/<fmt>")
def ekspor(fmt: str):
    if fmt == "txt":
        data = _export_txt().encode("utf-8")
        return send_file(io.BytesIO(data), as_attachment=True,
                         download_name="voice_studio_ekspor.txt",
                         mimetype="text/plain")
    if fmt == "pdf":
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
        tmp.close()
        try:
            _export_pdf(tmp.name)
            return send_file(tmp.name, as_attachment=True,
                             download_name="voice_studio_ekspor.pdf",
                             mimetype="application/pdf")
        finally:
            try:
                os.remove(tmp.name)
            except OSError:
                pass
    return redirect(url_for("dashboard"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5001"))
    host = os.environ.get("HOST", "0.0.0.0")
    debug = os.environ.get("DEBUG", "").lower() in ("1", "true", "yes", "on")
    # Mikrofon di browser butuh "secure context" (HTTPS atau localhost).
    # Untuk diakses dari tablet via HTTP LAN, aktifkan SSL=1 (sertifikat mandiri).
    ssl = os.environ.get("SSL", "").lower() in ("1", "true", "yes", "on")
    ssl_ctx = None
    if ssl:
        cert = os.environ.get("SSL_CERT", os.path.join(BASE_DIR, "web", "cert.pem"))
        key = os.environ.get("SSL_KEY", os.path.join(BASE_DIR, "web", "key.pem"))
        ssl_ctx = (cert, key)
    scheme = "https" if ssl else "http"
    print(f"🌐 Voice Studio web app: {scheme}://{host}:{port}")
    app.run(debug=debug, host=host, port=port,
            ssl_context=ssl_ctx, use_reloader=False)