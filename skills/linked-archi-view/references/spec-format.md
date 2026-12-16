# The spec `la-view add` reads

YAML (with PyYAML) or JSON. Three keys: `view`, `nodes`, `links`.
[The example](../assets/examples/order-data-flow.yaml) is complete and runs against
[the example model](../assets/examples/acme-shop.trig).

```yaml
view:
  label: Order data flow        # required; a new name …
  use_existing: false           # … or the name of an empty diagram, with true
  folder: Data flows            # optional: an arch:Folder, by its name or IRI
  viewpoint: am4vp:…            # optional: only when every box fits it
  lang: en                      # optional: the name's language; default, the model's labels'

nodes:                          # key: one box
  web-shop: {label: Web shop, x: 40, y: 160}
  order:    {element: me:…, x: 240, y: 160, w: 120, h: 55}
  stock:    {label: Stock, x: 260, y: 300, parent: warehouse}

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
| `label` | the element's name, matched exactly; it must name one element |
| `element` | or the element by IRI: a full IRI, `prefix:local`, or its local name (`3f2c…`) |
| `x`, `y` | the top-left corner, whole pixels, absolute — nested boxes too |
| `w`, `h` | the size; 120 × 55 when left out, la-gram's default |
| `parent` | the key of the box it is drawn inside (`arch-vis:inNode`) |

An element is placed once in a view.

## links

| Key | |
|---|---|
| `from`, `to` | box keys: the relationship's source and target, whatever the arrow looks like |
| `type` | its class: `ReadAccess`, `am4:ReadAccess` or an IRI. A bare name is looked for among the model's relationship types, then in the metamodels la-gram bundles |
| `relationship` | or the relationship itself, by IRI or local name |
| `pick` | the one to draw when several relationships of the type join the two |
| `points` | the whole route: first point on the source's border, last on the target's, bends between |
| `bends` | the corners only; the ends are put on the boxes, so the first and last bend must be level with their box |
| *(neither)* | a straight line where the boxes overlap in x or y, else a Z through the middle between them |
| `create` | add the relationship when the model has none (below) |

Every segment of a route is horizontal or vertical.

### create

| Value | Adds |
|---|---|
| `true` | a relationship of `type`, as la-gram writes one |
| `{derivedFrom: auto}` | the same, derived by ArchiMate's DR3 from the source's Assignment to a behaviour that has a relationship of the same type to the target, both stated in the model: marked `prov:wasDerivedFrom` both, with a `skos:definition` naming the rule |
| `{derivedFrom: [iri, …], definition: "…"}` | marked as derived from the relationships named |
| `predicate: am4:accesses` | the plain predicate, for a type the metamodels la-gram bundles do not know |

Each relationship added is marked `arch:approvalState arch:Proposed`, for a person to approve, and
with `la-view add --agent IRI`, `prov:wasAttributedTo` that agent.
[view-serialization.md](view-serialization.md) shows what each of these writes.
