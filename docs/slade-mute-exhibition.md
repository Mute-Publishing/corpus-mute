# Slade Mute exhibition: data model

Status: **version 0.1, 31 December 2026. In the local and the production Wikibase** (<https://corpus.metamute.org>), not on
Wikidata. The nanopublications are on the test server only.
How to change, load, export and publish the records: [exhibition-linked-data.md](exhibition-linked-data.md).

*Shelf Life: Launching the Mute Magazine Archive* opened on 30 November 2026 at the Slade School of Fine Art, UCL East,
One Pool Street. It had two parts: a permanent shelf display of the donated magazines, and a temporary exhibition of
prints of the 51 covers.

## Records

| ID | Item | Record | Dates | Place | Objects |
|---|---|---|---|---|---|
| `EXH001` | Q75 | Shelf Life: Launching the Mute Magazine Archive (umbrella record) | from 2026-11-30 | UCL East | through its two parts |
| `EXH002` | Q76 | Shelf Life: Mute magazine shelf display | from 2026-11-30, permanent | Slade Studio | 51 magazine copies, `MC001`-`MC051` |
| `EXH003` | Q77 | Shelf Life: exhibition of Mute magazine covers | 2026-11-30 to 2026-12-31 | Slade Studio corridor | 51 cover prints, `CP001`-`CP051` |

- **Organizers** of all three: Slade School of Fine Art, Slade Art+Tech Research Lab, Pauline van Mourik Broekman and
  Simon Worthington.
- **Cover prints:** new prints made by the Bartlett Print Room on 20 November 2026, recorded once as production `PRD001`.
- The numbers match the issues: `MC001` is a copy of issue `MI001`, and `CP001` reproduces its cover.

## Model

Based on the [Linked Open Exhibition (LOE) model](https://github.com/NFDI4Culture/linked-open-exhibition/blob/main/data-models/data-models.qmd).

```mermaid
erDiagram
    EXHIBITION |o--o{ EXHIBITION : "part of"
    EXHIBITION }o--|| PLACE : "location"
    EXHIBITION }o--o{ ORGANIZATION : "organizer"
    EXHIBITION }o--o{ PERSON : "organizer"
    WORK }o--o{ EXHIBITION : "exhibited at"
    WORK }o--|| OBJECT_TYPE : "instance of"
    WORK }o--o| PRODUCTION : "produced by"
    PRODUCTION }o--o{ ORGANIZATION : "creator"
    WORK }o--o| ISSUE : "exemplar of (magazine copy)"
    WORK }o--o| ISSUE : "reproduces cover of (cover print)"
```

`ISSUE` is the existing [Mute issue](../mute-er-model/Mute_ER_model.md) (Q4-Q54). The issue items were not changed.

**An issue is not an exhibited object.** An issue is a publication; what stood on the shelf is one physical copy of it,
and what hung in the corridor is a print of its cover. Each copy and print therefore has its own item. This keeps the
production date of a print apart from the publication date of the issue.

### Differences from LOE

| LOE | Here | Why |
|---|---|---|
| CSV source files | One XML file with a DTD | Same method as the Mute issues |
| no link from a work to a publication | `exemplar of`, `reproduces cover of` | Connects the exhibits to the 51 catalogued issues |
| `part of exhibition`, exported as a travelling exhibition | `part of`, exported as a plain exhibition | The umbrella record is not a tour |
| `local ID` | `exhibition record ID` | Corpus Mute already has `Mute issue ID` (P2), for issues only |
| statements without sources | references | Shows which facts come from the Slade and which from the project team |
| labels in English and German | English | As in the rest of Corpus Mute |

### Properties

| Property | Corpus Mute | Wikidata | CIDOC CRM |
|---|---|---|---|
| instance of | P1 (existing) | P31 | P2 has type |
| title | P4 (existing) | P1476 | P102 has title |
| Wikidata item | P20 (existing) | | P1 is identified by |
| creator (of a production) | P24 (existing) | P170 | P14 carried out by |
| exhibition record ID | P25 | | P1 is identified by |
| start date, end date | P26, P27 | P580, P582 | P4 has time-span |
| location | P28 | P276 | P7 took place at |
| organizer | P29 | P664 | P14 carried out by |
| part of | P30 | P361 | P9i (exhibition), P107i (organization), P89 (place) |
| official website | P31 | P856 | P129i is subject of |
| produced by | P32 | | P108i was produced by |
| date of creation | P33 | P571 | P4 has time-span |
| exhibited at | P34 | P608 | P16i was used for |
| exemplar of | P35 | P1574 | P128 carries |
| reproduces cover of | P36 | P144 (nearest match) | P65 shows visual item |
| note | P37 | | P3 has note |
| ORCID iD, AAT ID | P38, P39 | P496, P1014 | P1 is identified by |
| reference URL, reference note | P40, P41 | P854, none | used in references |

Classes: exhibition Q57, work Q58, production Q59, person Q60, organization Q61, place Q62, object type Q63.
The machine-readable version is [exhibition-model.json](../exhibitions/model/exhibition-model.json). Corpus Mute and
Wikidata numbers are unrelated: P31 here is `official website`, Wikidata P31 is `instance of`.

## Sources

| ID | Source | Supports |
|---|---|---|
| `SRC001` | [Slade event page](https://www.ucl.ac.uk/slade/project/slade-art-and-technology-research-lab/shelf-life-launching-the-mute-magazine-archive-20261130-1730/) | title, opening date, loans |
| `SRC002` | [Slade news report](https://www.ucl.ac.uk/slade/news/13968/shelf-life-launching-the-mute-magazine-archive) | the two displays, places, "until the end of the year" |
| `SRC003` | Statement by the Corpus Mute project team, 31 December 2026 | organizers, that all 51 were shown, prints and their maker, dates |

## Confirmed

By the project team on 31 December 2026:

- The covers exhibition closed on 31 December 2026.
- All 51 prints were made on 20 November 2026.
- The names of the two displays stay as they are. They are descriptive, not official titles.
- The loaned copies of the earlier Slade-published *Mute* (UCL Special Collections) stay a note on `EXH001`; they are not
  listed one by one.

The Linked Art records may be published, marked as DRAFT. The nanopublications are **not** to be published yet.

## To confirm

1. **Type of the prints.** They are typed as [reproductions](http://vocab.getty.edu/aat/300015643) because the printing
   technique is not recorded. Technique and size could be added.
2. **Credits.** The [exhibition book](../quarto-book/index.qmd) thanks Lily Chasioti and Amin Haghpanah for designing and
   installing the shelf. They are not recorded; LOE has a `participant` property that could be used.
3. **Simon Worthington and Mrchristian.** The new item for Simon Worthington (Q68) is not linked to Q56 (Mrchristian, the
   Commons user credited for the cover images). Decide whether they should be.

## Wikidata

Nothing has been added to Wikidata. Before doing so, check for existing items and
[Wikidata's notability requirements](https://www.wikidata.org/wiki/Wikidata:Notability). The exhibition may qualify; the
102 individual copies and prints probably do not need items there.
