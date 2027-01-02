# Exhibition records: load, export and publish

Step-by-step guide for the exhibition records in [`exhibitions/`](../exhibitions/README.md). What the records contain and
why: [slade-mute-exhibition.md](slade-mute-exhibition.md).

```text
exhibitions/xml/mute-exhibitions.xml
        |-- upload_exhibitions.py --> Wikibase (local, then synced to production)
        |-- build_linked_art.py ----> exhibitions/linked-art/*.json
        '-- build_nanopub.py -------> exhibitions/nanopub/*.trig (unsigned drafts)
```

The XML is the source. Correct it there and run the steps again; edits made in the exported files are overwritten.

## 1. Set up (once)

Only the checks and exports need Python packages (Python 3.12). Loading into Wikibase does not.

```powershell
python -m venv .venv-exhibitions
.\.venv-exhibitions\Scripts\python.exe -m pip install -r exhibitions\requirements.txt
```

Use that `python.exe` for the commands below.

## 2. Edit and check the XML

Edit [mute-exhibitions.xml](../exhibitions/xml/mute-exhibitions.xml), then:

```powershell
python exhibitions\scripts\exhibition_data.py
```

This checks the DTD, links, dates and identifiers, and counts the objects per exhibition. `src` names the sources of a
statement; they become references in Wikibase. Dates are `YYYY-MM` or `YYYY-MM-DD`.

## 3. Load the local Wikibase

The wiki must be running (see the [deployment README](../wikibase-deploy/README.md)). From `wikibase-deploy`:

```powershell
.\scripts\local-load.ps1 -Mode exhibitions -Dry    # preview
.\scripts\local-load.ps1 -Mode exhibitions
```

In WSL or Linux: `bash scripts/local-load.sh exhibitions [--dry]`.

- It can be run again at any time: records are found by their `exhibition record ID`, and only differences are sent.
- A corrected date, place or other single value replaces the old one. Labels and descriptions follow the XML.
- **Nothing is deleted.** A value that is on the wiki but not in the XML, for example a removed organizer, is reported as
  "only on the wiki". Remove it by hand.
- On a new, empty wiki load the issues first (`-Mode all` does everything in the right order).

## 4. Export Linked Art and nanopublications

```powershell
python exhibitions\scripts\build_linked_art.py
python exhibitions\scripts\build_nanopub.py
```

**Linked Art:** 219 records. Nothing is written unless all are valid against the official Linked Art 1.0 schemas and all
links between them work.

| Folder | Content |
|---|---|
| `event/`, `set/` | the exhibitions, and the group of objects shown in each |
| `object/` | magazine copies (`MC`) and cover prints (`CP`), with the production of the prints |
| `text/`, `image/` | the 51 issues and their covers, linked to Wikidata, Corpus Mute and Wikimedia Commons |
| `person/`, `group/`, `place/`, `concept/` | people, organizations, places, object types |
| `index.json`, `index.html` | list of records, and the page that shows them (see step 5) |

**Nanopublications:** one per exhibition. Each has the assertion in CIDOC CRM, its provenance (sources, and what only the
project team confirmed) and publication information (creator Simon Worthington, licence CC0).

## 5. Publish

Do these in order. Each one is public.

### Wikibase, local to production

The sync **replaces all production content** with the local content. Anything edited only on production is lost.

```powershell
.\scripts\sync-env.ps1 -Direction LocalToProd -DryRun
.\scripts\sync-env.ps1 -Direction LocalToProd
```

Then check that item pages open and that the Main Page lists the issues. If the Main Page shows an old version, purge it:

```powershell
foreach ($page in "Module:MuteIssues", "Main_Page") {
    Invoke-RestMethod -Method Post "https://corpus.metamute.org/w/api.php?action=purge&titles=$page&format=json"
}
```

If items fail with `DivergingEntityIdException`, the web server still has old revisions in memory. This happened at the
first sync of the exhibitions; the sync scripts now reload the web server themselves. To do it by hand, on the server:
`docker exec mute-wikibase-prod-wikibase-1 apachectl graceful`. Items that were failing while SPARQL reloaded are then
missing from query results: repeat step 5 of `server-sync.sh restore` (reset SPARQL).

### Linked Art on GitHub Pages

**Addresses.** Each record has a permanent address, for example <https://w3id.org/corpus-mute/linked-art/event/EXH001>.
[w3id.org](https://w3id.org/) redirects it to the files on GitHub Pages: browsers get the viewer page, programs get the JSON.
Always cite the w3id.org address, not the `github.io` one.

If the files move to another host, change the targets in
[`ids/corpus-mute/.htaccess`](https://github.com/perma-id/w3id.org/blob/master/ids/corpus-mute/.htaccess) with a pull request
to `perma-id/w3id.org`. The records stay as they are.

[publish-book.yml](../.github/workflows/publish-book.yml) publishes them together with the book. It runs when a change to
`quarto-book/` or `exhibitions/linked-art/` is pushed to `main`, and once a week.

**Viewer.** Linked Art has no shared network or viewer like that of nanopublications. The page
[index.html](../exhibitions/linked-art/index.html) shows the records in readable form, with cover images, links between records
and the JSON-LD. It opens at a record when you follow the record's address in a browser, for example
<https://w3id.org/corpus-mute/linked-art/event/EXH003>. It reads the JSON files and `index.json`,
which `build_linked_art.py` writes; the page itself is edited by hand. To try it before publishing:

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory exhibitions\linked-art
```

Then open <http://127.0.0.1:8765/>. The DRAFT note is in `index.html`; remove it there when the records are final.

Do not change the base address (`DEFAULT_BASE` in `build_linked_art.py`) or the record IDs once nanopublications are
published, because they contain the addresses.

### Nanopublications

**Test server.** This signs the drafts and sends them to the public test server, marked as examples. Signed copies are kept in
`exhibitions/nanopub/test/`.

```powershell
python exhibitions\scripts\build_nanopub.py --publish-test
```

It needs the `nanopub` package and the signing key in `.nanopub` in the home folder. The private key `id_rsa` must never be
shared or added to the repository. Every run creates new test copies if the content has changed. Sent on 31 December 2026:

| Exhibition | Test copy |
|---|---|
| `EXH001` | [RATXLZor65Qq...](https://test.registry.knowledgepixels.com/np/RATXLZor65Qqi5bkM69TlFDxwV9Opt4y1c90usuVbddkA) |
| `EXH002` | [RAfqOVTq9bHE...](https://test.registry.knowledgepixels.com/np/RAfqOVTq9bHE0ETWmnLlsQH-AYfwSKfMAd6P5ecIk1yQY) |
| `EXH003` | [RAIMmBo07RDB...](https://test.registry.knowledgepixels.com/np/RAIMmBo07RDBajsAIQnjb5q1aH5JorXed9ytQDbiazOuE) |

**Final publication.** The script has no option for it. A published nanopublication **cannot be changed**, only superseded or
retracted. So first settle the points under "To confirm" in the [data model](slade-mute-exhibition.md#to-confirm) and check
that the Linked Art addresses open. See also the
[Linked Open Exhibition guide](https://github.com/NFDI4Culture/linked-open-exhibition/blob/main/Documentation/linked-art-nanopub.qmd).

The RDF files can also be deposited as a dataset, for example on [Zenodo](https://help.zenodo.org/docs/deposit/). A deposit
does not publish them to the nanopublication network.

## Example queries

For the Query UI at <https://corpus.metamute.org/query/> or <http://localhost:8091/query/>; the numbers are the same.

Exhibitions:

```sparql
SELECT ?exhibition ?exhibitionLabel ?start ?end ?venueLabel ?partOfLabel WHERE {
  ?exhibition wdt:P1 wd:Q57 .
  OPTIONAL { ?exhibition wdt:P26 ?start }
  OPTIONAL { ?exhibition wdt:P27 ?end }
  OPTIONAL { ?exhibition wdt:P28 ?venue }
  OPTIONAL { ?exhibition wdt:P30 ?partOf }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en" }
}
ORDER BY ?exhibition
```

Cover prints in the exhibition, with the issue and its cover image, in order of publication:

```sparql
#defaultView:ImageGrid
SELECT ?object ?objectLabel ?issue ?issueLabel ?image ?date WHERE {
  ?object wdt:P34 wd:Q77 ; wdt:P36 ?issue .
  ?issue wdt:P7 ?date ; wdt:P16 ?sort .
  OPTIONAL { ?issue wdt:P21 ?image }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en" }
}
ORDER BY ?sort
```

## Main Page

The issue list on the Main Page checks item IDs one by one from Q4, and MediaWiki allows 100 such lookups per page. The
exhibition items (Q57-Q179) took it over that limit, so
[Module-MuteIssues.lua](../wikibase-deploy/config/Module-MuteIssues.lua) now stops after 25 items in a row that are not
issues. It uses 76 lookups. **Issues added from now on get IDs after Q179 and will not appear in the list** until the
module is changed.

## Undo

The local wiki was saved in full before the first load:
`wikibase-deploy/backups/sync/local-pre-exhibitions-20261231-194756.sql` (not in git). It can be restored with `sync-db.sh
restore`. After that, reset the search index and SPARQL store as `sync-env.sh` does, and run `upload_to_wikibase.py
reconcile`, which removes the new IDs from `bootstrap.local.json`.
