# The spec `la-view add` reads

YAML (with PyYAML) or JSON. Five keys: `view`, `nodes`, `links`, and `source` and `sources` for
the relationships it adds; another key is refused.
[The example](../assets/examples/order-data-flow.yaml) is complete and runs against
[the example model](../assets/examples/acme-shop.trig).

```yaml
view:
  label: Order data flow        # required; a new name …
  use_existing: false           # … or the name of an empty diagram, with true
  folder: Data flows            # optional: an arch:Folder, by its name or IRI
  viewpoint: am4vp:…            # optional: only when every box fits it
  lang: en                      # optional: the name's language; default, the model's labels'

source: https://example.org/acme/decisions/ADR-7   # optional: what the relationships it adds come from

nodes:                          # key: one box
  web-shop: {label: Web shop, x: 40, y: 160}
  order:    {element: me:…, x: 240, y: 160, w: 120, h: 55}
  stock:    {label: Stock, x: 260, y: 300, parent: warehouse}
  customer: {label: Customer}   # no x and y: la-view places it

links:                          # one line = one relationship of the model
  - {from: web-shop, to: order, type: WriteAccess}
  - {from: payments, to: order, type: ReadAccess, bends: [[400, 87], [400, 175]]}
  - {from: a, to: b, relationship: mr:…, points: [[160, 187], [240, 187]]}
  - {from: payments, to: order, type: ReadAccess, create: {derivedFrom: auto}}
```

## view

| Key | |
|---|---|
| `label` | the view's name (`skos:prefLabel`). A name another view has is refused, unless `use_existing` |
| `use_existing` | `true` fills the diagram of that name, when it has no boxes yet; its viewpoint and folder stay |
| `folder` | puts the new view in that folder (`dcterms:isPartOf`), found by `schema:name` or IRI |
| `viewpoint` | `arch:viewConformsToViewpoint`, as a prefixed name or IRI |
| `lang` | the name's language tag |

## nodes

| Key | |
|---|---|
| `label` | the element's name, matched as la-model matches one: as written, else case, spaces, hyphens and underscores aside. A name several elements have is refused with their IRIs, to give one as `element`; a name none has, with the closest names |
| `element` | or the element by IRI: a full IRI, `prefix:local`, or its local name (`3f2c…`) |
| `x`, `y` | the top-left corner, whole pixels, absolute — nested boxes too. Leave both out and la-view places the box (below); one without the other is refused |
| `w`, `h` | the size. Left out: la-gram's 120 × 55, or as large as the boxes inside need; a box la-view places with nothing inside is as wide as its name needs |
| `parent` | the key of the box it is drawn inside (`arch-vis:inNode`) |

An element is placed once in a view.

### Boxes la-view places

A box without `x` and `y` goes in a row of the band its element is in. A metamodel's diagrams
keep its elements in bands, top first: for ArchiMate, motivation, strategy, business,
application, technology, implementation and migration. A class the model declares is in its
superclass's band. A box of no band, such as ArchiMate 4's processes, functions and services,
which belong to no one domain, goes in the band most of the boxes it is related to are in, by a
line of the spec or a relationship of the model; else in a row below the bands.

- A band of more than six boxes takes several rows. In a row, boxes are ordered to keep lines
  short and crossings few, each as near above or below the boxes it is linked to as the row
  allows, 80px apart.
- The placed boxes start at (40, 40), or 80px below the boxes the spec places itself.
- Inside a box, they go 40px from its sides and top, under its name, and below the boxes the
  spec places in it. The box grows to hold them, unless the spec gives its `w` and `h`; then
  boxes that do not fit are a problem.
- A box with `x` and `y` inside a placed box is a problem: give both or neither.

The report says which band each placed box went in (`placed: …`), and the JSON report gives every
box's `x`, `y`, `w` and `h`, with `placed` and `band`. To move a box by hand, copy them into the
spec and change what needs it.

## links

| Key | |
|---|---|
| `from`, `to` | box keys: the relationship's source and target, whatever the arrow looks like. A relationship whose type has no direction (`arch:undirected` in its metamodel, as ArchiMate's Association) may be given either way round: the line is drawn as the relationship runs, its `points` or `bends` reversed, and the report says so by its `from` and `to` |
| `type` | its class: `ReadAccess`, `am4:ReadAccess` or an IRI. A bare name is looked for among the model's relationship types, then in the metamodels la-gram bundles |
| `relationship` | or the relationship itself, by IRI or local name |
| `pick` | the one to draw when several relationships of the type join the two |
| `points` | the whole route: first point on the source's border, last on the target's, bends between |
| `bends` | the corners only; the ends are put on the boxes, so the first and last bend must be level with their box |
| *(neither)* | a straight line where the boxes overlap in x or y, else a Z through the middle between them; when that would run through a box, along another line or end where another line ends, a route around them ([layout-and-routing.md](layout-and-routing.md)) |
| `create` | add the relationship when the model has none (below) |

Every segment of a route is horizontal or vertical.

### create

| Value | Adds |
|---|---|
| `true` | a relationship of `type`, as la-gram writes one |
| `{derivedFrom: auto}` | the same, derived by ArchiMate's DR3 from the source's Assignment to a behaviour that has a relationship of the same type to the target, both stated in the model: marked `prov:wasDerivedFrom` both, with a `skos:definition` naming the rule |
| `{derivedFrom: [iri, …], definition: "…"}` | marked as derived from the relationships named |
| `predicate: am4:accesses` | the plain predicate, for a type the metamodels la-gram bundles do not know |
| `source: …` | what this relationship comes from, instead of the spec's `source`; `[]` for nothing |

Another key in `create` is refused. So is a `type` of a metamodel the model does not conform to,
as `la-model add` refuses it: the type of a relationship added is core's, one of a metamodel the
model conforms to, or one the model's relationships have already. `la-gram-git check` would not
report it.

Each relationship added is marked `arch:approvalState arch:Proposed`, for a person to approve,
`prov:wasDerivedFrom` the premises of `derivedFrom` and its sources, and with
`la-view add --agent IRI`, `prov:wasAttributedTo` that agent. One added with neither a source nor
`derivedFrom` is warned of. [view-serialization.md](view-serialization.md) shows what each of
these writes.

## source

What the relationships the view adds come from: a decision record, a document, a meeting. It
marks those relationships, not the view. One, or a list, each written as:

- an IRI, `<IRI>` or `prefix:local`;
- the name of a document of `sources:` (below), or of a concept of the model;
- a mapping, for a part of a document or of a recording, written as a fragment of its IRI:

| Mapping | Written as |
|---|---|
| `{iri: IRI, lines: [41, 42]}` | `IRI#line=40,42`: lines 41 to 42, counted from 1 (RFC 5147, RFC 7763) |
| `{iri: IRI, file: notes.md, quote: "…"}` | `IRI#line=…`: the lines the quote is on, in the file |
| `{iri: IRI, chars: [1200, 1265]}` | `IRI#char=1200,1265`, from 0, the end after the last character; plain text only |
| `{iri: IRI, time: [754, 781]}` | `IRI#t=754,781`: seconds, or `"12:34"`, `"1:02:03"` (Media Fragments 1.0) |
| `{iri: IRI, time: "12:34"}` | `IRI#t=754`: from then to the end |

`file` is the document's copy here, relative to the spec: with it, lines and characters must lie
inside it, and a quote must be in it once (give `lines` too, to say which). A quote is matched
with spaces and line endings read as one space, then case aside, then, in Markdown, without
`*`, `_` and `` ` ``. `sources:` names each document once, for its parts to refer to:

```yaml
sources:
  review: {iri: https://example.org/acme/notes/2026-12-09-order-review.md, file: review.md}
source: {document: review, quote: "Payments reads every order"}
```

A problem in the spec's `source` is reported once, as `source: …`.
