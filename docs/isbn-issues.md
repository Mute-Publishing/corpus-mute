# ISBN data issues (to fix later)

Status: open. Written 2026-12-17 after the Excel-mangled ISBNs in `issues_normalized.csv` were repaired (see `CHANGELOG.md`).
None of the points below can be resolved from the repository alone; they need the printed magazines, the publisher's ISBN
records or a lookup (for example the British Library, WorldCat or the Wikidata items).

## How ISBNs flow through the pipeline

1. `input/data.xlsx` holds the issue label as one text string, for example `... ISSN 1356-7748-200 & ISBN 9780955066405`.
2. `etl/normalize_issues.py` extracts the text after `ISBN` with the regex `ISBN\s*([0-9Xx-]+)` into the `isbn` column of
   `output/issues_normalized.csv`.
3. `etl/csv_to_xml.py` writes `<isbn13>` only when the value is a checksum-valid ISBN-13 and does not belong to an insert.
   Otherwise the original text goes to `<isbn_raw>`.
4. Wikibase: `<isbn13>` becomes `ISBN-13` (P212, external id, aligned to Wikidata P212); `<isbn_raw>` becomes
   `ISBN as catalogued` (string, not validated).

Consequence: an issue with a wrong or incomplete ISBN has no `ISBN-13` statement on the wiki, only the raw string.

## Summary

| Category | Count |
| --- | --- |
| Issues in the catalogue | 51 |
| Issues with any ISBN in the label | 22 |
| Valid ISBN-13 stored as `isbn13` | 14 |
| Stored only as `isbn_raw` | 8 (5 truncated, 2 bad check digit, 1 insert) |
| Issues with no ISBN at all | 29 (Vol 1 No. 0-29, apart from the Vol 1 No. 21 insert) |

## 1. Truncated ISBNs (12 digits, check digit missing)

A valid ISBN-13 has 13 digits. These five have 12, which looks like the final check digit was lost. The "candidate"
column is the ISBN-13 you get by adding the correct check digit to the digits that are present. It is only a hypothesis:
confirm it against the printed issue or a catalogue before using it.

| Issue | Inventory no. | Value in source | Candidate ISBN-13 |
| --- | --- | --- | --- |
| Vol 2 No. 3 Naked Cities | 34 | `978190649633` | `9781906496333` |
| Vol 2 No. 4 Web 2.0 Man's Best Friendster | 35 | `978190649614` | `9781906496142` |
| Vol 2 No. 5 It's Not Easy being Green | 36 | `978190649614` | `9781906496142` (see section 3) |
| Vol 2 No. 7 Show Invisibles? | 38 | `978190649694` | `9781906496944` |
| Vol 2 No. 11 Exhuming The Human | 42 | `978190649625` | `9781906496258` |

## 2. ISBNs with the wrong check digit

The first 12 digits fit the publisher's sequence (`978-0-9550664-0-?`, `-1-?`, `-2-?`), but the last digit does not match the
ISBN-13 checksum, so they are probably typos. Vol 2 No. 0 (`9780955066405`) is valid and shows the pattern.

| Issue | Inventory no. | Value in source | Checksum-correct value for the same first 12 digits |
| --- | --- | --- | --- |
| Vol 2 No. 1 Underneath The Knowledge Commons | 32 | `9780955066417` | `9780955066412` |
| Vol 2 No. 2 Dis-Integrating Multiculturalism | 33 | `9780955066425` | `9780955066429` |

## 3. The same ISBN on two different issues

ISBNs are meant to be unique per edition, so one of each pair is almost certainly a copy and paste error. The XML schema and
the Wikibase data do not enforce uniqueness, so both rows currently carry the value.

| ISBN | Issues |
| --- | --- |
| `978190649614` (truncated) | Vol 2 No. 4 and Vol 2 No. 5 |
| `9781906496340` | Vol 2 No. 12 (The Creative City in Ruins) and Vol 2 No. 13 (Out of Time) |

The publisher's numbers are mostly sequential (`-12-8`, `-17-3`, `-21-0`, `-25-?`, `-34-0`, `-43-2`, `-45-6`, `-49-4`), which
may help to spot which of the duplicates is right.

## 4. Insert ISBN attached to the issue

Vol 1 No. 21 (Total Paranoia, inventory no. 22) has `ISBN 978-1-906496-60-9`, but that ISBN belongs to the insert
"The Metamute of Surveillance and Security", not to the magazine. The ETL deliberately keeps it in `isbn_raw` and the issue has
no `ISBN-13` statement. Decide whether the insert should become its own item with its own ISBN-13.

## 5. Missing ISBNs

29 issues (Vol 1 No. 0 to No. 29, apart from the insert above) have no ISBN. Many of the early issues were probably published
before the publisher used ISBNs, so "none" may be correct. They have an ISSN-based identifier instead
(`issn_issue_token`, for example `1356-7748-21`). Check each issue and record "no ISBN" explicitly if that is the case, so that a gap
can be told apart from a missing value.

## 6. Format of the stored value

- The label has the hyphenated form only once (`978-1-906496-60-9`); everything else is 13 plain digits. `<isbn13>` is always digits
  only, with no hyphens.
- The regex also accepts `X` and hyphens, so a future ISBN-10 would pass through into `isbn_raw` (it is not converted to ISBN-13).
- The ISBN comes from free text in the label, so a label typo becomes data. Prefer fixing the label in `input/data.xlsx` and
  re-running the ETL instead of editing the CSV or XML by hand.

## 7. Process warning: Excel

Do not open and re-save `output/issues_normalized.csv` in Excel. Excel converted the ISBNs to scientific notation
(`9.78096E+12`) and dropped the leading zeros of `issue_identifier_local` (`01` became `1`). Always regenerate the file:

```powershell
docker run --rm -v "${PWD}:/w" -w /w python:3.12-slim sh -c "pip install -q openpyxl; python mute-er-model/etl/normalize_issues.py"
```

If a spreadsheet must be used, import the column as Text.

## How to apply the fixes

1. Correct the label text in `input/data.xlsx` (or add a dedicated ISBN column and change `normalize_issues.py`).
2. Re-run `normalize_issues.py` and then `csv_to_xml.py`. Check with `validate_xml.py`.
3. Update the wiki. The `import` step of `upload_to_wikibase.py` is the one that writes `ISBN-13` and `ISBN as catalogued`; check how it
   treats issues that already exist (edit the statements by hand or in a small script if it skips them).
4. Update the same fields on production after localhost is signed off.
