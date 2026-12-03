import unittest

from utils.phone import normalize_tr_mobile


class TurkishMobileNormalizationTests(unittest.TestCase):
    def test_normalizes_supported_mobile_formats(self):
        for phone in (
            "0532 111 22 33",
            "+90 532 111 22 33",
            "00905321112233",
            "5321112233",
        ):
            with self.subTest(phone=phone):
                self.assertEqual(normalize_tr_mobile(phone), "5321112233")

    def test_rejects_invalid_numbers(self):
        for phone in (None, "", "0212 111 22 33", "532111223", "9053211122334"):
            with self.subTest(phone=phone):
                self.assertIsNone(normalize_tr_mobile(phone))
