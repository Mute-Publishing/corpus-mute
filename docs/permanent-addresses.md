# Permanent addresses for the Linked Art records

**Status: open, decision needed.** Facts checked on 2 January 2027.

The question: which service should provide the permanent web addresses of the 219 Linked Art JSON-LD records in
[`exhibitions/linked-art/`](../exhibitions/linked-art/)?

## What is needed

| Need | Status |
|---|---|
| A permanent address for **each file**, which returns the JSON-LD | **open, this document** |
| A persistent identifier (PID) for the **dataset** | Zenodo: one DOI per version, and one for all versions |
| Versions | Zenodo keeps each published version, GitHub the full history |
| Long-term preservation | Zenodo, run by CERN, [for at least the next 20 years](https://help.zenodo.org/guides/nih/element3/) |

The address of a record is written into the record itself (`id`), into the links between records and into the
nanopublications. It must be known before publishing, stay the same in every version, and be able to move to another host.

**Decide before the nanopublications are published.** They cannot be changed afterwards.

## Why a repository alone is not enough

- **Zenodo** allows [100 files per deposit](https://help.zenodo.org/docs/deposit/manage-files/), and there are 219. The DOI is
  for the whole deposit and opens a web page, not a record.
- **DARIAH-DE Repository** gives [every file its own DOI and Handle](https://doc.repository.de.dariah.eu/resolving.html), but only
  when it is published, so the files cannot contain them. They identify one fixed version. Storage is
  [guaranteed for 10 years](https://doc.de.dariah.eu/FAQs-zum-DARIAH-DE-Repository/), and nothing can be deleted.
- **RADAR4Culture** keeps data for
  [at least 25 years](https://radar.products.fiz-karlsruhe.de/en/radarabout/radar4culture), with one DOI per dataset.

So the address should come from a **redirect service**: it stays the same and points to wherever the files are, at present
GitHub Pages. All the options below depend on someone keeping the files online and the redirect up to date.

## Options

| | Who stands behind it | Cost | Setup |
|---|---|---|---|
| **A. w3id.org** | Six organisations, by pledge | free | ready, waiting for approval |
| **B. ePIC Handle** | GWDG (Göttingen) and international partners | €45 once, €45 a year | prefix needed, one Handle per record |
| **C. PURL** | Internet Archive | no charge found | account, one rule for all records |
| **D. ARK** | ARK Alliance, registry at the California Digital Library | number is free | may need our own resolver |
| **E. Own domain** | Mute | domain and hosting | on our own server |

### A. w3id.org

Example: `https://w3id.org/corpus-mute/linked-art/event/EXH001`

- For: made for linked data. Browsers get the readable page and programs get the JSON. Tested with all 219 records. The
  redirects are [public on GitHub](https://github.com/perma-id/w3id.org).
- Against: **no formal institutional guarantee.** It is run by
  [six organisations](https://docs.w3id.org/overview/), mostly technology companies, that have pledged to keep it going; each has full
  access, so it can survive the loss of several. W3C hosts the community group but
  [is not involved in running the service](https://w3id.org/). Changes depend on volunteers.

### B. ePIC Handle

Example: `https://hdl.handle.net/21.XXXXX/EXH001`

- For: run by [GWDG](http://docs.gwdg.de/doku.php?id=en:services:application_services:pid:start), a research computing centre,
  as part of an international consortium. It uses the Handle System, which DOIs also use. Each target can be changed.
- Against: prefixes go to institutions, so Mute may need a partner. 219 Handles have to be registered and maintained (by
  script). A yearly fee. A Handle normally has one target, so browsers would probably get the JSON, not the readable page.

### C. PURL

Example: `https://purl.archive.org/corpus-mute/linked-art/event/EXH001.json`

- For: run by the [Internet Archive](https://purl.archive.org/help), a large non-profit. One "partial" rule covers all records.
  We could change it ourselves.
- Against: no written guarantee found. The rule only adds the rest of the path, so addresses would need `.json` at the end,
  or the files would have to be published differently. Browsers get the JSON.

### D. ARK

- For: made for archives and museums. A number for the institution is
  [free for "stable memory organisations"](https://arks.org/about/ark-naans-and-systems/).
- Against: Mute would have to qualify, and probably run a resolver, so permanence would depend on Mute again.

### E. Own domain

Example: `https://corpus.metamute.org/linked-art/event/EXH001`

- For: full control, no third party, and the same domain as the catalogue.
- Against: lasts only as long as Mute pays for the domain and runs the server. No outside institution.

## Recommendation

- **If an institution must stand behind the addresses: B, ePIC Handle**, if the answers below are good.
- **If a working, widely used linked data solution is enough: A, w3id.org.** It is ready and costs nothing.

In both cases: files on GitHub Pages, dataset on Zenodo. If GitHub Pages closes, put the files from Zenodo on another host and
change the redirect.

## Questions to answer first

**To GWDG** (ePIC Handle):

1. Can Mute get a prefix, or does it need a partner such as TIB?
2. How long is the service guaranteed, in writing?
3. What does it cost now? (The prices above come from a search result; the GWDG page itself could not be opened.)
4. What happens to existing Handles if the yearly fee is no longer paid?
5. Can we choose the last part ourselves, such as `EXH001`?
6. Can one Handle send browsers to a page and programs to the JSON?

**To TIB** (service.ldm@tib.eu), if Leibniz Data Manager is of interest. Its service could not be opened for this check:

1. Can it host Mute's data?
2. Does the address of a file stay the same when the file is replaced, and are old versions kept?
3. Can each file have its own DOI?

**For Mute:**

1. Is the pledge behind w3id.org enough, or is an institution required?
2. Who looks after the redirect in the long term, besides Simon Worthington?
3. Zenodo dataset: who are the authors, and is the licence CC0 (as in the nanopublications) or CC BY-SA 4.0 (as in the README)?

## Where things stand

- The published records still use `https://mute-publishing.github.io/corpus-mute/exhibitions/linked-art/...`.
- w3id.org: request [perma-id/w3id.org#7725](https://github.com/perma-id/w3id.org/pull/7725) is open. They do not delete addresses
  that are in use. **If the answer is not w3id.org, close it before it is accepted.**
- The branch [`w3id-addresses`](https://github.com/Mute-Publishing/corpus-mute/tree/w3id-addresses) has all records with w3id.org
  addresses. Do not merge it before the redirect works.
- Zenodo: [10.5281/zenodo.25906065](https://doi.org/10.5281/zenodo.25906065) is a test copy of the whole repository, with the old
  addresses. Do not cite it for the records.

## After the decision

**w3id.org:** wait for approval, test the redirect, then merge `w3id-addresses`.

**Another service:** close the w3id.org request, set up the redirect and test it. Then start from the `w3id-addresses` branch,
which already leaves out `.json`, change `DEFAULT_BASE` in
[build_linked_art.py](../exhibitions/scripts/build_linked_art.py), and export again. Handles without the folder name
(`EXH001` instead of `event/EXH001`) also need a small change in the script and the viewer.

**In both cases:** send new test nanopublications, and publish the dataset on Zenodo when the records are final. Then update this
page.
