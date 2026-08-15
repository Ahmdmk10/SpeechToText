"""Unit test: DateParser — ekstraksi tanggal/jam Bahasa Indonesia."""

import unittest
from datetime import date, time

from core.nlp.date_parser import parse_schedule, parse_note, _find_date, _find_time


class TestFindDate(unittest.TestCase):
    def test_hari_ini(self) -> None:
        today = date(2026, 8, 15)
        d, rest = _find_date("hari ini ada rapat", today)
        self.assertEqual(d, today)

    def test_besok(self) -> None:
        today = date(2026, 8, 15)
        d, rest = _find_date("besok meeting", today)
        self.assertEqual(d, date(2026, 8, 16))

    def test_lusa(self) -> None:
        today = date(2026, 8, 15)
        d, rest = _find_date("lusa acara keluarga", today)
        self.assertEqual(d, date(2026, 8, 17))

    def test_hari_kerja(self) -> None:
        # 15 Aug 2026 adalah Sabtu (weekday 5)
        today = date(2026, 8, 15)
        d, rest = _find_date("senin", today)  # senin depan = 0
        self.assertEqual(d, date(2026, 8, 17))  # Monday after Sat = +2


class TestFindTime(unittest.TestCase):
    def test_jam_digit(self) -> None:
        t, rest = _find_time("jam 14:30")
        self.assertEqual(t, time(14, 30))

    def test_jam_kata(self) -> None:
        t, rest = _find_time("jam dua siang")
        self.assertIsNotNone(t)
        self.assertEqual(t.hour, 14)  # 2 siang -> 14

    def test_pukul_tiga_sore(self) -> None:
        t, rest = _find_time("pukul 3 sore")
        self.assertEqual(t, time(15, 0))


class TestParseSchedule(unittest.TestCase):
    def test_rapat_senin_jam_2_siang(self) -> None:
        today = date(2026, 8, 15)  # Sabtu
        res = parse_schedule("rapat team Senin jam 2 siang", today)
        self.assertEqual(res.title, "Rapat team")
        self.assertEqual(res.date, date(2026, 8, 17))  # Senin
        self.assertEqual(res.time, time(14, 0))

    def test_jadwal_besok_pukul_sembilan_pagi(self) -> None:
        today = date(2026, 8, 15)
        res = parse_schedule("meeting proyek besok pukul sembilan pagi", today)
        self.assertEqual(res.date, date(2026, 8, 16))
        self.assertEqual(res.time, time(9, 0))

    def test_belanja_tanggal_20_maret(self) -> None:
        today = date(2026, 8, 15)
        res = parse_schedule("belanja tanggal 20 maret jam 3 sore", today)
        # Maret 2027 (sudah lewat tahun ini)
        self.assertEqual(res.date.year, 2027)
        self.assertEqual(res.date.month, 3)
        self.assertEqual(res.date.day, 20)
        self.assertEqual(res.time, time(15, 0))

    def test_di_kantor(self) -> None:
        res = parse_schedule("rapat Senin jam 2 siang di kantor",
                             date(2026, 8, 15))
        self.assertEqual(res.location, "kantor")

    def test_empty_text(self) -> None:
        res = parse_schedule("")
        self.assertIsNotNone(res.error)


class TestParseNote(unittest.TestCase):
    def test_catat_ide(self) -> None:
        res = parse_note("catat ide membuat aplikasi")
        self.assertEqual(res.title, "Ide membuat aplikasi")
        self.assertEqual(res.description, "ide membuat aplikasi")

    def test_tulis_catatan(self) -> None:
        res = parse_note("tulis catatan tentang python")
        self.assertIn("python", res.description)

    def test_polosan(self) -> None:
        res = parse_note("belajar machine learning hari ini")
        self.assertEqual(res.title, "Belajar machine learning hari ini")


if __name__ == "__main__":
    unittest.main()