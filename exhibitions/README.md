# Exhibitions

Linked open data for exhibitions of Mute magazine. So far: *Shelf Life: Launching the Mute Magazine Archive*, Slade School
of Fine Art, UCL East, from 30 November 2026.

> **DRAFT.** The Linked Art records and the nanopublications are drafts and may still change. The nanopublications are not
> published; signed test copies are on the nanopub test server only.

| Path | Content |
|---|---|
| [`xml/`](xml/mute-exhibitions.xml) | The source data and its DTD. **Edit here.** |
| [`model/`](model/exhibition-model.json) | Classes and properties, with Wikidata, CIDOC CRM and Linked Art equivalents |
| `scripts/` | Check, load into Wikibase, export |
| `linked-art/` | Linked Art JSON-LD, generated. `index.html` is the [viewer page](https://mute-publishing.github.io/corpus-mute/exhibitions/linked-art/) |
| `nanopub/` | Nanopublications, generated, unsigned drafts; `test/` has the signed copies sent to the test server |

- Data model and open points: [docs/slade-mute-exhibition.md](../docs/slade-mute-exhibition.md)
- How to load, export and publish: [docs/exhibition-linked-data.md](../docs/exhibition-linked-data.md)
- Permanent addresses for the records, **decision open**: [docs/permanent-addresses.md](../docs/permanent-addresses.md)

The model and the two export scripts are adapted from
[Linked Open Exhibition](https://github.com/NFDI4Culture/linked-open-exhibition) (MIT, see
[scripts/LICENSE-linked-open-exhibition](scripts/LICENSE-linked-open-exhibition)).
