"""
Intent detection — mengenali MAKSUD ujaran dalam Bahasa Indonesia.

Pola: kecocokan kata kunci dengan prioritas berjenjang, karena kalimat
perintah bisa berlapis:
    "hapus jadwal rapat besok"   -> hapus_jadwal
    "tampilkan jadwal besok"     -> tampilkan_jadwal
    "tambah jadwal rapat besok"  -> tambah_jadwal
    "catat ide ..."              -> tambah_catatan

Jika tidak ada kata kunci sama sekali, hasil `default_mode` (biasanya
"catatan bebas") dipakai — user tidak perlu hafal perintah.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# Urut dari yang paling spesifik -> umum. Item pertama yang cocok MENANG.
INTENT_RULES: "list[tuple[str, list[str]]]" = [
    ("hapus_jadwal", [
        "hapus jadwal", "delete jadwal", "hapus agenda", "batal jadwal",
        "hapus acara", "batalkan jadwal",
    ]),
    ("hapus_catatan", [
        "hapus catatan", "delete catatan", "hapus not", "hapus note",
    ]),
    ("lihat_jadwal", [
        "tampilkan jadwal", "lihat jadwal", "tampilkan agenda", "lihat agenda",
        "jadwal apa", "show jadwal", "buka jadwal", "cek jadwal",
    ]),
    ("lihat_catatan", [
        "tampilkan catatan", "lihat catatan", "buka catatan", "search catatan",
        "cari catatan", "show catatan",
    ]),
    ("tambah_jadwal", [
        "tambah jadwal", "tambahkan jadwal", "buatkan jadwal", "buat jadwal",
        "jadwalkan", "tambah agenda", "buat agenda", "tambah acara",
        "buat acara", "set reminder", "set pengingat", "pengingat",
        "ingatkan saya", "reminder", "jadwal untuk", "jadwal rapat",
    ]),
    ("tambah_catatan", [
        "catat", "catatan", "catatkan", "tulis catatan", "tuliskan",
        "buat catatan", "buatkan catatan", "tambah catatan", "note",
        "notebook", "ide", "tulis ide", "simpan catatan",
    ]),
]


@dataclass
class IntentResult:
    intent: str
    matched_keyword: Optional[str]
    has_command_word: bool      # True bila teks mengandung kata perintah sama sekali
    text: str


# Kata-kata umum yang menandakan ada upaya perintah (untuk `has_command_word`)
_COMMAND_WORDS = {
    "jadwal", "agenda", "acara", "catatan", "catat", "hapus", "delete",
    "tampilkan", "lihat", "tambah", "buat", "buatkan", "tambahkan",
    "jadwalkan", "reminder", "pengingat", "note", "notebook", "tulis",
    "tuliskan", "set", "cari", "buka", "show",
}


def detect_intent(text: str, default_mode: str = "tambah_catatan") -> IntentResult:
    """Deteksi intent dari satu kalimat (case-insensitive)."""
    normalized = text.lower().strip()
    normalized = re.sub(r"[\"']", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized)

    for intent, keywords in INTENT_RULES:
        for kw in keywords:
            if kw in normalized:
                return IntentResult(
                    intent=intent,
                    matched_keyword=kw,
                    has_command_word=bool(normalized),
                    text=text,
                )

    has_cmd = any(w in normalized for w in _COMMAND_WORDS)
    return IntentResult(
        intent=default_mode,
        matched_keyword=None,
        has_command_word=has_cmd,
        text=text,
    )


def detect_confirmation(text: str) -> Optional[bool]:
    """Apakah ujaran = "ya/betul/simpan" (True) atau "tidak/batal" (False)."""
    t = text.lower().strip()
    # Gunakan split untuk pencocokan kata utuh
    words = set(t.split())
    if words & {"ya", "betul", "benar", "simpan", "iya", "yup", "ok", "oke", "setuju", "y", "yes"}:
        return True
    if words & {"tidak", "jangan", "batal", "kagak", "nggak", "nope", "bukan", "salah", "skip", "ulang", "no"}:
        return False
    return None