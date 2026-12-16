"""The record of an edit, kept as la-gram keeps its own (DD-27 of the Linked.Archi design, *What a modeller records of its edits*).

`add` edits a model as la-gram does, and records the edit the same way, so that la-gram shows when a
concept changed and with what, for this skill's edits as for its own, and replaces the record at the
next edit:

- on each concept the edit changes (the model, a view, an element, a relationship), `dcterms:modified`,
  and `dcterms:created` when the edit makes it;
- in the provenance graph, the concept's `prov:wasGeneratedBy` the editing activity and its
  `prov:generatedAtTime`; the activity, `{ns}provenance/edit-{uuid}`, with its start and end and
  `prov:wasAssociatedWith` the skill at its version: a `prov:SoftwareAgent` named by that release's page
  and the skill's name (`…/releases/tag/v0.1.0#linked-archi-view`);
- when the caller names one, the agent that ran the skill, associated with the activity too. It is
  named only: the model says nothing more of it, so nothing of it is left behind when the activity
  goes, and la-gram's panel, which shows the activity's person and tool, still shows the skill;
- with that agent, what the edit makes (a view, a relationship) `prov:wasAttributedTo` it: a statement
  of origin on the concept, not part of the record, so that it stays when a later edit replaces the
  record, as `prov:wasDerivedFrom` does. Like that, it does not follow later changes.

Which concepts an edit changes is la-gram's rule (the kernel's `EditProvenance`): the subject of a
statement when it is the model or a member of it; the view of a shape; else what it is a part of, by the
link that leads to it. Every change is one to the model too. A concept names only the activity that last
changed it: an earlier one no concept names any more is removed, and then an agent no activity names
when it is the model's own (`{ns}provenance/…`) or this skill's. la-gram removes this skill's
activities as its own, as they are in `{ns}provenance/`, but leaves the skill's agent: an earlier
version's that no activity names is removed here.
"""
import datetime
import uuid

import pyoxigraph as ox

from . import SKILL, __version__
from .rdf import ARCH, DCT, PROV, RDF, SCHEMA, VIS, XSD, nn

NAME = SKILL
RELEASES = "https://github.com/linked-archi/linked-archi-authoring/releases/tag/"
# The package's skills share its releases: each is named by the release's page and its own name.
AGENT = f"{RELEASES}v{__version__}#{SKILL}"
# Written as a record of an edit: a change to these alone is none.
STAMPS = frozenset(DCT + p for p in ("created", "modified")) | frozenset(PROV + p for p in ("wasGeneratedBy", "generatedAtTime"))
# Links to what a resource is filed under, never to a part of it.
NOT_PART_OF = frozenset((DCT + "isPartOf", SCHEMA + "item", SCHEMA + "itemListElement"))


def timestamp(when=None):
    """An xsd:dateTime as la-gram saves one: UTC, to the millisecond, in its canonical form, the
    fraction's trailing zeros left out (`…:30.12Z`, `…:30Z`), as la-gram-git fix writes it."""
    when = (when or datetime.datetime.now(datetime.timezone.utc)).astimezone(datetime.timezone.utc)
    seconds, _, fraction = when.isoformat(timespec="milliseconds").removesuffix("+00:00").partition(".")
    fraction = fraction.rstrip("0")
    return ox.Literal(f"{seconds}.{fraction}Z" if fraction else f"{seconds}Z", datatype=nn(XSD + "dateTime"))


def stamp(model, store, added, when=None, agent=None):
    """Record the statements `added` to `model` as an edit of this skill's, run by `agent` if given.

    `store` is the model with them. Returns the activity's IRI, the concepts stamped, what to add
    (subject, predicate, object, graph kind) and what to remove (triples): the records it replaces.
    """
    when = when or timestamp()
    agent = None if agent == AGENT else agent
    ns = model.namespace
    activity = f"{ns}provenance/edit-{uuid.uuid4()}"
    model_iri = model.model_iri

    def values(s, p):
        return [q.object for q in store.quads_for_pattern(nn(s), nn(p), None)]

    def typed_prov(s):
        return any(o.value.startswith(PROV) for o in values(s, RDF + "type"))

    owners = {}

    def owner(term, seen=()):
        key = term.value
        if key in owners:
            return owners[key]
        if key in seen or len(seen) > 256 or not isinstance(term, ox.NamedNode):
            return None
        found = None
        if values(key, ARCH + "inModel") or nn(ARCH + "Model") in values(key, RDF + "type"):
            found = key
        elif values(key, VIS + "view"):
            found = values(key, VIS + "view")[0].value
        else:
            for q in store.quads_for_pattern(None, None, term):
                if q.subject.value != key and q.predicate.value not in NOT_PART_OF:
                    found = owner(q.subject, seen + (key,))
                    if found:
                        break
        owners[key] = found
        return found

    concepts = {owner(s) for s, p, _ in added if p.value not in STAMPS and not typed_prov(s.value)}
    stamped = sorted(c for c in concepts if c and (c == model_iri or values(c, ARCH + "inModel")))
    if model_iri not in stamped:
        stamped.insert(0, model_iri)
    created = {s.value for s, p, o in added if p.value == ARCH + "inModel" and o.value == model_iri}

    adds, removes, former = [], set(), set()

    def replace(s, p, o, kind):
        for old in values(s, p):
            removes.add(ox.Triple(nn(s), nn(p), old))
        adds.append((nn(s), nn(p), o, kind))

    for c in stamped:
        on_concept = "model" if c == model_iri else "semantic"
        replace(c, DCT + "modified", when, on_concept)
        if c in created and not values(c, DCT + "created"):
            adds.append((nn(c), nn(DCT + "created"), when, on_concept))
        former.update(o.value for o in values(c, PROV + "wasGeneratedBy"))
        replace(c, PROV + "wasGeneratedBy", nn(activity), "provenance")
        replace(c, PROV + "generatedAtTime", when, "provenance")
        if agent and c in created:
            adds.append((nn(c), nn(PROV + "wasAttributedTo"), nn(agent), "provenance"))
    for p, o in ((RDF + "type", nn(PROV + "Activity")), (PROV + "startedAtTime", when),
                 (PROV + "endedAtTime", when), (PROV + "wasAssociatedWith", nn(AGENT))):
        adds.append((nn(activity), nn(p), o, "provenance"))
    if agent:
        adds.append((nn(activity), nn(PROV + "wasAssociatedWith"), nn(agent), "provenance"))
    if not values(AGENT, RDF + "type"):
        for p, o in ((RDF + "type", nn(PROV + "SoftwareAgent")), (RDF + "type", nn(SCHEMA + "SoftwareApplication")),
                     (SCHEMA + "name", ox.Literal(NAME)), (SCHEMA + "softwareVersion", ox.Literal(__version__))):
            adds.append((nn(AGENT), nn(p), o, "provenance"))
    removes |= _unnamed(store, former - {activity}, set(stamped), ns)
    return activity, stamped, adds, removes


def _unnamed(store, activities, restamped, ns):
    """The statements of the earlier activities no concept names after the edit, and of the agents no
    activity names then, where they are the model's own or this skill's: the agents of the activities
    removed, and this skill's at any version."""
    def own(iri):
        return iri.startswith(f"{ns}provenance/") or iri.startswith(RELEASES)

    gone = set()
    agents = {q.subject.value for q in store.quads_for_pattern(None, nn(RDF + "type"), nn(PROV + "SoftwareAgent"))
              if q.subject.value.startswith(RELEASES)}
    for a in activities:
        naming = {q.subject.value for q in store.quads_for_pattern(None, nn(PROV + "wasGeneratedBy"), nn(a))}
        if not own(a) or naming - restamped:
            continue
        for q in store.quads_for_pattern(nn(a), None, None):
            gone.add(ox.Triple(q.subject, q.predicate, q.object))
            if q.predicate.value == PROV + "wasAssociatedWith":
                agents.add(q.object.value)
    dropped = {t.subject.value for t in gone}
    for g in agents:
        users = {q.subject.value for q in store.quads_for_pattern(None, nn(PROV + "wasAssociatedWith"), nn(g))}
        if own(g) and not users - dropped and g != AGENT:
            gone |= {ox.Triple(q.subject, q.predicate, q.object) for q in store.quads_for_pattern(nn(g), None, None)}
    return gone
