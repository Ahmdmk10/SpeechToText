
"""
Database — SQLite (utama, offline-first) + sync opsional ke Supabase.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from datetime import date, datetime
from typing import Any, Optional

log = logging.getLogger(__name__)

_DEFAULT_DB = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "voice_studio.db"
)


class Database:
    """SQLite sebagai sumber utama, dengan opsi sync background ke Supabase."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        supabase_url: Optional[str] = None,
        supabase_key: Optional[str] = None,
    ) -> None:
        self.db_path = db_path or _DEFAULT_DB
        self._local = threading.local()
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._init_schema()

        self._sync_client = None
        supabase_url = supabase_url or os.environ.get("SUPABASE_URL")
        supabase_key = supabase_key or os.environ.get("SUPABASE_KEY")
        if supabase_url and supabase_key:
            try:
                from supabase import create_client
                self._sync_client = create_client(supabase_url, supabase_key)
                log.info("Supabase sync aktif")
            except Exception as exc:
                log.warning("Supabase sync gagal diinisialisasi: %s", exc)

    @property
    def conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn.execute("PRAGMA foreign_keys=ON")
        return self._local.conn

    def _init_schema(self) -> None:
        with self._lock:
            c = self.conn.cursor()
            c.executescript("""
                CREATE TABLE IF NOT EXISTS jadwal (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    judul       TEXT    NOT NULL,
                    deskripsi   TEXT    DEFAULT '',
                    tanggal     TEXT    NOT NULL,
                    jam_mulai   TEXT    DEFAULT '',
                    jam_selesai TEXT    DEFAULT '',
                    lokasi      TEXT    DEFAULT '',
                    penting     INTEGER DEFAULT 0,
                    dibuat_at   TEXT    DEFAULT (datetime('now','localtime')),
                    synced      INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS catatan (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    judul       TEXT    DEFAULT '',
                    isi         TEXT    NOT NULL DEFAULT '',
                    tag         TEXT    DEFAULT '',
                    dibuat_at   TEXT    DEFAULT (datetime('now','localtime')),
                    diubah_at   TEXT    DEFAULT (datetime('now','localtime')),
                    synced      INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT
                );
                CREATE TABLE IF NOT EXISTS media (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    jenis     TEXT    NOT NULL,          -- 'youtube' | 'file'
                    judul     TEXT    DEFAULT '',
                    isi       TEXT    DEFAULT '',        -- teks hasil transkrip/ekstraksi
                    link_url  TEXT    DEFAULT '',
                    filename  TEXT    DEFAULT '',
                    filepath  TEXT    DEFAULT '',        -- path file asli yang disimpan
                    status    TEXT    DEFAULT 'selesai', -- menunggu | proses | selesai | gagal
                    pesan     TEXT    DEFAULT '',
                    dibuat_at TEXT    DEFAULT (datetime('now','localtime'))
                );
            """)
            self.conn.commit()

    def _sync_background(self, table: str, data: dict) -> None:
        if self._sync_client is None:
            return

        def _do_sync():
            try:
                self._sync_client.table(table).insert(data).execute()
            except Exception as exc:
                log.warning("Sync ke Supabase gagal (data tetap aman di lokal): %s", exc)

        threading.Thread(target=_do_sync, daemon=True).start()

    def add_jadwal(
        self, judul: str, tanggal: date,
        jam_mulai: Optional[str] = None,
        lokasi: Optional[str] = None,
        deskripsi: str = "",
    ) -> int:
        with self._lock:
            c = self.conn.cursor()
            c.execute(
                "INSERT INTO jadwal (judul, tanggal, jam_mulai, lokasi, deskripsi) "
                "VALUES (?, ?, ?, ?, ?)",
                (judul, tanggal.isoformat(), jam_mulai or "", lokasi or "", deskripsi),
            )
            self.conn.commit()
            new_id = c.lastrowid

        self._sync_background("jadwal", {
            "judul": judul, "tanggal": tanggal.isoformat(),
            "jam_mulai": jam_mulai or "", "lokasi": lokasi or "",
            "deskripsi": deskripsi,
        })
        return new_id

    def list_jadwal(
        self, from_date: Optional[date] = None,
        to_date: Optional[date] = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM jadwal WHERE 1=1"
        params: list[str] = []
        if from_date:
            query += " AND tanggal >= ?"
            params.append(from_date.isoformat())
        if to_date:
            query += " AND tanggal <= ?"
            params.append(to_date.isoformat())
        query += " ORDER BY tanggal, jam_mulai"
        return [dict(r) for r in self.conn.execute(query, params).fetchall()]

    def get_jadwal(self, id: int) -> Optional[dict[str, Any]]:
        row = self.conn.execute("SELECT * FROM jadwal WHERE id=?", (id,)).fetchone()
        return dict(row) if row else None

    def update_jadwal(self, id: int, **fields: Any) -> bool:
        if not fields:
            return False
        sets = ", ".join(f"{k}=?" for k in fields)
        vals = list(fields.values()) + [id]
        with self._lock:
            cur = self.conn.execute(f"UPDATE jadwal SET {sets} WHERE id=?", vals)
            self.conn.commit()
            return cur.rowcount > 0

    def delete_jadwal(self, id: int) -> bool:
        with self._lock:
            cur = self.conn.execute("DELETE FROM jadwal WHERE id=?", (id,))
            self.conn.commit()
            return cur.rowcount > 0

    def add_catatan(self, judul: str, isi: str = "", tag: str = "") -> int:
        with self._lock:
            cur = self.conn.execute(
                "INSERT INTO catatan (judul, isi, tag) VALUES (?, ?, ?)",
                (judul, isi, tag),
            )
            self.conn.commit()
            new_id = cur.lastrowid

        self._sync_background("catatan", {
            "judul": judul, "isi": isi, "tag": tag,
        })
        return new_id

    def list_catatan(
        self, search: Optional[str] = None, tag: Optional[str] = None
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM catatan WHERE 1=1"
        params: list[str] = []
        if search:
            query += " AND (judul LIKE ? OR isi LIKE ?)"
            params.extend([f"%{search}%", f"%{search}%"])
        if tag:
            query += " AND tag LIKE ?"
            params.append(f"%{tag}%")
        query += " ORDER BY diubah_at DESC, dibuat_at DESC"
        return [dict(r) for r in self.conn.execute(query, params).fetchall()]

    def get_catatan(self, id: int) -> Optional[dict[str, Any]]:
        row = self.conn.execute("SELECT * FROM catatan WHERE id=?", (id,)).fetchone()
        return dict(row) if row else None

    def update_catatan(self, id: int, **fields: Any) -> bool:
        if not fields:
            return False
        fields["diubah_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sets = ", ".join(f"{k}=?" for k in fields)
        vals = list(fields.values()) + [id]
        with self._lock:
            cur = self.conn.execute(f"UPDATE catatan SET {sets} WHERE id=?", vals)
            self.conn.commit()
            return cur.rowcount > 0

    def delete_catatan(self, id: int) -> bool:
        with self._lock:
            cur = self.conn.execute("DELETE FROM catatan WHERE id=?", (id,))
            self.conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Media — link YouTube + file (PDF/DOCX/PPTX/TXT)
    # ------------------------------------------------------------------
    def add_media(
        self,
        jenis: str,
        judul: str = "",
        isi: str = "",
        link_url: str = "",
        filename: str = "",
        filepath: str = "",
        status: str = "selesai",
        pesan: str = "",
    ) -> int:
        with self._lock:
            cur = self.conn.execute(
                "INSERT INTO media (jenis, judul, isi, link_url, filename, filepath, status, pesan) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (jenis, judul, isi, link_url, filename, filepath, status, pesan),
            )
            self.conn.commit()
            return cur.lastrowid

    def list_media(
        self,
        search: Optional[str] = None,
        jenis: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM media WHERE 1=1"
        params: list[str] = []
        if search:
            query += " AND (judul LIKE ? OR isi LIKE ?)"
            params.extend([f"%{search}%", f"%{search}%"])
        if jenis:
            query += " AND jenis = ?"
            params.append(jenis)
        query += " ORDER BY dibuat_at DESC, id DESC LIMIT ?"
        params.append(str(limit))
        return [dict(r) for r in self.conn.execute(query, params).fetchall()]

    def get_media(self, id: int) -> Optional[dict[str, Any]]:
        row = self.conn.execute("SELECT * FROM media WHERE id=?", (id,)).fetchone()
        return dict(row) if row else None

    def update_media(self, id: int, **fields: Any) -> bool:
        if not fields:
            return False
        sets = ", ".join(f"{k}=?" for k in fields)
        vals = list(fields.values()) + [id]
        with self._lock:
            cur = self.conn.execute(f"UPDATE media SET {sets} WHERE id=?", vals)
            self.conn.commit()
            return cur.rowcount > 0

    def delete_media(self, id: int) -> bool:
        with self._lock:
            cur = self.conn.execute("DELETE FROM media WHERE id=?", (id,))
            self.conn.commit()
            return cur.rowcount > 0

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key=?", (key,)
        ).fetchone()
        return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
            self.conn.commit()

    def close(self) -> None:
        if hasattr(self._local, "conn") and self._local.conn:
            self._local.conn.close()
            self._local.conn = None