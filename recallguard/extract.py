"""Rules that turn the free Turkish text of the announcements into columns.

Every function takes a whole pandas Series (one value per announcement) and returns a Series
or a DataFrame. The work is done by pandas string methods (`.str.replace`, `.str.contains`,
`.str.extract`, `.str.extractall`, `.str.split` + `explode`), `numpy.select` and
`pd.to_datetime`, not by Python loops over rows.
They never guess: a value the text does not give stays missing and is counted in the report.
"""

import re

import numpy as np
import pandas as pd

INVISIBLE = "[‪‬​‎‏﻿]"
QUOTES = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "`": "'", "´": "'", "\xa0": " "})
TURKISH_UPPER = str.maketrans({"i": "İ", "ı": "I"})
TURKISH_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
TEXT = pd.StringDtype("python")
"""Python string storage: with pyarrow installed pandas would otherwise use a regex engine whose
\\w does not match Turkish letters (ç, ğ, ı, ö, ş, ü)."""


def normalize_text(texts):
    """Removes invisible characters, unifies quotes (and doubled quotes) and white space.
    Letters are not changed."""
    return (texts.astype(TEXT)
            .str.replace(INVISIBLE, "", regex=True)
            .str.translate(QUOTES)
            .str.replace(r"\"{2,}", "\"", regex=True)
            .str.replace(r"\s+", " ", regex=True)
            .str.strip())


def fold(texts):
    """Lower case without Turkish letters, only for matching: 'SINIF', 'sınıf' -> 'sinif'."""
    return (texts.astype(TEXT).str.replace("İ", "i").str.replace("I", "ı")
            .str.lower().str.translate(TURKISH_ASCII))


def turkish_upper(texts):
    """Upper case the Turkish way: 'ilaç' -> 'İLAÇ' (Python alone would give 'ILAÇ')."""
    return texts.astype(TEXT).str.translate(TURKISH_UPPER).str.upper()


def first_rule(folded, rules):
    """The name of the first rule with a keyword in the text, else missing. Order matters."""
    conditions = [folded.str.contains("|".join(map(re.escape, words)), regex=True).fillna(False).to_numpy(bool)
                  for _, words in rules]
    names = [name for name, _ in rules]
    return pd.Series(np.select(conditions, names, default=None), index=folded.index, dtype=TEXT)


PRODUCT_TYPES = [
    ("BIOCIDE", ["biyosidal", "dezenfektan"]),
    ("COSMETIC", ["kozmetik"]),
    ("DEVICE", ["piyasaya arz edilen", "urun takip sistemi", "tibbi cihaz", "barkod numarali"]),
    ("DRUG", ["ruhsatina sahip", "mustahzar", "ilac takip sistemi", "ithal iznine", "kan urun", "parti"]),
]


def product_type(texts):
    return first_rule(fold(texts), PRODUCT_TYPES)


ACTIONS = [
    ("RECALL_CANCELLED", ["geri cekme islemi iptal", "geri cekme karari iptal", "geri cekme islemi, kurumumuzca"]),
    ("BLOCK_LIFTED", ["blokajinin kaldirildi", "blokaji kaldirildi", "blokaji islemi kaldirilmis"]),
    ("RECALL", ["geri cekme islemi uygulan", "geri cekilmesine karar", "geri cekilmistir"]),
    ("USE_STOPPED", ["kullaniminin durdurulmasi", "satis blokaji uygulan", "piyasada bulundurulmasi",
                     "kullanimi durduruldu"]),
]


def action(texts):
    """What the announcement does. A cancellation text also repeats the words of the original
    recall, so 'geri çekme' + 'iptal edil' is checked first, then the rules in this order."""
    folded = fold(texts)
    cancelled = (folded.str.contains("geri cekme") & folded.str.contains("iptal edil")).fillna(False)
    return first_rule(folded, ACTIONS).mask(cancelled, "RECALL_CANCELLED")


def recall_class(texts):
    """'1. Sınıf B', '1.sınıf A', '2. sınıf B' -> '1A', '1B', '2B'. With several mentions the
    last one is the decision (earlier ones are history): the greedy '^.*' jumps to it."""
    parts = fold(texts).str.extract(r"^.*(\d)\s*\.\s*sinif\s*([ab])\b", flags=re.S)
    return (parts[0] + parts[1].str.upper()).astype(TEXT)


HISTORY_END = r"duyurulmu[sş]tu(?!r)\.?"


def decision_part(texts):
    """Text after the last 'duyurulmuştu' ('had been announced'). Follow-up announcements first
    repeat the old decision, then give the new one; only the new one is about this announcement."""
    rest = texts.str.extract(r"^.*" + HISTORY_END + r"(.*)$", flags=re.S | re.I)[0]
    useful = (rest.str.strip().str.len() > 30).fillna(False)
    return texts.where(~useful, rest)


REASONS = [
    ("PARTICLES", ["partikul", "yabanci cisim"]),
    ("STERILITY", ["endotoksin", "sterilite", "mikrobiyolojik", "mikrobiyal"]),
    ("APPEARANCE", ["gorunus", "renk degisim"]),
    ("SAFETY_DECISION", ["guvenlik gerekcesi", "guvenlilik acisindan", "komisyon"]),
    ("INSPECTION", ["denetim neticesinde", "denetim sonrasi", "denetimi faaliyetleri",
                    "denetim faaliyetleri"]),
    ("COMPANY_REQUEST", ["firma talebi", "firmanin talebi", "firmanin gonullu", "ruhsat sahibi firma tarafindan"]),
    ("ADVERSE_REPORTS", ["tufam", "bildirim"]),
    ("FAILED_ANALYSIS", ["uygun bulunma", "spesifikasyon", "analiz", "risk tasidigi", "guvensiz"]),
    ("UNDER_REVIEW", ["degerlendirme sureci", "incelemeler tamamlanincaya", "sonuclanincaya kadar"]),
    ("AFTER_REVIEW", ["degerlendirmeler sonucunda", "degerlendirmeler neticesinde"]),
]


def reason(texts):
    """The reason of THIS announcement's decision (history sentences are skipped)."""
    folded = fold(decision_part(texts))
    passed = (folded.str.contains("uygun bulunmus|uygun bulundugundan")
              & folded.str.contains("analiz|numune")).fillna(False)
    return first_rule(folded, REASONS).mask(passed, "PASSED_ANALYSIS")


QUOTE = r"\s*(?:\"|')?\s*"
COMPANY_ENDS = "|".join([
    QUOTE + r"(?:'|\")?\s*n[iı]n (?:ithal )?(?:ruhsat|izn)",
    QUOTE + r"adl[ıi] firma",
    QUOTE + r"firmas[ıi] taraf[ıi]ndan",
    QUOTE + r"taraf[ıi]ndan (?:t[üu]rkiye )?piyasa",
    QUOTE + r"(?:'\s*de|'\s*da)? (?:üretim tesisinde|üretilen)",
])
COMPANY_PREFIX = r"^.*?kapsam[ıi]nda[;,:]?\s+"
PRODUCT_FIRST = r"^.*(?:partisine|numaral[ıi]s[ıi]na|numaral[ıi]lar[ıi]na)\s+ve\s+"
LEGAL_SUFFIX = r"(?:\bA\.\s?Ş\b|\bAŞ\b|\bLtd\.?\s*Şti\b|\bŞirketi\b|\bHolding\b)\.?"


def company(texts):
    """The name before 'nin ruhsatına sahip olduğu', 'adlı firma' or 'tarafından piyasaya arz'.
    The lazy '^(.*?)' stops at the FIRST of these markers. If none is found, a plain
    'tarafından' in the first 300 characters is used."""
    flags = re.I | re.S
    name = texts.str.extract(r"^(.*?)(?:" + COMPANY_ENDS + ")", flags=flags)[0]
    fallback = texts.str.extract(r"^(.{0,300}?)" + QUOTE + r"taraf[ıi]ndan\b", flags=flags)[0]
    name = (name.fillna(fallback)
            .str.replace(COMPANY_PREFIX, "", regex=True, flags=re.I)
            .str.replace(PRODUCT_FIRST, "", regex=True, flags=re.I))
    up_to_suffix = name.str.extract(r"^(.*" + LEGAL_SUFFIX + ")", flags=flags)[0]
    name = up_to_suffix.fillna(name).str.strip(" \"'.,:;")
    return name.where((name.str.len() > 0) & (name.str.len() <= 160)).astype(TEXT)


LEGAL_WORDS = ["SAN", "SANAYİ", "SANAYI", "SANAYİİ", "SANAYII", "VE", "TİC", "TIC", "TİCARET", "TICARET", "A", "Ş",
               "AŞ", "ANONİM", "ANONIM", "ŞİRKETİ", "SIRKETI", "LTD", "LİMİTED", "LIMITED", "ŞTİ", "STI",
               "DIŞ", "DIS", "İTH", "İHR", "PAZ", "MÜMES"]
LEGAL = r"(?<!\w)(?:" + "|".join(sorted(LEGAL_WORDS, key=len, reverse=True)) + r")(?!\w)"


def company_key(names):
    """'Koçak Farma İlaç ve Kimya San. A.Ş.' and '... Sanayi A.Ş.' -> 'KOÇAK FARMA İLAÇ KİMYA'."""
    key = (turkish_upper(names)
           .str.replace(r"[^\w]+", " ", regex=True)
           .str.replace(LEGAL, " ", regex=True)
           .str.replace(r"\s+", " ", regex=True)
           .str.strip())
    return key.where(key.str.len() > 0)


def most_common_spelling(keys, names):
    """For each key the spelling used most often (ties: the one seen first)."""
    pairs = pd.DataFrame({"key": keys, "name": names, "order": np.arange(len(keys))}).dropna()
    counted = (pairs.groupby(["key", "name"], sort=False)
               .agg(n=("order", "size"), first=("order", "min")).reset_index())
    best = (counted.sort_values(["n", "first"], ascending=[False, True])
            .drop_duplicates("key").set_index("key")["name"])
    return keys.map(best).astype(TEXT)


DATE_IN_TEXT = r"\d{1,2}(?:\s*[./:]\s*\d{1,2})?\s*[./:]\s*\d{4}"
SKT_LABEL = r"(?:S\.?\s*K\.?\s*T\.?|Son Kullanma Tarihi)"
EXPIRY_IN_PARENS = r"\(\s*" + SKT_LABEL + r"\s*:?\s*(" + DATE_IN_TEXT + r")\s*\)"
EXPIRY_AFTER_LABEL = (r"(?:[^\"]{0,60}?Son Kullanma Tarihi\s*:?\s*(?:\d[\d./]*\s*[–-]\s*)?"
                      r"(\d{1,2}(?:[./]\d{1,2})?[./]\d{4}))?")
LOT_WORDS = (r"(?:nolu|no'lu|seri numaral[ıi]s?[ıi]?|lot numaral[ıi]|parti numaral[ıi]\w*|partisi\w*"
             r"|partiler\w*|serisinin)")
CUT_WORDS = r"(?-i: adlı| isimli|ürünün|müstahzarın|\))"
LOT_PATTERNS = {
    "quoted lot": r"\"([^\"]{1,25})\"\s*(?:nolu|no'lu|seri numaral|lot numaral|parti numaral)" + EXPIRY_AFTER_LABEL,
    "Parti No:": r"Parti No\s*:?\s*([A-Z0-9][A-Z0-9.\-/]{0,24})" + EXPIRY_AFTER_LABEL,
    "LOT (SKT: …)": r"([^\s,]+)[\s,]*" + EXPIRY_IN_PARENS,
    "list before parti/seri/lot": (r"(?<![^\s,()])((?:(?!" + CUT_WORDS + r").){0,400}?)" + LOT_WORDS
                                   + r"(?:(?=.{0,60}?" + EXPIRY_IN_PARENS + r"))?"),
}
LOT_TOKEN = r"(?=.*\d)[A-Z0-9][A-Z0-9\-/.]{2,19}"
DATE_TOKEN = r"\d{1,2}[./]\d{1,2}[./]\d{4}|\d{1,2}[./]\d{4}|(?:19|20)\d{2}"
BARCODE = r"\d{13,}"
PRODUCT_QUOTED = r"(?<![^\s(,;:])\"([^\"\s][^\"]{2,159})\"\s*(?:adl[ıi]|isimli)"
PRODUCT_PLAIN = r"(?:olduğu|edilen|alınan)\s+(.{3,160}?)\s+(?:adl[ıi]|isimli)\s+(?:ürün|müstahzar)"


def no_groups(pattern):
    """The same pattern without capturing groups ('(' -> '(?:'), for splitting: re.split would
    otherwise also return the captured text as extra pieces."""
    return re.sub(r"(?<!\\)\((?!\?)", "(?:", pattern)


def segments(texts):
    """Splits each text in front of every product name ('"X" adlı', or '... olduğu X adlı ürün'
    when no name is quoted). One row per piece; the piece's product is the name it starts with."""
    has_quoted = texts.str.extract(PRODUCT_QUOTED)[0].notna()
    quoted_split = texts.str.split("(?=" + no_groups(PRODUCT_QUOTED) + ")", regex=True)
    plain_split = texts.str.split(re.compile("(?=" + no_groups(PRODUCT_PLAIN) + ")", re.I), regex=True)
    pieces = quoted_split.where(has_quoted, plain_split).explode().rename("piece").astype(TEXT)
    pieces = pieces.rename_axis("row").reset_index()
    plain = pieces["piece"].str.extract("^" + PRODUCT_PLAIN, flags=re.I)[0].str.strip(" \"'")
    pieces["product"] = pieces["piece"].str.extract("^" + PRODUCT_QUOTED)[0].fillna(plain).str.strip()
    pieces["piece_no"] = pieces.groupby("row").cumcount()
    return pieces


def lot_candidates(texts):
    """Every lot-like mention: one row per mention with row, lot, expiry_text, product and how it was found."""
    pieces = segments(texts)
    found = pd.concat([
        pieces["piece"].str.extractall(pattern, flags=re.I | re.S)
        .set_axis(["token", "expiry_text"], axis=1).reset_index()
        .assign(kind=kind, kind_order=order)
        for order, (kind, pattern) in enumerate(LOT_PATTERNS.items())], ignore_index=True)
    found = found.merge(pieces[["row", "piece_no", "product"]], left_on="level_0", right_index=True)

    is_list = found["kind"] == "list before parti/seri/lot"
    quoted = found["token"].str.findall(r"\"([^\"]{1,25})\"")
    has_quotes = (quoted.str.len() > 0).fillna(False)
    words = found["token"].str.split(r",|\s+ve\s+|\s+", regex=True)
    found["token"] = found["token"].astype(object).where(~is_list, words.where(~has_quotes, quoted))
    found["from_list"] = is_list & ~has_quotes
    found = found.explode("token")

    found["lot"] = found["token"].astype(TEXT).str.strip(" \"'.,;:()").str.upper()
    keep = found["lot"].str.contains(r"\d") & ~found["lot"].str.fullmatch(BARCODE)
    keep &= (found["kind"] != "LOT (SKT: …)") | found["lot"].str.fullmatch(LOT_TOKEN)
    keep &= ~found["from_list"] | (found["lot"].str.fullmatch(LOT_TOKEN) & ~found["lot"].str.fullmatch(DATE_TOKEN))
    return found[keep.fillna(False)]


def lots(texts):
    """Lot rows of the announcements: row (index of the text), lot, expiry_text, product, kind.

    The lots of the decision part are used; if it names none, the lots of the whole text.
    The same lot found twice in one text is one row; its expiry is the first one written."""
    whole = texts.str.replace(r"\(\s*tüm alt seriler\s*\)", "", regex=True, flags=re.I)
    from_decision = lot_candidates(decision_part(whole))
    from_whole = lot_candidates(whole)
    found = pd.concat([from_decision, from_whole[~from_whole["row"].isin(from_decision["row"])]])

    last_product = segments(whole).dropna(subset=["product"]).groupby("row")["product"].last()
    named = found.dropna(subset=["product"])["row"].unique()
    found["product"] = found["product"].fillna(found["row"].map(last_product).where(~found["row"].isin(named)))

    found = found.sort_values(["row", "kind_order", "piece_no", "match"], kind="stable")
    found["expiry_text"] = found.groupby(["row", "lot"])["expiry_text"].transform("first")
    found = found.drop_duplicates(subset=["row", "lot"])
    return found[["row", "lot", "expiry_text", "product", "kind"]].reset_index(drop=True)


def parse_expiry(texts):
    """'04.2027', '06/2021' -> last day of that month. '23.03.2028' -> that day. Impossible -> NaT."""
    unified = texts.astype(TEXT).str.replace(r"\s*[./:]\s*", ".", regex=True).str.strip()
    dots = unified.str.count(r"\.")
    full_day = pd.to_datetime(unified.where(dots == 2), format="%d.%m.%Y", errors="coerce")
    month = pd.to_datetime(unified.where(dots == 1), format="%m.%Y", errors="coerce")
    return full_day.fillna(month + pd.offsets.MonthEnd(0))


def parse_day(texts):
    """'05.10.2026' -> that day, anything else -> NaT."""
    return pd.to_datetime(texts.astype(TEXT).str.strip(), format="%d.%m.%Y", errors="coerce")


def date_from_url(urls):
    """'.../ilac-geri-cekme-13122023115058' -> 2023-12-13 (the CMS adds the creation time)."""
    stamp = urls.astype(TEXT).str.extract(r"-(\d{8})\d{6}/?$")[0]
    return pd.to_datetime(stamp, format="%d%m%Y", errors="coerce")
