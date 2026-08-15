"""Unit test: Intent detection Bahasa Indonesia."""

import unittest
from core.nlp.intents import detect_intent, detect_confirmation


class TestIntents(unittest.TestCase):
    def test_tambah_jadwal(self) -> None:
        cases = [
            "tambah jadwal rapat senin jam 2",
            "jadwalkan meeting besok",
            "buat jadwal belanja tanggal 20",
            "reminder untuk bayar pajak",
        ]
        for c in cases:
            res = detect_intent(c)
            self.assertEqual(res.intent, "tambah_jadwal", msg=f"gagal: {c}")

    def test_tambah_catatan(self) -> None:
        cases = [
            "catat ide aplikasi baru",
            "tulis catatan tentang python",
            "buat catatan belajar AI",
            "note: beli susu besok",
        ]
        for c in cases:
            res = detect_intent(c)
            self.assertEqual(res.intent, "tambah_catatan", msg=f"gagal: {c}")

    def test_lihat_jadwal(self) -> None:
        for c in ["tampilkan jadwal besok", "lihat jadwal hari ini",
                   "jadwal apa saja"]:
            res = detect_intent(c)
            self.assertEqual(res.intent, "lihat_jadwal", msg=f"gagal: {c}")

    def test_hapus(self) -> None:
        for c in ["hapus jadwal rapat", "delete catatan", "hapus catatan"]:
            res = detect_intent(c)
            self.assertIn(res.intent, ("hapus_jadwal", "hapus_catatan"),
                          msg=f"gagal: {c}")

    def test_default(self) -> None:
        res = detect_intent("hari ini saya pergi ke pasar")
        self.assertEqual(res.intent, "tambah_catatan")

    def test_has_command_word(self) -> None:
        res = detect_intent("ada jadwal rapat")
        self.assertTrue(res.has_command_word)
        res2 = detect_intent("cuaca hari ini cerah")
        self.assertFalse(res2.has_command_word)


class TestConfirmation(unittest.TestCase):
    def test_yes(self) -> None:
        for c in ["ya", "ya simpan", "iya", "betul", "oke"]:
            self.assertTrue(detect_confirmation(c), msg=f"gagal: {c}")

    def test_no(self) -> None:
        for c in ["tidak", "jangan", "batal", "salah"]:
            self.assertEqual(detect_confirmation(c), False, msg=f"gagal: {c}")

    def test_neutral(self) -> None:
        self.assertIsNone(detect_confirmation("mungkin"))


if __name__ == "__main__":
    unittest.main()