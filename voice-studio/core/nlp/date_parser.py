"""
DateParser — ekstraksi tanggal, jam, lokasi, dan judul dari ujaran
Bahasa Indonesia untuk perintah "tambah jadwal".

Contoh input:
  "rapat team Senin jam 2 siang di kantor"
  "meeting proyek besok pukul sembilan pagi"
  "belanja tanggal 20 Maret jam 3 sore"

Strategi:
1. Deteksi & ekstrak jam → konversi ke 24h (pagi/siang/sore/malam).
2. Deteksi & ekstrak tanggal → "besok", "lusa", nama hari, "tanggal N [bulan]".
3. Sisa teks setelah jam & tanggal dihapus → judul.
4. "di XXX" atau "lokasi XXX" → lokasi.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, time
from typing import Optional


# Pemetaan nama hari (Indonesian → 0=Senin .. 6=Minggu)
_DAY_NAMES: dict[str, int] = {
    "senin": 0, "selasa": 1, "rabu": 2, "kamis": 3,
    "jumat": 4, "jum'at": 4, "sabtu": 5, "minggu": 6,
}

_BULAN_NAMES: dict[str, int] = {
    "januari": 1, "februari": 2, "maret": 3, "april": 4,
    "mei": 5, "juni": 6, "juli": 7, "agustus": 8,
    "september": 9, "oktober": 10, "november": 11, "desember": 12,
}

_NUM_WORDS: dict[str, int] = {
    "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
    "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9, "sepuluh": 10,
    "sebelas": 11, "dua belas": 12, "tiga belas": 13,
    "empat belas": 14, "lima belas": 15, "enam belas": 16,
    "tujuh belas": 17, "delapan belas": 18, "sembilan belas": 19,
    "dua puluh": 20, "dua puluh satu": 21, "dua puluh dua": 22,
    "dua puluh tiga": 23, "dua puluh empat": 24, "dua puluh lima": 25,
    "dua puluh enam": 26, "dua puluh tujuh": 27, "dua puluh delapan": 28,
    "dua puluh sembilan": 29,
}


@dataclass
class ParseResult:
    title: str = ""
    date: Optional[date] = None
    time: Optional[time] = None
    location: Optional[str] = None
    description: str = ""
    error: Optional[str] = None


def _next_weekday(from_date: date, target_wday: int) -> date:
    days_ahead = target_wday - from_date.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    return from_date + timedelta(days=days_ahead)


def _word_to_digit(s: str) -> str:
    """Ganti kata angka dengan digit untuk mempermudah parsing."""
    result = s
    for kata, val in sorted(_NUM_WORDS.items(), key=lambda x: -len(x[0].split())):
        result = re.sub(r'\b' + re.escape(kata) + r'\b', str(val), result)
    result = re.sub(r'\bsetengah\b', ':30', result)
    return result


def _adjust_hour(hr: int, period: str) -> int:
    if period == "pagi" and hr <= 11:
        return hr
    elif period == "siang":
        return hr if hr >= 12 else hr + 12
    elif period == "sore":
        return hr if hr >= 15 else hr + 12
    elif period == "malam":
        return hr if hr >= 18 else hr + 12
    return hr
# ------------------------------------------------------------------
def _find_date(text: str, today: Optional[date] = None) -> tuple[Optional[date], str]:
    """Cari ekspresi tanggal; return (date, sisa_teks)."""
    if today is None:
        today = date.today()
    t = text.strip()

    # "hari ini"
    if re.search(r'\bhari ini\b', t, re.I):
        return today, re.sub(r'\bhari ini\b', '', t, flags=re.I).strip()
    # "besok"
    if re.search(r'\bbesok\b', t, re.I):
        return today + timedelta(days=1), re.sub(r'\bbesok\b', '', t, flags=re.I).strip()
    # "lusa"
    if re.search(r'\blusa\b', t, re.I):
        return today + timedelta(days=2), re.sub(r'\blusa\b', '', t, flags=re.I).strip()

    # Nama hari: "Senin", "hari Senin", "Senin depan"
    for day_name, day_idx in _DAY_NAMES.items():
        if re.search(r'\b' + re.escape(day_name) + r'\b', t, re.I):
            next_day = _next_weekday(today, day_idx)
            if re.search(r'\b(depan|mendatang)\b', t, re.I):
                next_day += timedelta(days=7)
            cleaned = re.sub(r'\b(hari\s+)?' + re.escape(day_name) + r'\s*(depan|mendatang)?', '', t, flags=re.I).strip()
            return next_day, cleaned

    # "tanggal N [bulan]" atau "N [bulan]"
    m = re.search(
        r'(?:tanggal\s+)?(\d{1,2})\s*'
        r'(januari|februari|maret|april|mei|juni|juli|'
        r'agustus|september|oktober|november|desember)',
        t, re.I
    )
    if m:
        day = int(m.group(1))
        bulan_name = m.group(2).lower()
        bulan = _BULAN_NAMES.get(bulan_name, today.month)
        try:
            d = date(today.year, bulan, day)
            if d < today:
                d = date(today.year + 1, bulan, day)
            return d, t.replace(m.group(0), '').strip()
        except ValueError:
            pass
    return None, t


def _find_time(text: str) -> tuple[Optional[time], str]:
    """Cari ekspresi jam; return (time, sisa_teks)."""
    t = text.strip()
    if not t:
        return None, ""
    t = _word_to_digit(t)

    # Pola "HH:MM" atau "HH.MM"
    m = re.search(r'\b(\d{1,2})[:.](\d{2})\b', t)
    if m:
        hr, mn = int(m.group(1)), int(m.group(2))
        if 0 <= hr <= 24 and 0 <= mn <= 59:
            return time(hr % 24, mn), t.replace(m.group(0), '').strip()

    # Pola "(pukul|jam|kl) N [pagi/siang/sore/malam]"
    m = re.search(
        r'\b(pukul|jam|kl)\s+(\d{1,2})(?:\s*(:?\d{2}))?\s*(pagi|siang|sore|malam)?',
        t, re.I
    )
    if m:
        hr = int(m.group(2))
        mn = int(m.group(3)) if m.group(3) else 0
        period = (m.group(4) or "").lower()
        hr = _adjust_hour(hr, period)
        if 0 <= hr <= 24 and 0 <= mn <= 59:
            return time(hr % 24, mn), t.replace(m.group(0), '').strip()

    # Pola "N pagi", "N siang", dst (tanpa kata pukul/jam)
    m = re.search(r'\b(\d{1,2})\s*(pagi|siang|sore|malam)\b', t, re.I)
    if m:
        hr = int(m.group(1))
        period = m.group(2).lower()
        hr = _adjust_hour(hr, period)
        if 0 <= hr <= 24:
            return time(hr % 24, 0), t.replace(m.group(0), '').strip()

    return None, t


def _find_location(text: str) -> tuple[Optional[str], str]:
    """Cari lokasi dari teks (dimulai dengan 'di', 'di lokasi', 'tempat')."""
    m = re.search(
        r'\b(di|di lokasi|tempat|lokasi)\s+(.+?)(?:\s+(?:besok|hari|jam|pukul|tanggal)|$)',
        text, re.I
    )
    if m:
        loc = m.group(2).strip().rstrip('.')
        if loc and loc.lower() not in ('rumah', 'sana', 'sini', 'mana'):
            return loc, text.replace(m.group(0), '').strip()
    return None, text


def parse_schedule(text: str, today: Optional[date] = None) -> ParseResult:
    """Parse perintah tambah jadwal Bahasa Indonesia."""
    result = ParseResult()
    if not text or not text.strip():
        result.error = "Teks kosong"
        return result

    remainder = text.strip()

    # 1. Lokasi (hapus duluan supaya tidak ganggu parsing lain)
    loc, remainder = _find_location(remainder)
    result.location = loc

    # 2. Waktu
    t, remainder = _find_time(remainder)
    result.time = t

    # 3. Tanggal
    d, remainder = _find_date(remainder, today)
    result.date = d

    # 4. Judul = sisa teks, bersihkan kata perintah
    title = remainder.strip()
    for cmd in [
        "tambah jadwal", "tambahkan jadwal", "buat jadwal", "buatkan jadwal",
        "jadwalkan", "tambah agenda", "saya ingin", "tolong", "buatkan", "buat",
    ]:
        title = re.sub(r'\b' + re.escape(cmd) + r'\b', '', title, flags=re.I)

    title = re.sub(r'\s+', ' ', title).strip()
    result.title = title.capitalize() if title else "Tanpa judul"

    return result


def parse_note(text: str) -> ParseResult:
    """Parse perintah catatan — judul opsional, isi = teks."""
    remainder = text.strip()
    for cmd in [
        "catat", "catatan", "tulis", "tuliskan", "buat catatan",
        "buatkan catatan", "tambah catatan", "ide", "note",
    ]:
        if remainder.lower().startswith(cmd):
            remainder = remainder[len(cmd):].strip()
            break
        if re.search(r'\b' + re.escape(cmd) + r'\b', remainder, re.I):
            remainder = re.sub(r'\b' + re.escape(cmd) + r'\b', '', remainder, flags=re.I).strip()
            break

    words = remainder.split()
    title = " ".join(words[:8]).capitalize() if words else "Catatan baru"
    return ParseResult(title=title, description=remainder)