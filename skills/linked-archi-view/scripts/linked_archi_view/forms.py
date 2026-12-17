"""Relationship types: which class a spec means, and how la-gram writes a relationship of it.

A relationship la-gram creates is written in two forms (DD-10 of the Linked.Archi design):
the plain triple `source <predicate> target`, and a resource of its class with
`arch:source`, `arch:target`, `rdf:reifies <<( source predicate target )>>`, and a
pointer from the source to it (`am4:qualifiedServing`). The predicate and the pointer come
from the metamodel; `assets/relationship-forms.json` holds them for the metamodels la-gram
bundles, so nothing is fetched at run time. A type the table does not know is read from the
model's own relationships of that type.
"""
import json
import os
from collections import Counter

from .rdf import ARCH, local

TABLE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "relationship-forms.json")


class Forms:
    def __init__(self, path=TABLE_PATH):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.classes = data["classes"]
        self.fallback = data.get("fallbackQualified", ARCH + "hasQualifiedRelationship")
        self.source = data.get("source", "")

    def named(self, name):
        return sorted(c for c in self.classes if local(c) == name)

    def undirected(self, class_iri):
        """Whether the class's metamodel says it has no direction (`arch:undirected`): a relationship of it from A
        to B is the same relationship as one from B to A. A class the table does not know has a direction."""
        return bool(self.classes.get(class_iri, {}).get("undirected"))

    def same_ends(self, class_iri, ends, other):
        """Whether `other`, a (source, target) pair, is `ends` for a relationship of `class_iri`: in order, or
        either way round when the class has no direction."""
        ends, other = tuple(ends), tuple(other)
        return other == ends or (self.undirected(class_iri) and other == ends[::-1])


def model_relationship_types(model):
    """The relationship classes the model uses, other than core's."""
    return sorted({r["t"] for r in model.select(
        "SELECT DISTINCT ?t WHERE { ?r arch:source ?s ; a ?t . FILTER(!STRSTARTS(STR(?t), STR(arch:))) }")})


def resolve_type(model, forms, ref):
    """The class IRI a spec's `type` means, or (None, why).

    `am4:ReadAccess` or a full IRI is taken as it is. A bare name — `ReadAccess` — is looked
    for among the model's own relationship types, then in the forms table, preferring the
    metamodel the model conforms to.
    """
    ref = str(ref).strip()
    if ":" in ref or ref.startswith("<"):
        return model.expand(ref), None
    used = [t for t in model_relationship_types(model) if local(t) == ref]
    if len(used) == 1:
        return used[0], None
    if len(used) > 1:
        return None, f"type {ref!r} is ambiguous in this model ({', '.join(used)}); give it with a prefix"
    known = forms.named(ref)
    if len(known) > 1:
        # Prefer the metamodel the model conforms to: am4mm:ArchiMate4 sits beside am4:ReadAccess.
        bases = {mm.rsplit("/", 1)[0] + "/" for mm in model.metamodels}
        preferred = [c for c in known if any(c.startswith(b) for b in bases)]
        if len(preferred) == 1:
            return preferred[0], None
        return None, f"type {ref!r} is ambiguous ({', '.join(known)}); give it with a prefix"
    if known:
        return known[0], None
    return None, f"no relationship type {ref!r} in the model or in the metamodels la-gram bundles; give its IRI"


def forms_of(model, forms, class_iri):
    """(predicate, pointer, warnings) for a new relationship of `class_iri`.

    The table first, which is what la-gram writes; else what the model's own relationships of
    the class use; else core's `arch:hasQualifiedRelationship`, which is la-gram's fallback too.
    """
    warnings = []
    known = forms.classes.get(class_iri)
    if known:
        return known["unqualified"], known["qualified"], warnings
    predicate = None
    rows = model.select(f"""SELECT ?p (COUNT(*) AS ?n) WHERE {{ ?r a <{class_iri}> ; rdf:reifies <<( ?a ?p ?b )>> }}
        GROUP BY ?p ORDER BY DESC(?n) ?p""")
    if rows:
        predicate = rows[0]["p"]
    pointers = Counter()
    for r in model.select(f"""SELECT ?q WHERE {{ ?r a <{class_iri}> ; arch:source ?s . ?s ?q ?r }}"""):
        pointers[r["q"]] += 1
    if pointers:
        pointer = sorted(pointers.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    else:
        pointer = forms.fallback
        warnings.append(f"{local(class_iri)}: not in the metamodels la-gram bundles and not used in the model; "
                        f"the source points to it with {local(pointer)}")
    return predicate, pointer, warnings
