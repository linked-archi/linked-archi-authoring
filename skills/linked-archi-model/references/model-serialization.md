# How elements and relationships are stored in a model file

`la-model` writes all of this; read it to understand a report, or to check a diff by hand.
la-gram's own reference is *File formats and vocabulary* in its documentation. The examples come
from adding [the example spec](../assets/examples/order-events.yaml) to the example model of
linked-archi-view. `m:` is the model's namespace, `me:` its `element/`, `mr:` its
`relationship/`, `mv:` its `view/`, `mf:` its `folder/` and `mp:` its `provenance/`. A UUID is
shortened to `…`, or written as the element's name where that helps: `me:order-events`.

## Graphs and names

A TriG file holds the model in four graphs, named in the model's namespace:

| Graph | Holds |
|---|---|
| `{ns}graph/model` | the `arch:Model`, the folders, and the folder each concept is in |
| `{ns}graph/semantic` | elements, relationships and views |
| `{ns}graph/views` | the boxes and lines of views |
| `{ns}graph/provenance` | every `prov:` statement |

Turtle has one graph for all of them. A new element is `{ns}element/{uuid}`, a new relationship
`{ns}relationship/{uuid}`, as in every Linked.Archi tool; `{ns}` is the model's
`vann:preferredNamespaceUri`, else its IRI without `model`. A name the model has is never changed.

## An element

```turtle
me:order-events a am4:ApplicationComponent;
    dcterms:created "2026-12-16T07:33:04.285Z"^^xsd:dateTime;
    dcterms:modified "2026-12-16T07:33:04.285Z"^^xsd:dateTime;
    skos:definition "Publishes each change of an order once, for the applications that follow orders."@en;
    skos:prefLabel "Order events"@en;
    arch:approvalState arch:Proposed;
    arch:inModel m:model.
# in the model graph, with folder:
me:order-events dcterms:isPartOf mf:….
# in the provenance graph:
me:order-events prov:wasDerivedFrom <https://example.org/acme/decisions/ADR-7>;
    prov:wasAttributedTo <https://example.org/acme/agents/model-drafter>;   # with --agent
    prov:generatedAtTime "2026-12-16T07:33:04.285Z"^^xsd:dateTime;
    prov:wasGeneratedBy mp:edit-….
```

A name, a definition and a folder: this version sets no other property.

## A relationship

A relationship is written in two forms, as la-gram writes one it creates: the plain triple,
which any RDF tool can query, and a resource of its class, which views draw and properties hang
off.

```turtle
me:order-events am4:assignedTo me:publish-order-changes;   # the plain triple
    am4:qualifiedAssignment mr:….                          # the way in from the source
mr:… a am4:Assignment;
    dcterms:created "2026-12-16T07:33:04.285Z"^^xsd:dateTime;
    dcterms:modified "2026-12-16T07:33:04.285Z"^^xsd:dateTime;
    rdf:reifies <<(me:order-events am4:assignedTo me:publish-order-changes)>>;
    arch:approvalState arch:Proposed;
    arch:inModel m:model;
    arch:source me:order-events;
    arch:target me:publish-order-changes.
# in the provenance graph: prov:wasDerivedFrom, prov:wasAttributedTo and the record, as an element's
```

The predicate (`am4:assignedTo`) and the pointer (`am4:qualifiedAssignment`) come from the
metamodel. `assets/relationship-forms.json` holds them for the metamodels la-gram bundles; for
another, the model's own relationships of the type are read, else core's
`arch:hasQualifiedRelationship`, which is la-gram's fallback too. The element a relationship starts
at gains the plain triple and the pointer, so the edit changes it and records that (below).

## Proposed, for a person to approve

Every element and relationship `add` writes is marked `arch:approvalState arch:Proposed`, from
core's governance vocabulary: the skill proposes, and a person decides. In la-gram, *Approval
state* is among each concept's properties: whoever reviews the change sets it to Approved
(`arch:Approved`), or deletes the concept. What is still proposed:

```sparql
PREFIX arch: <https://meta.linked.archi/core#>
SELECT ?concept WHERE { ?concept arch:approvalState arch:Proposed }
```

## Where it comes from

`prov:wasDerivedFrom` names the spec's sources: a decision record, a document, the part of a
recording where it was said (`…#t=754,812`), or a concept of the model. Like
`prov:wasAttributedTo`, it is a statement of origin on the concept and not part of the record of
an edit: la-gram's next edit replaces the record and leaves both. It does not follow later
changes: an element a person reworks stays derived from what it was proposed from; the record says
who changed it last, and Git what changed.

## A new model

`la-model new` writes what la-gram writes when it starts a model:

```turtle
# in the model graph:
m:model a arch:Model;
    dcterms:created "2026-12-16T07:35:52.223Z"^^xsd:dateTime;
    dcterms:modified "2026-12-16T07:35:52.223Z"^^xsd:dateTime;
    vann:preferredNamespacePrefix "m";
    vann:preferredNamespaceUri "https://example.org/acme/depot/";
    skos:prefLabel "Acme depot"@en;
    arch:modelConformsToMetamodel am4mm:ArchiMate4.
# in the semantic graph:
mv:… a arch:Diagram, arch:View;
    dcterms:created "2026-12-16T07:35:52.223Z"^^xsd:dateTime;
    dcterms:modified "2026-12-16T07:35:52.223Z"^^xsd:dateTime;
    skos:prefLabel "Default View"@en;
    arch:inModel m:model.
```

- **The first diagram, *Default View*.** la-gram makes one when it opens a model that has none,
  so a file without it would not come out of la-gram's *Save* as it went in.
- **The namespace.** Give the model's own with `--namespace`. Without it, one is minted as la-gram
  mints one, `https://example.org/{metamodel}/{uuid}/` (`https://example.org/archimate/3f2c…/`
  for ArchiMate 4), and the report says so.
- **The metamodels.** `--metamodel` takes ArchiMate4, the default, ArchiMate3.2,
  ArchitectureDecisions, ArchitectureProcesses or Basic, the metamodels la-gram bundles, or an IRI.
  Repeat it for several.

## The record of an edit

Each command records its edit as la-gram records its own, so that la-gram's provenance panel shows
when a concept last changed, and with what. `add` changes the model, every element and
relationship it adds, and every element a relationship starts at; `new` makes the model and its
first diagram.

```turtle
# with the concept, in its graph:
me:order-events dcterms:created "2026-12-16T07:33:04.285Z"^^xsd:dateTime;   # when the edit makes it
    dcterms:modified "2026-12-16T07:33:04.285Z"^^xsd:dateTime.
# in the provenance graph:
me:order-events prov:generatedAtTime "2026-12-16T07:33:04.285Z"^^xsd:dateTime;
    prov:wasGeneratedBy mp:edit-….
mp:edit-… a prov:Activity;
    prov:endedAtTime "2026-12-16T07:33:04.285Z"^^xsd:dateTime;
    prov:startedAtTime "2026-12-16T07:33:04.285Z"^^xsd:dateTime;
    prov:wasAssociatedWith <https://example.org/acme/agents/model-drafter>,     # with --agent
        <https://github.com/linked-archi/linked-archi-authoring/releases/tag/v0.2.0#linked-archi-model>.
<https://github.com/linked-archi/linked-archi-authoring/releases/tag/v0.2.0#linked-archi-model> a prov:SoftwareAgent,
        schema:SoftwareApplication;
    schema:name "linked-archi-model";
    schema:softwareVersion "0.2.0".
```

The agent is the skill at its version, named by the page of that release of the package with the
skill's name after a `#`, since the package's skills are released together. With `--agent IRI`, the
activity names the agent that ran the skill too, and what the edit makes, the elements, the
relationships and a new model, is `prov:wasAttributedTo` it. A time is UTC, to the millisecond,
as la-gram saves it.

A concept names only the edit that last changed it: la-gram's next edit of the concept, an
approval among them, replaces the skill's record. An activity no concept names any more is
removed, and so is a person, or an earlier version of the skill, that no activity names then. Git
keeps the history: `git log -p` on the model file shows every record.

## How the file is laid out

la-gram writes a model the same way every time: subjects and predicates in order, prefixes per
kind (`me:`, `mr:`, `mv:`, `mf:`, `mp:`, `mg:`). `la-model` writes only RDF and has
`la-gram-git fix` lay the file out that way, so a diff shows the new subjects and the few lines
where a new value joined one the model has: the plain triple and the pointer on the element a
relationship starts at, and the record of the edit on each concept it changes. Comments in a model
file are not kept, by la-gram either.

## A model without a drawing

When no view of a model has a box (`arch-vis:ArchNode`), la-gram, as it opens the model, places
every element in a grid on its first diagram, with the relationships between them, and saves them
so. It records that as an edit of its own, of the model and the diagram. `add` warns of it.
Before the model is opened in la-gram, draw a view of what matters with linked-archi-view, or tell
the user that la-gram will lay the elements out in a grid.
