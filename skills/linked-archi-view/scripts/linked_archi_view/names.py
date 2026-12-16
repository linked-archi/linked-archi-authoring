"""A model's elements and their names, and what a name means among them: the same in every skill.

A name matches an element when it is one of the element's names (`skos:prefLabel`, in any
language) as written, else as a person reads it: case, spaces, hyphens and underscores aside
(`key`). An element's other names (`skos:altLabel`, la-gram's "Other name") are read too, for
`la-model resolve`; a spec's name never finds an element by them alone. When nothing matches,
the closest names are offered.
"""
import difflib
import re

from .rdf import ARCH, local

# Core's classes every concept has beside its type: never what a type names.
STRUCTURAL = frozenset(ARCH + c for c in ("ModelConcept", "Element", "QualifiedRelationship", "Model", "View",
                                          "Diagram", "Catalog", "Matrix", "Folder"))
CLOSE = 0.6  # difflib's ratio from which a name is offered as close


def key(text):
    """A name as a person reads it: case, spaces, hyphens and underscores aside."""
    return re.sub(r"[\s_-]+", "", str(text)).casefold()


def ratio(a, b):
    """How alike two names are, as read by a person: 0 to 1."""
    return difflib.SequenceMatcher(None, key(a), key(b)).ratio()


def names_of(element):
    """Every name an element is called by in the model: its own name first."""
    return [element["label"], *sorted(element.get("labels", ()) - {element["label"]})] if element.get("labels") \
        else ([element["label"]] if element.get("label") else [])


class Contents:
    """The model's elements and relationships, read once."""

    def __init__(self, model):
        self.model = model
        labels, types = {}, {}
        for r in model.select("""SELECT ?e ?l (LANG(?l) AS ?lang) ?t WHERE { ?e arch:inModel ?m . ?m a arch:Model .
                FILTER NOT EXISTS { ?e arch:source ?s } FILTER NOT EXISTS { ?e a arch:View }
                FILTER NOT EXISTS { ?e a arch:Folder }
                OPTIONAL { ?e skos:prefLabel ?l } OPTIONAL { ?e a ?t } }"""):
            labels.setdefault(r["e"], set())
            types.setdefault(r["e"], set())
            if r["l"] is not None:
                labels[r["e"]].add((r["lang"] or "", r["l"]))
            if r["t"] is not None:
                types[r["e"]].add(r["t"])
        others = {}
        for r in model.select("SELECT ?e ?a WHERE { ?e skos:altLabel ?a }"):
            others.setdefault(r["e"], set()).add(r["a"])
        self.elements = [{"iri": e, "label": _one_label(model, e, labels[e]), "labels": {l for _, l in labels[e]},
                          "other_names": others.get(e, set()), "type": main_type(types[e])}
                         for e in sorted(labels)]
        self.relationships = []
        rel_types = {}
        for r in model.select("SELECT ?r ?t ?s ?o WHERE { ?r arch:source ?s ; arch:target ?o . OPTIONAL { ?r a ?t } }"):
            rel_types.setdefault((r["r"], r["s"], r["o"]), set())
            if r["t"] is not None:
                rel_types[(r["r"], r["s"], r["o"])].add(r["t"])
        for (r, s, o), ts in sorted(rel_types.items()):
            self.relationships.append({"iri": r, "type": main_type(ts), "source": s, "target": o})
        self.by_iri = {e["iri"]: e for e in self.elements}

    def named(self, name, extra=()):
        """The elements named `name` among the model's and `extra`: as written, else as a person reads it."""
        pool = list(self.elements) + list(extra)
        exact = [e for e in pool if name in names_of(e)]
        return exact or [e for e in pool if key(name) in {key(n) for n in names_of(e)}]

    def similar(self, name, n=3, extra=()):
        """Names close to `name`, for a reference that matches none."""
        names = sorted({e["label"] for e in list(self.elements) + list(extra) if e["label"]})
        return difflib.get_close_matches(str(name), names, n=n, cutoff=CLOSE)

    def label(self, iri, extra=()):
        for e in list(extra) + self.elements:
            if e["iri"] == iri:
                return e["label"]
        return self.model.label(iri)

    def find(self, ref, extra=()):
        """The one element a name means: (element, None), or (None, why) with the IRIs or the closest names."""
        found = self.named(ref, extra)
        if len(found) == 1:
            return found[0], None
        if found:
            return None, (f"the name {ref!r} matches {len(found)} elements "
                          f"({', '.join(self.model.compact(x['iri']) for x in found)}): give its IRI")
        close = self.similar(ref, extra=extra)
        return None, f"no element named {ref!r}" + (f"; did you mean {', '.join(repr(n) for n in close)}?"
                                                     if close else "")


def main_type(types):
    """The type to show: a metamodel's, else core's own element type, never a class every concept has."""
    named = sorted(t for t in types if not t.startswith(ARCH))
    if named:
        return named[0]
    own = sorted(t for t in types if t not in STRUCTURAL)
    return own[0] if own else None


def _one_label(model, iri, labels):
    """Its name in the model's language, else in none, else the first by language."""
    if not labels:
        return local(iri)
    by_lang = {}
    for lang, label in sorted(labels):
        by_lang.setdefault(lang.lower(), label)
    return by_lang.get(model.lang.lower()) or by_lang.get("") or next(iter(by_lang.values()))
