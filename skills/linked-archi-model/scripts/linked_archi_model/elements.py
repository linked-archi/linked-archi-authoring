"""Element types and elements: which class a spec's `type` means, and which element a name means.

la-gram offers as an element type a class of a loaded metamodel under core's `arch:Element` that
is not abstract (its palette), and `la-gram-git check` passes an element of a class no metamodel
declares. So the type is checked here, against `assets/element-types.json`: the element types of
the metamodels la-gram bundles and the ontologies each metamodel's concepts are in, built from
the ontologies by `tools/build_element_types.py` (`make forms`). A type may be one of a metamodel
the model conforms to or of core, a class the model declares itself under one of those (a
specialization), or one the model's elements already have.

A name is compared as a person reads it, when no name matches as written: case, spaces, hyphens
and underscores aside (`key`).
"""
import difflib
import json
import os
import re

from .rdf import ARCH, KNOWN_PREFIXES, ModelError, local

TABLE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "element-types.json")
# Core's classes every concept has beside its type: never what a type names.
STRUCTURAL = frozenset(ARCH + c for c in ("ModelConcept", "Element", "QualifiedRelationship", "Model", "View",
                                          "Diagram", "Catalog", "Matrix", "Folder"))


def key(text):
    """A name as a person reads it: case, spaces, hyphens and underscores aside."""
    return re.sub(r"[\s_-]+", "", str(text)).casefold()


def namespace(iri):
    return iri.rsplit("#", 1)[0] + "#" if "#" in iri else iri.rsplit("/", 1)[0] + "/"


def iri_like(model, ref):
    """Whether a reference is an IRI, `<IRI>` or `prefix:local` with a prefix the file or the skill knows."""
    ref = str(ref).strip()
    if ref.startswith("<") or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", ref) or ref.startswith("urn:"):
        return True
    prefix, colon, rest = ref.partition(":")
    return bool(colon and rest and " " not in ref and (prefix in model.prefixes or prefix in KNOWN_PREFIXES))


class ElementTypes:
    """The table of element types, and the metamodels they are of."""

    def __init__(self, path=TABLE_PATH):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.types = data["types"]
        self.metamodels = data["metamodels"]
        self.core = data.get("core", ARCH)
        self.source = data.get("source", "")
        self.known = {ns for m in self.metamodels.values() for ns in m["namespaces"]} | {self.core}

    def label(self, iri):
        return self.types.get(iri, {}).get("label") or local(iri)

    def metamodels_of(self, iri):
        """The names of the metamodels whose concepts the class is among: core's are every one's."""
        ns = namespace(iri)
        if ns == self.core:
            return ["Linked.Archi Core"]
        return [m["label"] for m in self.metamodels.values() if ns in m["namespaces"]]

    def spaces(self, model):
        """The namespaces of the metamodels the model conforms to, and core's."""
        return {self.core} | {ns for mm in model.metamodels for ns in self.metamodels.get(mm, {}).get("namespaces", [])}

    def conforms_to(self, model):
        """The names of the metamodels the model conforms to, for a message."""
        return ", ".join(self.metamodels.get(mm, {}).get("label", mm) for mm in model.metamodels) or "no metamodel"

    def allowed(self, model):
        """The types of the metamodels the model conforms to, and core's: IRI -> name."""
        spaces = self.spaces(model)
        return {iri: t["label"] for iri, t in self.types.items() if namespace(iri) in spaces}

    def unknown_metamodels(self, model):
        """The metamodels the model conforms to that the table does not know: their types are not checked."""
        return [mm for mm in model.metamodels if mm not in self.metamodels]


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
        self.elements = [{"iri": e, "label": _one_label(model, e, labels[e]), "type": main_type(types[e])}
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
        exact = [e for e in pool if e["label"] == name]
        return exact or [e for e in pool if key(e["label"]) == key(name)]

    def similar(self, name, n=3, extra=()):
        """Names close to `name`, for a reference that matches none."""
        names = sorted({e["label"] for e in list(self.elements) + list(extra) if e["label"]})
        return difflib.get_close_matches(str(name), names, n=n, cutoff=0.6)

    def label(self, iri, extra=()):
        for e in list(extra) + self.elements:
            if e["iri"] == iri:
                return e["label"]
        return self.model.label(iri)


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


def own_types(model, table):
    """Classes the model declares itself under an allowed element type: IRI -> name."""
    allowed = table.allowed(model)
    supers = {}
    for r in model.select("SELECT ?c ?s WHERE { ?c rdfs:subClassOf ?s FILTER(isIRI(?c) && isIRI(?s)) }"):
        supers.setdefault(r["c"], set()).add(r["s"])
    found = {}
    for c in supers:
        seen, todo = set(), [c]
        while todo:
            for s in supers.get(todo.pop(), ()):
                if s not in seen:
                    seen.add(s)
                    todo.append(s)
        if seen & set(allowed) and c not in allowed:
            found[c] = model.label(c)
    return found


def resolve(model, table, contents, ref):
    """The class a spec's `type` means: (IRI, None, warning) or (None, why, None).

    `ApplicationComponent`, `Application Component` and `am4:ApplicationComponent` all mean the
    same type for a model that conforms to ArchiMate 4. A bare name is looked for among the classes
    the model declares and the types its elements have, then among the allowed types; a metamodel's
    type is preferred over core's of the same name.
    """
    if ref is None or not str(ref).strip():
        return None, "a type is required", None
    ref = str(ref).strip()
    allowed = table.allowed(model)
    own = own_types(model, table)
    used = {e["type"]: table.label(e["type"]) for e in contents.elements if e["type"]}
    unknown = table.unknown_metamodels(model)
    conforms = table.conforms_to(model)

    if iri_like(model, ref):
        try:
            iri = model.expand(ref)
        except ModelError as e:
            return None, str(e), None
        if iri in allowed or iri in own or iri in used:
            return iri, None, None
        if iri in table.types:
            return None, (f"{model.compact(iri)} is a type of {', '.join(table.metamodels_of(iri))}, which the model "
                          f"does not conform to (it conforms to {conforms})"), None
        if namespace(iri) in table.known:
            return None, f"{model.compact(iri)} is no element type{_suggest(local(iri), allowed)}", None
        if unknown:
            return iri, None, (f"{model.compact(iri)} is not checked: the model conforms to "
                               f"{', '.join(model.compact(m) for m in unknown)}, which la-gram does not bundle")
        return None, f"{model.compact(iri)} is a class of no metamodel the model conforms to ({conforms})", None

    for pool in ({**own, **used}, allowed):
        exact = [i for i in pool if local(i) == ref]
        found = exact or [i for i in pool if key(local(i)) == key(ref) or key(pool[i]) == key(ref)]
        if len(found) > 1:
            found = [i for i in found if namespace(i) != table.core] or found
        if len(found) == 1:
            return found[0], None, None
        if found:
            return None, (f"type {ref!r} could be {', '.join(model.compact(i) for i in sorted(found))}; "
                          "give it with a prefix"), None
    elsewhere = sorted(i for i, t in table.types.items() if local(i) == ref or key(local(i)) == key(ref)
                       or key(t["label"]) == key(ref))
    if elsewhere:
        names = sorted({m for i in elsewhere for m in table.metamodels_of(i)})
        return None, (f"type {ref!r} is one of {', '.join(names)}, which the model does not conform to "
                      f"(it conforms to {conforms})"), None
    if unknown:
        return None, (f"no element type {ref!r} among the types la-gram bundles; the model conforms to "
                      f"{', '.join(model.compact(m) for m in unknown)} too, whose types are given by IRI"), None
    return None, f"no element type {ref!r} in {conforms}{_suggest(ref, allowed)}", None


def _suggest(ref, pool):
    names = {local(i): i for i in pool} | {label: i for i, label in pool.items()}
    close = difflib.get_close_matches(str(ref), sorted(names), n=3, cutoff=0.6)
    return f"; did you mean {', '.join(sorted({local(names[c]) for c in close}))}?" if close else ""
