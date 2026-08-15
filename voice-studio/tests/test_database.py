"""Unit test: Database — SQLite CRUD untuk jadwal & catatan."""

import os
import tempfile
import unittest
from datetime import date

from core.storage.database import Database


class TestDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        self.db_path = self.tmp.name
        self.tmp.close()
        self.db = Database(self.db_path)

    def tearDown(self) -> None:
        self.db.close()
        os.unlink(self.db_path)

    def test_add_and_list_jadwal(self) -> None:
        self.db.add_jadwal("Meeting", date(2026, 9, 1), "10:00", "Kantor")
        items = self.db.list_jadwal()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["judul"], "Meeting")
        self.assertEqual(items[0]["tanggal"], "2026-09-01")

    def test_add_and_get_jadwal(self) -> None:
        id_ = self.db.add_jadwal("Test", date(2026, 8, 30))
        item = self.db.get_jadwal(id_)
        self.assertIsNotNone(item)
        self.assertEqual(item["judul"], "Test")

    def test_update_jadwal(self) -> None:
        id_ = self.db.add_jadwal("Old", date(2026, 8, 30))
        self.db.update_jadwal(id_, judul="New")
        item = self.db.get_jadwal(id_)
        self.assertEqual(item["judul"], "New")

    def test_delete_jadwal(self) -> None:
        id_ = self.db.add_jadwal("Del", date(2026, 8, 30))
        self.assertTrue(self.db.delete_jadwal(id_))
        self.assertIsNone(self.db.get_jadwal(id_))

    def test_filter_by_date(self) -> None:
        self.db.add_jadwal("A", date(2026, 8, 1))
        self.db.add_jadwal("B", date(2026, 8, 15))
        items = self.db.list_jadwal(from_date=date(2026, 8, 10))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["judul"], "B")

    def test_add_and_list_catatan(self) -> None:
        self.db.add_catatan("Catatan 1", "Isi catatan pertama")
        self.db.add_catatan("Catatan 2", "Isi catatan kedua", "python")
        items = self.db.list_catatan()
        self.assertEqual(len(items), 2)

    def test_search_catatan(self) -> None:
        self.db.add_catatan("Python", "Belajar Python")
        self.db.add_catatan("Javascript", "Belajar JS")
        items = self.db.list_catatan(search="Python")
        self.assertEqual(len(items), 1)

    def test_update_catatan(self) -> None:
        id_ = self.db.add_catatan("Lama", "isi lama")
        self.db.update_catatan(id_, judul="Baru", isi="isi baru")
        item = self.db.get_catatan(id_)
        self.assertEqual(item["judul"], "Baru")
        self.assertEqual(item["isi"], "isi baru")

    def test_delete_catatan(self) -> None:
        id_ = self.db.add_catatan("Hapus ini", "test")
        self.assertTrue(self.db.delete_catatan(id_))
        self.assertIsNone(self.db.get_catatan(id_))

    def test_settings(self) -> None:
        self.db.set_setting("mode_fokus", "aktif")
        self.assertEqual(self.db.get_setting("mode_fokus"), "aktif")
        self.assertEqual(self.db.get_setting("nonexistent", "default"), "default")


if __name__ == "__main__":
    unittest.main()