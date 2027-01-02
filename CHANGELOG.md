# Changelog

## 2027-01-02

### Permanent addresses for the Linked Art records

- The 219 records and the nanopublication drafts now use `https://w3id.org/corpus-mute/linked-art/...` instead of `github.io`
  addresses, without `.json` at the end. w3id.org redirects to GitHub Pages, so the files can move without changing the records.
- The test nanopublications of 31 December still contain the old addresses.

### Codeberg mirror

- `main` is now copied to <https://codeberg.org/Mute/Corpus-Mute> after every push (`mirror-codeberg.yml`). The old content
  there was replaced. GitHub stays the main repository for now. See `docs/codeberg-mirror.md`.

### Local stack: query updater not started

- `wdqs` took about 2 min 15 s to start on a laptop, longer than its health check allowed, so `up -d` never started
  `wdqs-updater` and new edits did not reach SPARQL. `docker-compose.override.local.yml` now allows 5 minutes.
- Production is not affected (`wdqs` starts there in about 5 seconds) and was not changed.

## 2026-12-31

### Slade exhibition as linked data

- New folder `exhibitions/`: XML source, model, scripts, 219 Linked Art records and 3 unsigned nanopublications for
  *Shelf Life* at the Slade. See `docs/slade-mute-exhibition.md` (model) and `docs/exhibition-linked-data.md` (guide).
- Local wiki: 17 properties (P25-P41), 7 classes (Q57-Q63) and 116 records (Q64-Q179) with the new
  `local-load.sh exhibitions`. The 51 issue items were not changed.
- `upload_to_wikibase.py` also accepts full dates (`YYYY-MM-DD`).
- Main Page: with the new items the issue list needed more than the 100 lookups MediaWiki allows and showed a Lua error.
  `Module:MuteIssues` now stops after 25 items that are not issues, and `local-load.sh pages` purges the cached module.
- Synced to production (`sync-env.sh local-to-prod`); production had no edits of its own. Backup taken first:
  `/var/backups/mute-wikibase/pre-sync-20261231-200854.sql.gz`. Verified: all 220 entities match local, SPARQL has 179 items.
- After the sync the new item pages failed for up to 25 minutes (`DivergingEntityIdException`): the web server still had
  old revisions in memory, and SPARQL skipped the failing items. Fixed by reloading Apache and resetting SPARQL again. Both
  sync directions now reload Apache right after the restore.
- The 3 nanopublications were signed and sent to the nanopub **test** server (`build_nanopub.py --publish-test`).
- Main Page: new section `Exhibitions` with links to the three records, local and production. `load-wiki-pages.sh` now also
  purges the cached pages.
- GitHub Pages: `publish-book.yml` now also publishes `exhibitions/linked-art/`, so the record addresses work.
- Main Page: links to the Linked Art records and the nanopublications, both marked DRAFT. The nanopublications stay unpublished.
  The Main Page links to their copies on the nanopub test server.
- Linked Art viewer `exhibitions/linked-art/index.html`: shows the records in readable form with cover images.

## 2026-12-24

### QA status v1.0 (local and production)

- All 51 issues changed from `draft` to `v1.0` (P17). The value is `QA_STATUS` in `etl/csv_to_xml.py`; new step
  `upload_to_wikibase.py status` (`local-load.sh status`, `server-load.sh status`) writes it to existing issues.
- The P17 description now names release versions. Compared before and after on both wikis: nothing else changed.
- Production backup taken first: `/var/backups/mute-wikibase/20261224-103628`.

### Issues on Wikidata

- One Wikidata item for each of the 51 issues with `etl/upload_to_wikidata.py`: 48 created, 3 existing ones completed
  (Q115859890, Q136720524, Q115486489), each with its Commons cover. New item for the catalogue: Corpus Mute (Q142959222).
- Corrected on existing items: cover of Vol 1 No. 0, "published in" of No. 9 (was London), year in the description of No. 3.
- `output/wikidata_items.csv` records the items. See `mute-er-model/README.md`, "Wikidata upload".
- Corpus Mute links back: `Wikidata item` (P20) filled in on all 51 issues, local and production, with the new step
  `upload_to_wikibase.py wikidata`. Compared before and after: nothing else changed. Production backup taken first:
  `/var/backups/mute-wikibase/20261224-134408`.

### Cover images on Wikimedia Commons

- All 51 covers uploaded to `Category:Mute (magazine) covers` with `etl/upload_to_commons.py`, including captions and
  structured data. See `mute-er-model/README.md`, "Wikimedia Commons upload".

## 2026-12-23

### Production query service (WDQS) ran out of memory

- The kernel had killed WDQS 15 times since 2026-11-20. The image defaults (1 GB heap plus a 1000 MB write cache outside the
  heap) did not fit its 1 GB container. Now `HEAP_SIZE: 512m` and `writeCacheBufferCount=100`, set in
  `docker-compose.override.prod.yml` and the new `config/wdqs-RWStore.properties`.
- Both must change together: a first try with only the smaller heap failed ("Direct buffer memory") and took SPARQL down for
  about 5 minutes until it was rolled back. The final setting was tested locally on a copy of the store first.
- On production: about 700 MB used under heavy queries, no swap, all 51 issues still found.
- Removed three committed `__pycache__` files and added `__pycache__/` to `.gitignore`.

### Cover images on production

- Added the 51 covers to <https://corpus.metamute.org> with `server-load.sh extend`, `images` and `covers` (not a database
  sync, which replaces all content and does not copy files). New there: P21-P24, Q55, Q56, three category pages, 51 files.
- Pushed `mute-local-settings.php` (image limits), `mute-issues.xml` and `upload_to_wikibase.py`. No restart was needed.
- Backup taken first: `/var/backups/mute-wikibase/20261223-101924`.
- Verified: all 80 entities and 51 file checksums match the local wiki, all thumbnails render, SPARQL and search count 51.

### Local stack without Docker Desktop (WSL and Linux)

- `local-load` and `sync-env` are now Bash scripts (`local-load.sh`, `sync-env.sh`) that run in WSL and on Linux. The `.ps1`
  files keep their options (except `-Python`; set `PYTHON` for the `.sh` script instead) and call them through WSL.
- `sync-env` refuses a source with no items, so a new, empty local wiki cannot overwrite production.
- `upload_to_wikibase.py`: new step `reconcile` compares `bootstrap.<target>.json` with the wiki and drops IDs that no longer
  exist; `local-load` runs it before loading. `bootstrap` leaves the licence and author items to `extend`, which
  `local-load all` now runs after the import, so a rebuilt wiki gives the issues the same IDs as production (MI001 = Q4).
- `upload_to_wikibase.py` finds existing issues by reading the items instead of searching. The search index lags behind new
  edits, so the first real load skipped 25 covers, and re-running an import too soon could have created duplicates.
- `local-load.sh` waits for OpenSearch, which starts more slowly than the wiki.
- Verified on the new local stack with a real load: 51 issues (Q4-Q54 = MI001-MI051), 51 files, 51 image statements, and the
  largest cover's thumbnail renders. `sync-env` has only been tested with stubbed docker/ssh, not against production.

## 2026-12-17

### Cover images for the 51 issues (local)

- New Wikibase properties `image` (P21, `localMedia`, aligned to Wikidata P18), `copyright license` (P22, P275) and
  `Commons category` (P23, P373); new item Q55 `CC BY-SA 4.0` (Wikidata Q18199165). Created with the new
  `upload_to_wikibase.py extend` step.
- New steps `images` (uploads `images/mute-covers/*.jpg` with a file page: issue link, source, licence, categories; creates
  Category pages) and `covers` (image statement on every issue with licence and the three Commons categories as qualifiers).
  Both idempotent. `local-load.ps1` has the modes `extend`, `images`, `covers`.
- New `etl/make_cover_images_csv.py` -> `output/cover_images.csv`; DTD and `csv_to_xml.py` gain `<cover_image>`;
  `xml/mute-issues.xml` has 51 `<cover_image>` blocks (DTD valid).
- `mute-local-settings.php`: `$wgMaxImageArea = false` and larger ImageMagick shell limits (covers up to 320 MP).
- Cover files are renamed to the issue label and gitignored (`/images/mute-covers/`).
- Verified locally: 51 files, 51 image statements, SPARQL `wdt:P21` count 51, thumbnails of the largest covers render.
- Fixed: `output/issues_normalized.csv` had Excel-mangled ISBNs (21 rows, `9.78096E+12`) and lost leading zeros in
  `issue_identifier_local` (9 rows). Regenerated with `normalize_issues.py`; `csv_to_xml.py` now reproduces the XML unchanged
  (only the `generated` date differs). Remaining source-data ISBN problems (truncated, bad check digit, duplicates, insert)
  are listed in `docs/isbn-issues.md`.
- Authors added: `Mrchristian` (Commons user page URL) and `Mute magazine`. New property `creator` (P24, Wikidata P170),
  new item Q56 `Mrchristian` (series item Q2 is reused for Mute magazine). `cover_images.csv` gains `author_urls`; the DTD
  has `author+` with an optional `url`; the XML has 102 `<author>` elements (patched in place). Creator qualifiers set on all
  51 image statements (SPARQL: 51) and an Author line on the 51 file pages.
- Commons upload prepared (not uploaded): `etl/make_commons_upload.py` writes `output/commons_upload.csv` (file name, wikitext
  with `{{Information}}` and `{{Cc-by-sa-4.0|Mrchristian, Mute magazine}}`, categories, comment, sha1). Read-only check: no name or content clash on Commons.
- Not done yet: production load (server in maintenance), Wikimedia Commons upload.

## 2026-11-22

### English always shown, whatever the browser language (production)

- `config/mute-local-settings.php`: `$wgULSLanguageDetection = false;`. UniversalLanguageSelector no longer switches
  anonymous visitors to the browser's `Accept-Language`, so item pages (labels, descriptions, interface) show English.
  Visitors can still choose a language explicitly (`?uselang=`, language selector).
- Deployed on production: previous file kept as `/opt/mute-wikibase/config/mute-local-settings.php.bak-20261122`;
  `wikibase` and `wikibase-jobrunner` restarted. Checked with `Accept-Language: de/es/fr`: pages come back `lang="en"`.
  Local picks it up on its next `restart wikibase`.

### Print labels for the 51 issues (Avery J8159, QR code + item data)

- New `mute-er-model/etl/make_issue_labels.py`: reads the 51 issues (P2) in sort-key order (P16) from the query service,
  creates a short link for each item page with the wiki's UrlShortener API (paced at 13 s because of the extension's rate
  limit; cached in `mute-er-model/output/issue_short_links.csv`), draws the QR codes locally with `segno` and writes
  `labels.html` / `labels.pdf` (3 A4 sheets, 24 labels of 63.5 x 33.9 mm each) via headless Edge/Chrome.
- Label: QR code (full `https://` short link) and three lines: short URL without `https://`, sort key (P16), `ISSN` token (P9).
- Created the 51 short links on production (`/r/6` to `/r/x`); all redirect (301) to their own item. Q12 carries the ISSN token
  `1356-7748-X8`; it is printed as held on the wiki.
- Not yet checked: the sheet margins (assumed, not from Avery's template), a test print on plain paper (`test-grid.pdf`) and
  a phone scan of a QR code. Documented in `docs/url-shortener.md`, section "Printing labels with QR codes and item data".

### Short links and QR codes for wiki pages and items (local + production)

- The UrlShortener extension only offers "Get shortened URL" in the Tools sidebar (Vector etc.) or in Minerva's mobile view,
  so with Minerva as the desktop skin there was no way to it. `config/mute-local-settings.php` now adds the same entry to
  Minerva's "..." page menu on desktop (hook `SkinTemplateNavigation::Universal`), and sets
  `$wgUrlShortenerQrCodeShortenLimit = 0` so QR codes always encode the short link.
- Verified locally in the browser on `Item:Q4`: the entry opens a popup with the short link (`/r/8`), the alternative link,
  the QR code and a working "Download QR code" (`qrcode.svg`); both links redirect (301) to the item. Other hosts
  (wikidata.org) are still refused.
- **Deployed to production** (backup first: `/var/backups/mute-wikibase/20261122-093800`; previous settings file in
  `/opt/mute-wikibase/config/bak-20261122-093801`): pushed `mute-local-settings.php` (checksum matches local, `php -l` clean),
  restarted `wikibase` + `jobrunner`. Verified on https://corpus.metamute.org/: the "Get shortened URL" entry is in the "..."
  menu of `Item:Q4`; the popup shows the short link (`/r/6`), the alternative (`/r/_v`), the QR code and a working
  "Download QR code" (`qrcode.svg`, valid SVG); both links redirect (301) to the item; `wikidata.org` URLs are refused
  (`urlshortener-error-disallowed-url`); `Special:UrlShortener` loads; `wgUrlShortenerQrCodeShortenLimit` is 0. Short links
  `/r/6` and `/r/_v` were created during testing and point at `Item:Q4`.
- Guide updated: `docs/url-shortener.md`, section "Short links and QR codes for wiki pages and items".

## 2026-11-21

### Query UI "Short URL" fixed: own URL shortener instead of TinyURL (local + production)

- The Query UI link shortener failed with 403 for long query URLs (TinyURL behind Cloudflare). It now uses MediaWiki's
  `UrlShortener` extension (`REL1_46`, cloned into `wikibase-suite/config/extensions/`, gitignored): short links are
  `https://corpus.metamute.org/r/N`, created by `POST /w/api.php action=shortenurl` on the same origin.
- Traefik: new `shorturl-router` / `shorturl-rewrite` in `config/traefik-dynamic.yml` rewrite `/r/CODE` to
  `/wiki/Special:UrlRedirector/CODE` (Apache has no `/r/` rule). Frontend configs use `"urlShortener": "local"`; the patched
  `init.mjs`/`embedInit.mjs` add that provider (generated by the new `scripts/patch-wdqs-shortener.sh`, tested against the
  stock `wikibase/wdqs-frontend:2` files). The TinyURL `/shorten` proxy was removed from `wdqs-frontend-entrypoint.sh`.
- `urlshortcodes` is excluded from `sync-db.sh` / `sync-env.ps1`. `server-branding.sh` now installs the extension and
  runs `update.php --quick`.
- **Deployed to production** (backup first: `/var/backups/mute-wikibase/20261121-160550`; replaced config files in
  `/opt/mute-wikibase/config/bak-20261121-160539`). Verified on https://corpus.metamute.org/: a 2,085-character query URL
  shortens to `/r/3`, redirects (301) back to the query, unknown codes give 404, and the UI button shows the short link.
  `/r/3` is a test link (padded dummy query).
- New documentation for other Wikibase operators: [`docs/url-shortener.md`](docs/url-shortener.md).

## 2026-11-20

### Branding, Minerva skin, de/es term languages and Main Page issue list (local + production)

- Site name **Corpus Mute**, logo `images/Mute_logo_2011-.jpg`, **Minerva** as default skin with **MobileFrontend**
  (branch `REL1_46`, installed in `wikibase-suite/config/extensions/`, gitignored) giving the mobile view and the footer
  Mobile view / Desktop switcher, a **Query** link in the Minerva left menu, and German then Spanish after English in the
  item "In more languages" box. All in `wikibase-deploy/config/mute-local-settings.php`, mounted by both override files and
  included from `wikibase-suite/config/LocalSettings.php` (generated, gitignored).
- Main Page now lists the 51 issues by volume, read live from the items by a Lua module (`Module:MuteIssues`,
  `config/Module-MuteIssues.lua`; page text in `config/main-page.wiki`). Loaded by `local-load.ps1 -Mode pages` and
  `load-wiki-pages.sh`.
- **Deployed to production** (backup first: `/var/backups/mute-wikibase/20261120-203143`): pushed the files, ran the new
  `scripts/server-branding.sh` (clone MobileFrontend, append the include to the server's `LocalSettings.php`, recreate
  `wikibase` + `jobrunner` with `up -d`), then `load-wiki-pages.sh`. Verified on https://corpus.metamute.org/: Minerva
  skin, logo, Query menu link, Mobile view footer link, German/Spanish rows, 51-issue list, all HTTPS endpoints 200.

### Production back online on 8.3.0, content synced from local

- Production restarted (stack only; host `nginx` left stopped and disabled, Traefik owns 80/443) on
  `wikibase/wikibase:8.3.0` / MediaWiki 1.46.2 after the 2026-11-19 precautionary shutdown. Cold backup of the stopped
  volumes first: `/var/backups/mute-wikibase/pre-upgrade-8.3.0/`. `docker-compose.override.prod.yml` now has the 8.3.0 tags and
  the `-DwikibaseConceptUri` setting; the stale WDQS journal was cleared before start so Blazegraph rebuilt it.
  `server-verify.sh` and public checks pass (HTTPS 200 on `/`, `/query/`, `/tools/quickstatements/`, valid Let's Encrypt cert).
- First real `sync-env.ps1 -Direction LocalToProd` run: production content replaced with local (54 items, 20 properties,
  76 pages, 90 revisions on both sides). Safety backup `/var/backups/mute-wikibase/pre-sync-20261120-173901.sql.gz`. After
  the WDQS reset SPARQL returns 51 issues without a `PREFIX` line and both Query UI examples run on the live site.
- **Not done (the incident follow-ups below are still open):** rotate the `id_wikibase_sync` SSH key and admin password,
  review SSH/UFW/fail2ban, copy backups off the server. The restart was made on your explicit instruction, as-is.

- Local stack upgraded from `wikibase/wikibase:8.2.1` to **8.3.0** (MediaWiki 1.46.2; PHP 8.3.37 security fixes, new
  `Special:OntologyPresets`, DB updates on every web start). `wdqs-frontend` 2.2.2 and `quickstatements` 1.2.4 came in
  via their floating tags. Pre-upgrade dump: `wikibase-deploy/backups/sync/local-pre-upgrade-8.3.0-*.sql`
  (gitignored). Verified: all containers healthy, counts unchanged (54 items, 20 properties, 76 pages), SPARQL 51,
  search, admin login, both Query UI examples. **Production still on 8.2.1** and the prod override is unchanged.

- Fixed the local Query UI failing every query with "Invalid URL": the persisted `wdqs-frontend-config.json` had an empty
  host (`http://:8091/...`). Regenerated; both examples now run in the UI (HTTP 200). The server's copy of that file
  has not been checked (production offline).

- Example queries (`wikibase-deploy/config/sparql-examples.wiki`) no longer hard-code `PREFIX wdt: <https://corpus.metamute.org/...>`.
  Both override files now pass `-DwikibaseConceptUri` to `wdqs`, so `wdt:` etc. are predefined per environment and the
  same examples run on localhost and on the server. Applied and verified locally (both examples return rows, page
  reloaded). **Production not yet changed** (offline): needs the updated prod override, a WDQS journal reset, and a
  reload of the examples page (`load-wiki-pages.sh`, or `sync-env.ps1`).

- Local Wikibase (`http://localhost:8091/`) loaded with the same data as production: schema P1-P20, Q1-Q3, 51 issues
  (Q4-Q54), `Project:SPARQL/examples`. New `wikibase-deploy/scripts/local-load.ps1`. SPARQL count verified (51).
- New operator sync between local and production: `scripts/sync-env.ps1 -Direction LocalToProd|ProdToLocal`
  (content-only DB replace, users/OAuth kept, safety backup, search reindex, WDQS reset). Tested locally (dump/restore
  round trip, search reindex, WDQS reset); not run against production, which is still offline.

## 2026-11-19

### Production taken offline (security incident, precaution)

- Following a security incident with no known harmful effects so far, `corpus.metamute.org` (`178.105.222.174`) was
  taken offline as a precaution.
- All 9 containers of the `mute-wikibase-prod` compose project were stopped (traefik, wikibase, wikibase-jobrunner,
  mysql, elasticsearch, wdqs, wdqs-updater, wdqs-frontend, quickstatements). Ports 80/443 have no listeners.
- The host `nginx` service was stopped and disabled (it was already inactive; no nginx container exists).
- No data, volumes, backups or config were deleted, so they are available for forensics and recovery.
- Containers use `restart: unless-stopped`, so they will not come back on reboot after a manual stop.
- The service stays offline until the incident is resolved. To restore it, follow
  "Taking production offline and restarting it" in `wikibase-deploy/README.md`.

### Follow-ups (not yet done)

- Rotate the `id_wikibase_sync` SSH key (passphrase-free, root access) and the Wikibase admin password.
- Consider restricting SSH (port 22) in the Hetzner firewall and disabling SSH password authentication.
- Copy the nightly backups off the server.

## 2026-11-18

- Production Wikibase Suite deployed at `https://corpus.metamute.org/` (see `wikibase-deploy/README.md`).
- Schema bootstrapped (P1-P20) and 51 issues loaded as Q4-Q54.
