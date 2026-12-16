# The spec `la-model add` reads

YAML (with PyYAML) or JSON. Five keys: `source`, `sources`, `lang`, `elements`, `relationships`.
[The example](../assets/examples/order-events.yaml) is complete. It runs against the example
model of linked-archi-view, `assets/examples/acme-shop.trig` in that skill.

```yaml
source: https://example.org/acme/decisions/ADR-7    # what the change comes from: one, or a list
lang: en                                            # optional: the language of names and definitions

elements:                               # each is one new element
  - name: Order events                  # required, one line
    type: ApplicationComponent          # required: its class
    definition: Publishes each change of an order once.
  - name: Publish order changes
    type: am4:Function
    folder: Data flows                  # optional: a folder the model has
    source: {iri: https://example.org/acme/meetings/2026-12-03.mp4, time: ["12:34", "13:32"]}   # its own

relationships:                          # each is one new relationship
  - {type: Assignment, from: Order events, to: Publish order changes}
  - {type: ReadAccess, from: Publish order changes, to: Order}
  - {type: Flow, from: Web shop, to: Order events, definition: Every change of an order.}
```

## The change

| Key | |
|---|---|
| `source` | what every entry comes from, unless it gives its own (below) |
| `sources` | the documents the sources name parts of, each once, by a name of the spec's (below) |
| `lang` | the language tag of names and definitions; by default the one most of the model's names have, else `en` |
| `elements`, `relationships` | lists; one of them at least |

## elements

| Key | |
|---|---|
| `key` | the entry's name in the spec, unique: a relationship's `from` or `to` may give it, and the JSON report gives it with the IRI minted. Optional |
| `name` | the element's name (`skos:prefLabel`), one line. Required |
| `type` | its class (below). Required |
| `definition` | what it is (`skos:definition`) |
| `folder` | a folder of the model, by name or IRI, that the element is put in (`dcterms:isPartOf`). A folder is not made |
| `source` | what this entry comes from, instead of the change's; `[]` for nothing |
| `duplicate` | `true` adds it although the model or the spec has an element of that type and name |

### type

An element's type is one la-gram offers in its palette for the model: a class of a metamodel the
model conforms to (`arch:modelConformsToMetamodel`), or of Linked.Archi core, under
`arch:Element`, not a relationship and not abstract. Written as:

- its local name, `ApplicationComponent`, or its name, `Application Component`. Case, spaces,
  hyphens and underscores are ignored;
- a prefixed name, `am4:ApplicationComponent`, with a prefix the model or the skill knows;
- an IRI, `<https://meta.linked.archi/archimate4/onto#ApplicationComponent>`.

A class the model declares under one of those types (a specialization) is a type too, and so is
a type the model's elements already have. A metamodel's type wins over core's of the same name.
The types come from `assets/element-types.json`, built from the metamodels la-gram bundles. A
model that conforms to a metamodel the table does not know takes that metamodel's types by IRI,
and the report says they are not checked.

`add` refuses three kinds of type. A type of a metamodel the model does not conform to is
refused, and the message names the metamodel. A class that is no element type is refused, and
so is a name that matches no type; both messages give the closest names.

## relationships

| Key | |
|---|---|
| `key` | as an element's |
| `type` | its class: `ReadAccess`, `am4:ReadAccess` or an IRI. Required. A bare name is looked for among the model's relationship types, then in the metamodels la-gram bundles, the one the model conforms to first |
| `from`, `to` | its source and target, whatever the arrow looks like: the `key` of an element the spec adds, or an element's name or IRI. The element can be the model's, or one the spec adds. Required |
| `definition` | `skos:definition` |
| `source` | as an element's |
| `duplicate` | `true` adds it although the model or the spec has a relationship of that type between the same two elements |

A key is looked for first, as written. A name is matched as written, then case, spaces, hyphens
and underscores aside; a name several elements have is refused, and the message lists their IRIs
to choose from. A new element named as one of the model's is given a `key`, for its relationships
to name it by. The type must be of
a metamodel the model conforms to, or of core. Whether the metamodel allows it between the two
elements' types is for `la-gram-git check` to say, with the metamodel's shapes: `add` refuses
what fails there.

## source

What the change comes from: a decision record, a document, a meeting's recording or its
transcript. One, or a list, each written as:

- an IRI: `https://example.org/acme/decisions/ADR-7`, given as it is, a fragment too;
- a prefixed name: `adr:ADR-7`, with a prefix the model knows;
- the name of a document of `sources:` (below), or of a concept of the model, such as a decision
  the model records;
- a mapping, for a part of a document or of a recording, written as a fragment of its IRI:

| Mapping | Written as |
|---|---|
| `{iri: IRI, lines: [41, 42]}` | `IRI#line=40,42`: lines 41 to 42, counted from 1 (RFC 5147, RFC 7763) |
| `{iri: IRI, file: notes.md, quote: "…"}` | `IRI#line=…`: the lines the quote is on, in the file |
| `{iri: IRI, chars: [1200, 1265]}` | `IRI#char=1200,1265`, from 0, the end after the last character; plain text only |
| `{iri: IRI, time: [754, 781]}` | `IRI#t=754,781`: seconds, or `"12:34"`, `"1:02:03"` (Media Fragments 1.0) |
| `{iri: IRI, time: "12:34"}` | `IRI#t=754`: from then to the end |

RFC 5147 counts positions between lines from 0, so `#line=40,42` is lines 41 and 42, and the
mapping says it as a person does. A Markdown document's part is given by lines or a quote: RFC
7763 defines `line=` alone for it. `file` is the document's copy here, relative to the spec:
with it, lines and characters must lie inside it, and a quote must be in it once; give `lines`
too, to say which. A quote is matched with spaces and line endings read as one space, then case
aside, then, in Markdown, without `*`, `_` and `` ` ``.

`sources:` names each document once, so that entries refer to its parts by that name:

```yaml
sources:
  adr: https://example.org/acme/decisions/ADR-7
  review: {iri: https://example.org/acme/notes/2026-12-09-order-review.md, file: review.md}
source: adr
elements:
  - name: Order events
    type: ApplicationComponent
    source: {document: review, quote: "publish each change of an order once"}
```

Each entry is marked `prov:wasDerivedFrom` its sources. The report lists them once, numbered,
and marks each entry with the numbers of its own; when every entry has the same, they are
listed once and no entry is marked. An entry without a source is added all the same, and the
report names it: ask what it comes from, rather than leave it out. A problem in the change's
`source` is reported once, as `source: …`.

## What is refused

Nothing is written while the report lists a problem. `add` refuses:

- a key it does not know, an entry that is not a mapping, and a spec that adds nothing;
- an element without a name or a type, or of a type it cannot take (above);
- a second element of a type and name the model has: refer to it by its name instead. Set
  `duplicate: true` only when the source means another one. Two such elements in the spec are
  refused the same way;
- a relationship of a type between two elements that already have one of that type, unless
  `duplicate: true`;
- an end, a folder or a source it cannot find, and a part of a document that is not in its
  file. The message gives the closest names, the folders the model has, or the closest line;
- a result `la-gram-git check` fails on, when the model passed it.

It warns of an element named as one of another type the model has, of entries without a source,
and of a model without a drawing. Each problem and warning names the entries it is about,
`element 2` or `relationship 1`, counted from 1 in the spec's order, and so does each line of
what `la-gram-git check` finds; `add-model-report.json` gives them as `entries`.
[model-serialization.md](model-serialization.md) shows what each entry writes.
