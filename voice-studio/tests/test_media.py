"""Unit test: Database media CRUD + helper fitur Media (YouTube & file)."""

import os
import tempfile
import unittest

from core.storage.database import Database
from core.media.youtube import is_youtube_url
from core.media.files import (
    ALLOWED_EXTENSIONS,
    UnsupportedFileError,
    extract_text,
    save_upload,
)


class TestMediaDatabase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        self.db_path = self.tmp.name
        self.tmp.close()
        self.db = Database(self.db_path)

    def tearDown(self) -> None:
        self.db.close()
        os.unlink(self.db_path)

    def test_add_and_list_media(self) -> None:
        self.db.add_media("youtube", judul="Video A", isi="teks",
                          link_url="https://youtube.com/watch?v=abc")
        items = self.db.list_media()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["jenis"], "youtube")
        self.assertEqual(items[0]["status"], "selesai")

    def test_add_file_media(self) -> None:
        self.db.add_media("file", judul="makalah.pdf", isi="isi pdf",
                          filename="makalah.pdf", filepath="/tmp/x.pdf")
        m = self.db.get_media(1)
        self.assertIsNotNone(m)
        self.assertEqual(m["filename"], "makalah.pdf")

    def test_update_and_delete_media(self) -> None:
        mid = self.db.add_media("youtube", judul="x", status="menunggu")
        self.assertTrue(self.db.update_media(mid, status="selesai", isi="hasil"))
        m = self.db.get_media(mid)
        self.assertEqual(m["status"], "selesai")
        self.assertEqual(m["isi"], "hasil")
        self.assertTrue(self.db.delete_media(mid))
        self.assertIsNone(self.db.get_media(mid))

    def test_filter_jenis(self) -> None:
        self.db.add_media("youtube", judul="v")
        self.db.add_media("file", judul="f")
        self.assertEqual(len(self.db.list_media(jenis="file")), 1)
        self.assertEqual(len(self.db.list_media(jenis="youtube")), 1)


class TestYoutubeUrl(unittest.TestCase):
    def test_valid_urls(self) -> None:
        valid = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://www.youtube.com/live/dQw4w9WgXcQ",
            "http://youtu.be/dQw4w9WgXcQ",
        ]
        for url in valid:
            self.assertTrue(is_youtube_url(url), msg=url)

    def test_invalid_urls(self) -> None:
        invalid = ["", "https://google.com", "youtube.com/watch?v=x",
                   "https://vimeo.com/123", "not a url"]
        for url in invalid:
            self.assertFalse(is_youtube_url(url), msg=url)


class FakeFileStorage:
    """Tiruan objek flask FileStorage untuk uji save_upload."""

    def __init__(self, filename: str, content: bytes) -> None:
        self.filename = filename
        self._content = content

    def save(self, path: str) -> None:
        with open(path, "wb") as f:
            f.write(self._content)


class TestFilesExtract(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.mkdtemp()

    def tearDown(self) -> None:
        for name in os.listdir(self.tmp_dir):
            os.remove(os.path.join(self.tmp_dir, name))
        os.rmdir(self.tmp_dir)

    def test_allowed_extensions(self) -> None:
        for ext in (".pdf", ".docx", ".doc", ".pptx", ".txt", ".md"):
            self.assertIn(ext, ALLOWED_EXTENSIONS)

    def test_extract_txt(self) -> None:
        path = os.path.join(self.tmp_dir, "catatan.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("  Halo dunia!  ")
        self.assertEqual(extract_text(path), "Halo dunia!")

    def test_extract_txt_utf8(self) -> None:
        path = os.path.join(self.tmp_dir, "indo.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("Materi kuliah: Kecerdasan Buatan")
        self.assertIn("Kecerdasan Buatan", extract_text(path))

    def test_extract_unsupported_raises(self) -> None:
        path = os.path.join(self.tmp_dir, "data.bin")
        with open(path, "wb") as f:
            f.write(b"\x00\x01\x02")
        with self.assertRaises(UnsupportedFileError):
            extract_text(path)

    def test_save_upload_and_nama_aman(self) -> None:
        fs = FakeFileStorage("../../etc/../catatan  saya.txt", b"isi")
        dest, original = save_upload(fs, self.tmp_dir)
        self.assertTrue(os.path.isfile(dest))
        self.assertEqual(original, "catatan  saya.txt")
        self.assertNotIn(" ", os.path.basename(dest))
        self.assertNotIn("..", os.path.basename(dest))
        with open(dest, "rb") as f:
            self.assertEqual(f.read(), b"isi")

    def test_save_upload_ekstensi_ditolak(self) -> None:
        fs = FakeFileStorage("malware.exe", b"x")
        with self.assertRaises(UnsupportedFileError):
            save_upload(fs, self.tmp_dir)

    def test_save_upload_max_bytes(self) -> None:
        fs = FakeFileStorage("file.txt", b"x" * 20)
        with self.assertRaises(UnsupportedFileError):
            save_upload(fs, self.tmp_dir, max_bytes=10)


if __name__ == "__main__":
    unittest.main()
