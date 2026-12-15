import os
import re
import unittest

import pandas as pd

from recallguard import extract

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def one(function, text):
    """Runs a column function on a one-row Series and returns the single value (None if missing)."""
    value = function(pd.Series([text], dtype=extract.TEXT)).iloc[0]
    return None if pd.isna(value) else value


def lots(text):
    return extract.lots(pd.Series([text], dtype=extract.TEXT))


class TestText(unittest.TestCase):
    def test_invisible_marks_and_quotes(self):
        text = "“B-Good” adlı ürünün “‪25060899‬”  nolu"
        self.assertEqual(one(extract.normalize_text, text), '"B-Good" adlı ürünün "25060899" nolu')

    def test_doubled_quotes(self):
        self.assertEqual(one(extract.normalize_text, 'olduğu ""Immutect" adlı'), 'olduğu "Immutect" adlı')

    def test_fold_and_upper_turkish(self):
        self.assertEqual(one(extract.fold, "1. SINIF B"), "1. sinif b")
        self.assertEqual(one(extract.fold, "İlaç Takip Sistemi"), "ilac takip sistemi")
        self.assertEqual(one(extract.turkish_upper, "ilaç geri çekme"), "İLAÇ GERİ ÇEKME")

    def test_whole_column_at_once(self):
        texts = pd.Series(["1. Sınıf B seviyesinde", "1.sınıf A seviyesinde", "2. sınıf B", "no class here"])
        self.assertEqual(extract.recall_class(texts).tolist()[:3], ["1B", "1A", "2B"])
        self.assertTrue(pd.isna(extract.recall_class(texts).iloc[3]))


class TestFields(unittest.TestCase):
    def test_last_class_is_the_decision(self):
        self.assertEqual(one(extract.recall_class, "1. Sınıf B ... duyurulmuştu. Yeni karar: 1. sınıf A"), "1A")

    def test_cancellation_checked_before_recall(self):
        text = "geri çekme işlemi uygulandığı duyurulmuştu. ... uygulanan geri çekme işlemi iptal edilmiştir."
        self.assertEqual(one(extract.action, text), "RECALL_CANCELLED")

    def test_company_and_key(self):
        names = extract.company(pd.Series(["Koçak Farma İlaç ve Kimya San. A.Ş.'nin ruhsatına sahip olduğu X",
                                           "Koçak Farma İlaç ve Kimya Sanayi A.Ş.' nin ruhsatına sahip olduğu Y"]))
        keys = extract.company_key(names)
        self.assertEqual(keys.tolist(), ["KOÇAK FARMA İLAÇ KİMYA"] * 2)

    def test_company_suffix_inside_a_word(self):
        name = one(extract.company, "Üçler Kimyevi Maddeleri - Mesut TAŞYUMRUK adlı firma tarafından piyasaya arz")
        self.assertEqual(name, "Üçler Kimyevi Maddeleri - Mesut TAŞYUMRUK")

    def test_most_common_spelling(self):
        keys = pd.Series(["A", "A", "A", "B"])
        names = pd.Series(["A San. A.Ş.", "A Sanayi A.Ş.", "A Sanayi A.Ş.", "B Ltd."])
        self.assertEqual(extract.most_common_spelling(keys, names).tolist(),
                         ["A Sanayi A.Ş.", "A Sanayi A.Ş.", "A Sanayi A.Ş.", "B Ltd."])

    def test_expiry_formats(self):
        parsed = extract.parse_expiry(pd.Series(["04.2027", "02/2028", "23.03.2028", "13.2027", "31.04.2027", None]))
        self.assertEqual(parsed.dt.strftime("%Y-%m-%d").tolist()[:3], ["2027-04-30", "2028-02-29", "2028-03-23"])
        self.assertEqual(parsed.isna().tolist()[3:], [True, True, True])

    def test_date_from_url(self):
        found = extract.date_from_url(pd.Series(["https://x/duyuru/ilac-geri-cekme-13122023115058",
                                                 "https://x/duyuru/kamuoyunun-dikkatine-9"]))
        self.assertEqual(found.iloc[0], pd.Timestamp(2023, 12, 13))
        self.assertTrue(pd.isna(found.iloc[1]))


class TestLots(unittest.TestCase):
    def test_several_lots_with_expiry(self):
        found = lots('"Kyprolis 60 mg" adlı ürünün 1183722A (SKT:04.2027), 1192028A (SKT:09.2027) ve '
                     '1190573A (S.K.T: 10/2027) partilerine')
        self.assertEqual(found["lot"].tolist(), ["1183722A", "1192028A", "1190573A"])
        self.assertEqual(found["expiry_text"].iloc[2], "10/2027")
        self.assertEqual(found["product"].iloc[0], "Kyprolis 60 mg")

    def test_each_lot_gets_its_own_product(self):
        found = lots('"Alfa 5 mg" adlı ürünün A12345 (SKT:01.2027) partisine, "Beta 10 mg" adlı ürünün '
                     'B67890 (SKT:02.2027) partisine')
        self.assertEqual(dict(zip(found["lot"], found["product"])), {"A12345": "Alfa 5 mg", "B67890": "Beta 10 mg"})

    def test_lots_without_expiry(self):
        found = lots('"Dotarem" adlı ürünün 21GD006A01 ve 21GD054C01 parti numaralılarına')
        self.assertEqual(found["lot"].tolist(), ["21GD006A01", "21GD054C01"])

    def test_quoted_lot_with_later_expiry(self):
        found = lots('"Sivrisinek Kovucu" adlı ürünün "25060899" nolu serisinin (Son Kullanma Tarihi: 06.2027)')
        self.assertEqual(found[["lot", "expiry_text", "product"]].values.tolist(),
                         [["25060899", "06.2027", "Sivrisinek Kovucu"]])

    def test_barcode_is_not_a_lot(self):
        found = lots('"8698147917972 barkod ve 053822 lot numaralı Cerrahi İplik" isimli ürünlerin')
        self.assertEqual(found["lot"].tolist(), ["053822"])

    def test_quoted_lot_with_spaces_is_one_lot(self):
        found = lots('"Sleepy Islak Mendil" adlı ürünün "HB 26.04.2022 / 116" seri numaralısının analizi')
        self.assertEqual(found["lot"].tolist(), ["HB 26.04.2022 / 116"])

    def test_short_quoted_lots(self):
        found = lots('"Gargara" adlı ürününün "AG6", "G1", "G3" ve "B19" seri numaralı olanlarının')
        self.assertEqual(sorted(found["lot"]), ["AG6", "B19", "G1", "G3"])

    def test_all_sub_series_note(self):
        found = lots('"Turkfleks" isimli ürünün; 9AI0013 (tüm alt seriler) ve 9AI0014 (tüm alt seriler) '
                     'parti numaralıları')
        self.assertEqual(found["lot"].tolist(), ["9AI0013", "9AI0014"])

    def test_follow_up_uses_only_the_new_decision(self):
        text = ('"Kyprolis" adlı ürünün 1183722A (SKT:04.2027) ve 1190573A (SKT:09.2027) partilerine geri çekme işlemi '
                'uygulandığı 15.06.2026 tarihinde duyurulmuştu. Yapılan inceleme ve analizler sonucunda 1190573A '
                '(SKT:09.2027) partisine ait numuneler uygun bulunduğundan geri çekme işlemi iptal edilmiştir.')
        self.assertEqual(lots(text)["lot"].tolist(), ["1190573A"])
        self.assertEqual(lots(text)["product"].tolist(), ["Kyprolis"])
        self.assertEqual(one(extract.action, text), "RECALL_CANCELLED")
        self.assertEqual(one(extract.reason, text), "PASSED_ANALYSIS")

    def test_gazette_numbers_are_not_lots(self):
        self.assertTrue(lots("19 Kasım 2015 tarih ve 29537 sayılı Resmi Gazete'de yayımlanan Yönetmelik").empty)


class TestNoRowLoops(unittest.TestCase):
    def test_cleaning_code_uses_column_operations(self):
        """The requirement: pandas functions, not Python loops over the rows."""
        for name in ("extract.py", "cleaning.py", "database.py", "analysis.py"):
            with open(os.path.join(ROOT, "recallguard", name), encoding="utf-8") as f:
                code = f.read()
            for pattern in (r"\.iterrows\(", r"\.itertuples\(", r"\.apply\(", r"\.map\(lambda",
                            r"for [\w, ()]+ in (?:zip\()?(?:df|lots|rows|texts|found|raw|announcements)\b"):
                self.assertIsNone(re.search(pattern, code), f"{name}: {pattern}")


if __name__ == "__main__":
    unittest.main()
