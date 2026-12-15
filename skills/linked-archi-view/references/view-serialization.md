# How a diagram is stored in a model file

`la-view add` writes all of this; read it to understand a report, or to check a diff by hand.
la-gram's own reference is *File formats and vocabulary* in its documentation. The examples are
from [the example model](../assets/examples/acme-shop.trig): `me:` is the model's `element/`, `mr:`
its `relationship/`, `mv:` its `view/`, and `mvd1cc3698:` one view's shapes. A UUID is shortened to
`…`, or, where it helps, written as the element's name: `me:payments` for `me:210984df-…`.

## Graphs and names

A TriG file holds the model in four graphs, named in the model's namespace:

| Graph | Holds |
|---|---|
| `{ns}graph/model` | the `arch:Model`, the folders, and the folder each concept is in |
| `{ns}graph/semantic` | elements, relationships, views, and what each view shows (`arch:inView`) |
| `{ns}graph/views` | geometry: boxes, lines, their routes |
| `{ns}graph/provenance` | every `prov:` statement |

Turtle has one graph for all of them. New IRIs follow the layout every Linked.Archi tool shares;
names the model has keep theirs:

| What | IRI |
|---|---|
| a view, relationship, element, folder | `{ns}view/{uuid}`, `{ns}relationship/{uuid}`, … |
| a box, a line | `{view}#node-{uuid}`, `{view}#link-{uuid}`, in its view's IRI |
| a route's list cells and points | `{link}-points-{i}`, `{link}-point-{i}` |

`{ns}` is the model's `vann:preferredNamespaceUri`, else its IRI without `model`.

## The four parts of a diagram

| Part | Graph | Statements |
|---|---|---|
| The view | semantic | `V a arch:View, arch:Diagram; skos:prefLabel "…"@en; arch:inModel M[; arch:viewConformsToViewpoint VP]` |
| What it shows | semantic | `arch:inView V` on every element drawn **and** every relationship drawn |
| Boxes | views | an `arch-vis:ArchNode` each |
| Lines | views | an `arch-vis:Link` each, with an `rdf:List` of `arch-vis:Point`s |

Drawn and `arch:inView` agree both ways; `la-view check` reports where they do not
(`inview-drift`). A view in a folder has `dcterms:isPartOf` the folder, in the model graph.

## A box

```turtle
mvd1cc3698:node-… a arch-vis:ArchNode;
    arch-vis:archElement me:…;
    arch-vis:bounds-h "55"^^xsd:double;
    arch-vis:bounds-w "120"^^xsd:double;
    arch-vis:bounds-x "240"^^xsd:double;
    arch-vis:bounds-y "280"^^xsd:double;
    arch-vis:inNode mvd1cc3698:node-…;     # only when drawn inside another box
    arch-vis:view mv:….
```

- **Coordinates are absolute**, nested boxes too, and may be negative. Whole numbers.
- **Nesting is drawing only.** A function drawn inside its component keeps its Assignment as a
  relationship of the model, not drawn in the view. Nesting with no relationship behind it is a
  finding (`nesting-without-relationship`).

## A line

```turtle
mvd1cc3698:link-… a arch-vis:Link;
    arch-vis:archRelationship mr:…;
    arch-vis:points mvd1cc3698:link-…-points-0;
    arch-vis:source mvd1cc3698:node-…;     # the box of the relationship's arch:source
    arch-vis:target mvd1cc3698:node-…;     # the box of its arch:target
    arch-vis:view mv:….
mvd1cc3698:link-…-point-0 a arch-vis:Point; arch-vis:point-x "440"^^xsd:double; arch-vis:point-y "307"^^xsd:double.
mvd1cc3698:link-…-point-1 a arch-vis:Point; arch-vis:point-x "360"^^xsd:double; arch-vis:point-y "307"^^xsd:double.
mvd1cc3698:link-…-points-0 rdf:first mvd1cc3698:link-…-point-0; rdf:rest mvd1cc3698:link-…-points-1.
mvd1cc3698:link-…-points-1 rdf:first mvd1cc3698:link-…-point-1; rdf:rest rdf:nil.
```

- **The point list is the whole route**: the first point on the source box's border, the last
  on the target's, the bends between. The route is optional in the vocabulary; `la-view add`
  always writes one.
- **Source and target follow the relationship**, not the arrow: a read access runs accessor →
  data object like a write; only the drawing puts the arrowhead at the reader.
- One line draws one relationship. To draw "A flows to B", the model needs a Flow A → B.

## Relationships a view adds

A relationship is written in two forms, as la-gram writes one it creates: the plain triple, which
any RDF tool can query, and a resource of its class, which views draw and properties hang off.

```turtle
me:payments am4:accesses me:order;                 # the plain triple
    am4:qualifiedAccess mr:….                      # the way in from the source
mr:… a am4:ReadAccess;
    rdf:reifies <<( me:payments am4:accesses me:order )>>;
    skos:definition "Derived: Payments is assigned to Take payment, which reads Order."@en;
    arch:inModel m:model;
    arch:inView mv:…;
    arch:source me:payments;
    arch:target me:order.
# in the provenance graph:
mr:… prov:wasDerivedFrom mr:…, mr:….               # the Assignment and the function's ReadAccess
```

The predicate (`am4:accesses`) and the pointer (`am4:qualifiedAccess`, which ReadAccess has from
Access) come from the metamodel. `assets/relationship-forms.json` holds them for the metamodels
la-gram bundles; for another, the model's own relationships of the type are read, else core's
`arch:hasQualifiedRelationship`, la-gram's fallback too.

Tell the user that this changes the model, not only a view:

- ArchiMate 4's derivation rule DR3 (a structural relationship, then a dependency) derives this
  access as valid, but as the general `am4:Access`. The view writes the specific kind
  (ReadAccess, WriteAccess) the function has, as a modelled relationship. It does not follow a
  change to the function's relationships: it goes stale if they change.
- A query that lifts access through assignment itself should skip these, or count them twice:
  `FILTER NOT EXISTS { ?r prov:wasDerivedFrom ?x }`.

## How the file is laid out

la-gram writes a model the same way every time: subjects and predicates in order, prefixes per
kind (`me:`, `mr:`, `mv:`, `mf:`, `mg:`) and per view (`mvd1cc3698:`). `la-view add` writes only
RDF and has `la-gram-git fix` lay the file out that way, so a diff shows the new statements and the
few lines where a new value joined an existing subject: an `arch:inView`, a pointer, a plain
triple. Comments in a model file are not kept, by la-gram either.
