# Arabic review package (V11A-11.4, V7-128, FU-10-language)

**Status: not sent. No reviewer is chosen. Arabic and right-to-left are not claimed.** Written 2026-12-27.
This package prepares a review by a qualified Arabic reader. Nothing in it is a result. Sending it shares product screens
and wording with an outside person, so only the owner does that (`OWNER_DECISIONS.md`, D-13 and D-15).

## 1. What the reviewer is asked to judge

The reviewer is a native Arabic reader who also knows industrial-engineering vocabulary. The owner chooses which Arabic the
product is written in (for example Modern Standard Arabic as used in Saudi Arabia) before anyone is asked. Annex 11.4 lists
what is assessed. For each item the reviewer gets the material in section 4 and gives a finding and a decision.

| Annex 11.4 item | What the reviewer receives | What only the owner decides |
|---|---|---|
| English | The English screens of section 4 | Whether English stays the reference text |
| Arabic | The 196 names in `ARABIC_REVIEW_TERMS.csv` and the screens of section 4 | Which Arabic, and which terms are kept in English |
| Right-to-left layout | Nothing yet: no page is laid out right to left (section 3) | Whether a layout is built |
| Date formats | The dates shown on the screens of section 4 | Gregorian only, or also Hijri |
| Number formats | The numbers shown on those screens | Western or Arabic-Indic digits (section 3) |
| Currency | Plan prices in USD and receipts in SAR | Which currency is shown to whom |
| Units | The units shown on those screens | Nothing: units are never changed silently |
| Local terminology | The term sheet | Approval of the final terms |
| Report formatting | One exported PDF and one Excel file from the Executive Report Center | Whether PDF reports are offered in Arabic |
| Legal notices | The four notices named in section 4 | Everything: a lawyer qualified for the country must review them |
| Training and support documents | The first-steps screen and the guides in `docs/` | Which documents are translated first |

## 2. What this package does not do

- It does not translate anything, and it does not make the product Arabic.
- It does not clear a country legally. `docs/LEGAL_RISK_REGISTER.md` says the product is not legally cleared for commercial
  production, and no translation changes that.
- It does not measure how readable a screen is. Only a person reading a real browser does.

## 3. What exists today (measured or read on 2026-12-27)

| Fact | How it was found |
|---|---|
| All screen text is English and is written in the code. There is no translation layer. | `docs/enterprise/INTERNATIONALISATION_ACCESSIBILITY_REPORT.md`, read |
| A table `experience_preferences` (columns `locale` and `direction`) is created in the experience database. **No code reads or writes it**, so no preference can be saved. No page sets a right-to-left layout. | `industrial_experience.py`, read; every module of the application was searched for a statement that touches the table, and none was found; `tests/test_shoir_160.py` fails if one appears or if a right-to-left layout appears |
| The 160-feature list now says `Not available` for "Arabic / RTL support" and "Arabic / RTL readiness" (features 81 and 120), and neither counts as `Implemented`. Both said `Operational` until 2026-12-27. Feature 82, "Multi-language localization", says `Not available` as well, because all screen text is English. Feature 81 was named "Arabic / RTL first-class support" up to commit 1cb32039, and "Arabic / RTL support (a saved preference; no right-to-left layout yet)" in commit e378c8c9, which was also untrue. | `shoir_160.py`, `tests/test_shoir_160.py` |
| A CSV with Arabic headings and Arabic text is imported unchanged, and its Western-digit numbers are read as numbers. | `tests/test_arabic_review_package.py`, run |
| Arabic-Indic digits and the Arabic decimal separator (`١٢٫٥`) are not read as numbers. The column stays text, so no wrong number is produced. The user is not given a special message for it. | `tests/test_arabic_review_package.py`, run |
| Arabic text written to a CSV by the app is read back unchanged. | `tests/test_arabic_review_package.py`, run |
| No code registers a font. PDF reports are made with ReportLab's built-in fonts, which do not hold Arabic letters. | `industrial_platform.py`, read; **not checked by rendering a PDF** |
| Two other lists now say "Not available": the hub's control table (control "Arabic / RTL") and item 20 of the 60-item catalog. Until 2026-12-27 the hub's Status column said "Preference support present" (Evidence: "Locale/direction persistence exists; complete RTL walkthrough not verified") and the catalog said "Implemented" (description: "Persisted locale/direction preference."). Both described a preference that cannot be saved. The catalog figure shown to customers went from 58 of 60 to 57 of 60. | `industrial_excellence_hub.py`, `industrial_experience.py`, `tests/test_industrial_experience.py` (the catalog), `tests/test_excellence_hub_security.py` (the hub's control table) |

## 4. Material for the reviewer

1. **Term sheet:** `docs/enterprise/ARABIC_REVIEW_TERMS.csv`: 196 names (100 workbench tools and 96 app modules), with the
   columns `arabic_term`, `reviewer_comment` and `reviewer_decision` empty. The script `scripts/build_arabic_review_terms.py`,
   run with `--check`, fails if the sheet and `MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv` disagree; run with `--write` it
   refreshes the first four columns and keeps the reviewer's text.
2. **Screens for a first pass** (open each in a real browser on the staging service with a test account, never a customer
   account): sign-in and registration; "Excel Data Cleaning & Import"; "Time Study and Standard Time";
   "OEE and Loss Analysis"; "Industrial Workbook"; "Executive Report Center".
3. **Legal notices:** `docs/TERMS_AND_CONDITIONS.md`, `docs/PRIVACY_POLICY.md`, `docs/REFUND_POLICY.md`,
   `docs/COOKIE_POLICY.md`. A translation of these is a legal act. Wording changes need the owner.
4. **Limits the reviewer must know:** section 3 above, and `docs/enterprise/INTERNATIONALISATION_ACCESSIBILITY_REPORT.md`.

## 5. Gate before any Arabic claim

The product says "English only" until **every** line below holds, with evidence kept in this folder.

1. A reviewer is named, with the date of the review and the scope, and has approved the terms in writing.
2. A right-to-left layout exists and was walked through in a real browser on every screen of section 4. Mixed Arabic and
   English text, numbers, tables, charts and validation messages are readable. Arabic strings alone prove nothing.
3. The owner has decided the digit style, and a test shows that the app reads it or refuses it with a message.
4. A PDF report with Arabic text was rendered and looked at, with a font that holds the letters.
5. A lawyer qualified for the country has reviewed the Arabic legal notices.
6. `tests/test_shoir_160.py` was changed together with the change that built the layout, and the capability list was
   graded again.

## 6. Result sheet (empty until a review is returned)

| Date | Reviewer (name, qualification) | Scope | Findings | Decision |
|---|---|---|---|---|
| — | — | — | — | — |
| — | — | — | — | — |
