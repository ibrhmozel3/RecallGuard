# Manual checks

The extraction rules were written by reading real announcements, and AI tools helped write them.
Rules can still miss cases, so we checked random samples by hand, as the course asks: every
extracted field was compared with the original sentence.

## How we checked

```
python pipeline.py review --n 20 --seed 1
python pipeline.py review --n 20 --seed 2
```

Each command writes `data/clean/review_sample.csv`: 20 random announcements with every extracted field
(action, product type, recall class, reason, company, lots with their SKT) next to the original text.
We did two rounds with different samples, fixed the rules after each round, and ran both samples again
to confirm the fixes.

## Round 1 (seed 1): 20 announcements, 37 lots

| # | Announcement (URL end) | Problem found | Correct value | Fixed |
|---|---|---|---|---|
| 1 | kamuoyunun-dikkatine-05032024172703 | The quoted lot `"HB 26.04.2022 / 116"` was split into 3 lots | 1 lot: `HB 26.04.2022 / 116` | yes: a quoted lot is kept whole |
| 3 | ilac-geri-cekme-15062026111007 | Reason "adverse reports", but the notification came from the company itself ("ruhsat sahibi firma tarafından … bildirimler") | company-initiated | yes |
| 8 | kamuoyunun-dikkatine-20032023162051 | Only 2 of 6 lots found: two-character lots `"G1"`, `"G3"`, `"G5"`, `"G6"` were skipped | AG6, G1, G3, G5, G6, B19 | yes: quoted lots of any length are kept |
| 11 | kamuoyunun-dikkatine-12092023175602 | Company cut to `Mesut TAŞ`: the "AŞ" inside the surname TAŞYUMRUK was read as "A.Ş." | `Üçler Kimyevi Maddeleri - Mesut TAŞYUMRUK` | yes: legal suffixes must be whole words |
| 11 | (same) | Type "device", but the products are surface disinfectants | biocide | yes: "dezenfektan" → biocide |
| 12, 16, 17, 18 | blocks lifted (Vem, Roche) | Reason "failed analysis", but these texts say the lot *passed* ("uygun bulunmuş") | passed analysis | yes |
| 15 | ilac-geri-cekme (05.10.2026, Amgen) | The cancellation was linked to all 3 lots, but only 1190573A was cancelled; the other two are only repeated from the June announcement | only 1190573A | yes: only the text after "duyurulmuştu" is used |
| 19 | ilac-geri-cekme-23032020165454 | No lots found: "9AI0013 (tüm alt seriler) ve 9AI0014 (tüm alt seriler)" | 9AI0013, 9AI0014, 9AB0020, 9AB0022 | yes: "(tüm alt seriler)" is removed first |

**Result:** 10 of 20 announcements were fully correct before the fixes; after the fixes all 20 are correct.
All 20 dates come from the page itself or from the list page.

## Round 2 (seed 2): 20 different announcements, 47 lots

| # | Announcement (URL end) | Problem found | Correct value | Fixed |
|---|---|---|---|---|
| 1 | ilac-geri-cekme-21022022124757 | 13 lots in one list; the first was read as `1083627` (cut) and `21083626` was missing | `21083626` … `21104510` (13 lots) | yes: the text window before "seri numaralılarına" is now long enough |
| 1 | (same) | No reason found for "firmanın gönüllü geri çekme talebine" | company-initiated | yes |
| 3 | ilac-geri-cekme-16082021095623 | Reason "under review" for a final recall decision | decided after review | yes: separate category |
| 11 | ilac-geri-cekme-14092022170712 | Reason "inspection" only because the text says where the product was made ("üretim tesisinde üretilen") | company request (text: "firma talebi") | yes |
| 16 | tum-saglik-kuruluslarinin-dikkatine-27052020101101 | After the round 1 fix, no lots: the new decision says "yukarıda belirtilen partileri" (the lots above) | 9 lots from the first sentence | yes: if the decision names no lot, the whole text is used |
| 16 | (same) | Then the date `18.02.2020` was read as a lot | not a lot | yes: dates are never lots |
| 18 | ilac-geri-cekme-07122018174335 | No company and no type: "ithal iznine sahip oldukları … kan ürününün" | Vitalis Sağlık Ürünleri …, medicine | yes |

**Result:** 14 of 20 announcements were fully correct before the fixes; after the fixes 19 of 20 are
correct. The remaining one is a known limit (below). Both samples were run again after the round 2 fixes, and the
round 1 results did not change.

## Check after rewriting the cleaning with pandas column operations

The course asks for pandas functions instead of loops, so `extract.py` and `cleaning.py` were rewritten:
every rule now works on a whole column (`str.extract`, `str.extractall`, `str.split` + `explode`,
`numpy.select`, `groupby`, `crosstab`). We compared the new output with the output of the old version on
all 339 announcements:

| Field | Differences |
|---|---|
| date, product type, action, recall class, reason, company, company key | 0 |
| lots | 442 instead of 444: the two removed rows were `3/8`, a needle curve in a suture name ("Kes 36 mm 3/8 75 cm"), not a lot |
| expiry, days to expiry, lot key of every other lot | 0 |
| product name | 2 better: "nin ruhsatına sahip olduğu Flixair …" → "Flixair …" |

Both review samples (seed 1 and seed 2) were run again: the same 20 announcements are drawn, and the lots
found are the corrected values in the tables above.

The rewrite also found two more problems, now fixed and in the cleaning report:

| Problem in the text | Example | Fix |
|---|---|---|
| Doubled quote before a product name | `olduğu ""Immutect I.V. …" adlı` | `""` → `"` during normalisation |
| The same lot written two ways | `CK80833` and `CK-80833` (Doğsan, two announcements) | the lot key ignores `-`, `.`, `/` and spaces |

## Known limits (not fixed)

| Case | Why it is not fixed |
|---|---|
| ilac-geri-cekme-06012025145532: lot C234163P01 is linked to "Albiomin … 100 ml" instead of "… 50 ml" | TİTCK forgot the opening quote of the second product name, so the rule cannot see where that name starts. The lot, its expiry and the company are correct; only the product name of this one lot is wrong. |
| ilac-geri-cekme-31072023103847 (Bikar) is counted as a recall announcement | It changes the class of an earlier recall (1A → 2B). The recall class is read correctly (2B), but it adds one to the recall announcements of 2023. |
| 48 announcements put their lots only in an attached file | The attachments are not downloaded, so these announcements count at announcement level but add no lots. The cleaning report shows this number. |

## Problems found while building the rules

These came up while running the rules on all 346 announcements, before the random samples:

| Problem in the text | Example | Fix |
|---|---|---|
| Expiry written with a colon | `23022101 (SKT:05:2025)` | the expiry pattern accepts `.`, `/` and `:` |
| Lot after "Parti No", expiry after "İmal ve Son Kullanma Tarihi" | `(Parti No:0941.0312.15, İmal ve Son Kullanma Tarihi: 03.12.2025 – 03.12.2027)` | read the lot after "Parti No" and take the second date as the expiry |
| Cancellation written with a comma | `geri çekme işlemi, … iptal edilmiştir` | an announcement with both "geri çekme" and "iptal edil" is a cancellation |
| Block lifted in another wording | `satış blokajı işlemi kaldırılmıştır` | added this phrase |
| Product name before the company | `"A-Ferin Forte…" isimli ürünün … ve Bilim İlaç San. ve Tic. A.Ş.'nin ruhsatına` | text up to "numaralısına ve" is removed before reading the company |
| Words after the company name | `Avis İlaç San. ve Tic. A.Ş. penisilin üretim tesisinde` | the name is cut after its last legal suffix (A.Ş., Ltd. Şti., Şirketi) |
| Misspelled legal word | `Avis İlaç Sanayii ve Ticaret A.Ş.` | "Sanayii" added to the legal words, so it matches "Sanayi" |
| "duyurulmuştur" ends with the letters of "duyurulmuştu" | every normal recall ends with "duyurulmuştur" | the history rule only matches "duyurulmuştu" not followed by "r" |
| Notices that are not recalls | a cosmetics guideline update, an exam result | quarantined: no action and no product or company |
