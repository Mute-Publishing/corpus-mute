# Mute ER Model: Issue ETL

- Extract, Transform, Load (ETL) AKAK normalisation

This folder contains the first-pass ETL pipeline for normalizing issue metadata from the spreadsheet into a review-ready CSV before Wikidata upload drafting.

The process is 'bottom-up' first, which means sort the data we have and come up with a minimal set of fields, second is 'top-down' select a schema(s) and see what will be needed to satisfy the schemas needs.

## Source

- Workbook: `mute-er-model/input/data.xlsx`
- Sheet: `Sheet1`
- Expected source columns:
  - `Inventory number`
  - `Issue`
  - `URL`

## Outputs

Running the ETL script creates:

- `mute-er-model/output/issues_normalized.csv`
- `mute-er-model/output/issues_qa_report.csv`

## Cover images

The 51 cover scans live in `images/mute-covers/` (gitignored, about 700 MB), named after the issue label
(`Mute Vol 1, No. 3 - CODE.jpg`).

```powershell
python mute-er-model\etl\make_cover_images_csv.py   # -> output/cover_images.csv (size, sha1, licence, Commons categories)
```

`csv_to_xml.py` adds a `<cover_image>` block to each issue in `xml/mute-issues.xml` (licence `CC-BY-SA-4.0`, three
`commons_category` values). Loading to Wikibase: `upload_to_wikibase.py extend | images | covers` (see
`wikibase-deploy/README.md`). Each cover has two authors: `Mrchristian` (Commons user page URL kept in `author_urls`) and `Mute magazine`.

Note: `output/issues_normalized.csv` must be produced by `etl/normalize_issues.py` from `input/data.xlsx`, never saved from
Excel (Excel turns ISBNs into `9.78096E+12` and drops leading zeros of `issue_identifier_local`). Regenerated 2026-12-17 (needs
`openpyxl`); `csv_to_xml.py` then reproduces the XML unchanged except the `generated` date.

### Wikimedia Commons upload

```powershell
python mute-er-model\etl\make_commons_upload.py --check    # -> output/commons_upload.csv; --check adds read-only Commons queries
python mute-er-model\etl\make_commons_upload.py --show MI004   # print one description page
python mute-er-model\etl\upload_to_commons.py --only MI002,MI042,MI045            # dry run
python mute-er-model\etl\upload_to_commons.py --only MI002,MI042,MI045 --upload   # upload, add captions and structured data
```

`output/commons_upload.csv` has, per cover: the local file, `commons_file_name`, size, sha1, the full `wikitext`
(`{{Information}}`, `{{self|cc-by-sa-4.0|attribution=Mrchristian, Mute magazine}}`, categories `Mute (magazine) covers` and
`Mute (magazine)`; `Category:CC-BY-SA-4.0` comes from the licence template), the English `caption` (the description as plain
text plus the issue ISSN token, P9), the `structured_data` statements, the upload comment and a `warnings` column.

| Structured data on Commons | Value |
|---|---|
| `P275` copyright license | CC BY-SA 4.0 (`Q18199165`) |
| `P6216` copyright status | copyrighted (`Q50423863`) |
| `P170` creator | Mrchristian (name, Wikimedia username, URL as qualifiers); Mute Magazine (`Q6943763`) |
| `P571` inception | issue date, month precision |
| `P180` depicts | Mute Magazine (`Q6943763`) |

Uploads run as `Mrchristian`, the copyright holder, with a bot password from
[Special:BotPasswords](https://commons.wikimedia.org/wiki/Special:BotPasswords) (grants "Edit existing pages",
"Create, edit, and move pages" and "Upload new files"). Store it once in Windows Credential Manager as a generic credential:
address `corpus-mute-commons`, user name `Mrchristian@<bot name>`. Without it the script asks for the password.

A run can be repeated: files already on Commons are not uploaded again and only get a missing caption or missing statements,
other values already there are left alone, and any Commons warning stops the run. All 51 covers were uploaded on 2026-12-24.

### Wikidata upload

```powershell
python mute-er-model\etl\upload_to_wikidata.py --only MI002,MI042,MI045            # dry run
python mute-er-model\etl\upload_to_wikidata.py --only MI002,MI042,MI045 --upload --summary "..."   # up to 9 issues
```

All 51 issues were uploaded on 2026-12-24 (48 new items, 3 completed), linked to
[Corpus Mute (Q142959222)](https://www.wikidata.org/wiki/Q142959222). `output/wikidata_items.csv` lists the item of each issue;
keep it in git, it prevents duplicates. Do not import the older `output/wikidata_quickstatements.txt`: it would create the issues again.

| Wikidata | Value |
|---|---|
| Label, description, alias | issue label; "issue of Mute magazine, May 1995"; issue ISSN token |
| `P31`, `P1433`, `P478`, `P433` | issue; Mute Magazine (`Q6943763`); volume; issue number |
| `P577`, `P1476`, `P407`, `P123` | month of publication; title (not season names); English; Mute Publishing |
| `P18` | cover on Wikimedia Commons |
| `P973` | issue page on metamute.org; item on corpus.metamute.org |
| `P528` | issue ISSN token, catalogue Corpus Mute, issued by Mute Publishing |
| `P212` | ISBN-13, only if valid and used by one issue (12 issues, see `docs/isbn-issues.md`) |

The ISSN is only on the magazine item. The login is the bot password described above. A run can be repeated: only missing
values are added, and other values on Wikidata are left alone.

`upload_to_wikibase.py wikidata` writes the links back to Corpus Mute (`Wikidata item`, P20) from `output/wikidata_items.csv`.

## What the ETL does

- Parses issue strings into structured fields:
  - `volume`, `number`, `issue_title`
  - `publication_year`, `publication_month`, `publication_date_iso`
  - `issn_print`, `issn_issue_token`, `issue_identifier_local`
  - `isbn` when present
- Preserves ordering with separate sort keys:
  - `sort_key_chronological`
  - `sort_key_printed`
  - `sort_key_final`
- Excludes rows that are not issue records (for example entries without inventory number) and records them in the QA report.
- Adds QA columns for manual completion and checking.

## Run

1. Create and activate a virtual environment (if not already done).
2. Install dependency:

```powershell
.venv\Scripts\python.exe -m pip install openpyxl
```

3. Run ETL:

```powershell
.venv\Scripts\python.exe mute-er-model\etl\normalize_issues.py
```

## Manual QA workflow

Before preparing any Wikidata upload draft, manually review these fields in `issues_normalized.csv`:

- `issue_title`
- `volume`, `number`
- `publication_date_iso`
- `cover_url_or_reference`
- `language`

Use `issues_qa_report.csv` to review excluded rows and summary counts.

## TDM from Issue URLs

You can harvest article links from each issue page, then build article and contributor lists.

Script:

- `mute-er-model/etl/tdm_issue_articles.py`

Outputs:

- `mute-er-model/output/issue_article_links.csv`
- `mute-er-model/output/articles_catalog.csv`
- `mute-er-model/output/contributors_catalog.csv`
- `mute-er-model/output/tdm_crawl_report.csv`

### Pilot run for one issue only

```powershell
.venv\Scripts\python.exe mute-er-model\etl\tdm_issue_articles.py --limit 1 --suffix pilot1
```

Pilot output files:

- `mute-er-model/output/issue_article_links_pilot1.csv`
- `mute-er-model/output/articles_catalog_pilot1.csv`
- `mute-er-model/output/contributors_catalog_pilot1.csv`
- `mute-er-model/output/tdm_crawl_report_pilot1.csv`
