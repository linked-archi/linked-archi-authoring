#!/usr/bin/env python3
"""Build skills/linked-archi-model/assets/element-types.json from metamodel ontologies.

Maintainer-only: the table is committed, and the skill never reads an ontology at run time.

Usage:
  tools/build_element_types.py DIR [DIR ...] [--source LABEL] [-o FILE]

DIR is searched for *.ttl files, as by tools/build_relationship_forms.py: the `assets/`
folder of the @linked.archi/kernel npm package. An element type is an owl:Class under core's
arch:Element (rdfs:subClassOf, at any depth), not under arch:QualifiedRelationship, and not
marked arch:isAbstractClass true: what la-gram's palette offers as an element. Each is listed
with its English name.

Each metamodel a manifest declares (an arch:Metamodel) is listed with its name and the
ontologies its concepts are in (arch:modelConcepts), so that the skill can tell a type of a
metamodel the model conforms to from a type of another. Core's types are every metamodel's:
each manifest imports core.

A metamodel with an arch:diagramGroupOrder is listed with its bands, the groups of its taxonomy a
diagram keeps in rows, top first; and each type with the band it is in for that metamodel: the
first group listed that it is classified under, at any depth (skos:narrower). A type of no listed
group, such as ArchiMate 4's Common Domain, has none, and is placed by the elements it is related
to. linked-archi-view places the boxes a spec gives without x and y so.

The table records the license of each namespace its types come from, as the ontologies'
catalog declares it: NOTICE states it, and a test holds NOTICE to it.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_relationship_forms import ARCH, DCT, OWL, RDFS, VANN, _rows, load, namespace  # noqa: E402

SKOS = "http://www.w3.org/2004/02/skos/core#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"


def english(store, prefix, iri):
    """A resource's English name: skos:prefLabel, else rdfs:label, in English or in no language."""
    for p in ("skos:prefLabel", "rdfs:label"):
        rows = _rows(store, prefix + f"""SELECT ?l WHERE {{ <{iri}> {p} ?l .
            FILTER(LANG(?l) = "" || LANGMATCHES(LANG(?l), "en")) }} ORDER BY DESC(LANG(?l)) ?l""")
        if rows:
            return rows[0]["l"]
    return None


def bands(store, prefix, metamodel, types):
    """The metamodel's bands, top first, as [group, name], and the band of each type in it: {type: index}."""
    groups = [r["g"] for r in _rows(store, prefix + f"""SELECT ?g (COUNT(DISTINCT ?mid) AS ?pos) WHERE {{
        <{metamodel}> arch:diagramGroupOrder ?o . ?o skos:memberList ?list .
        ?list rdf:rest* ?mid . ?mid rdf:rest* ?node . ?node rdf:first ?g }} GROUP BY ?g ORDER BY ?pos""")]
    band = {}
    for i, g in enumerate(groups):
        for r in _rows(store, prefix + f"SELECT DISTINCT ?c WHERE {{ <{g}> skos:narrower+ ?c }}"):
            if r["c"] in types:
                band.setdefault(r["c"], i)  # the first group listed that it is under
    return [[g, english(store, prefix, g) or g] for g in groups], band


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--source", default="", help="where the ontologies came from, e.g. '@linked.archi/kernel 0.1.11'")
    ap.add_argument("-o", "--out", default=os.path.join(os.path.dirname(__file__), "..", "skills", "linked-archi-model",
                                                       "assets", "element-types.json"))
    a = ap.parse_args()

    store, files = load(a.dirs)
    if not files:
        sys.exit(f"no .ttl files under {', '.join(a.dirs)}")
    prefix = (f"PREFIX arch: <{ARCH}> PREFIX rdfs: <{RDFS}> PREFIX owl: <{OWL}> PREFIX dcterms: <{DCT}> "
              f"PREFIX vann: <{VANN}> PREFIX skos: <{SKOS}> PREFIX rdf: <{RDF}>\n")
    supers = {}
    for r in _rows(store, prefix + "SELECT ?c ?s WHERE { ?c rdfs:subClassOf ?s . FILTER(isIRI(?c) && isIRI(?s)) }"):
        supers.setdefault(r["c"], set()).add(r["s"])

    def above(cls):
        seen, todo = set(), [cls]
        while todo:
            for s in supers.get(todo.pop(), ()):
                if s not in seen:
                    seen.add(s)
                    todo.append(s)
        return seen

    abstract = {r["c"] for r in _rows(store, prefix + "SELECT ?c WHERE { ?c arch:isAbstractClass true }")}
    classes = sorted({r["c"] for r in _rows(store, prefix + "SELECT ?c WHERE { ?c a owl:Class . FILTER(isIRI(?c)) }")})
    types = {}
    for c in classes:
        closure = above(c)
        if ARCH + "Element" in closure and ARCH + "QualifiedRelationship" not in closure and c not in abstract:
            types[c] = {"label": english(store, prefix, c) or c.rsplit("#", 1)[-1].rsplit("/", 1)[-1]}

    # An ontology is named with or without the `#` or `/` its classes' IRIs have after it (Basic's
    # is `…/basic`, its classes `…/basic#…`): the namespace listed is the classes'.
    in_use = {namespace(c) for c in types}
    metamodels = {}
    for r in _rows(store, prefix + "SELECT DISTINCT ?m ?o WHERE { ?m a arch:Metamodel ; arch:modelConcepts ?o } ORDER BY ?m ?o"):
        entry = metamodels.setdefault(r["m"], {"label": english(store, prefix, r["m"]) or r["m"], "namespaces": []})
        for ns in sorted(ns for ns in in_use if ns.rstrip("#/") == r["o"].rstrip("#/")) or [r["o"]]:
            if ns not in entry["namespaces"]:
                entry["namespaces"].append(ns)

    for m, entry in metamodels.items():
        rows, band = bands(store, prefix, m, types)
        if rows:
            entry["bands"] = rows
            for t, i in band.items():
                types[t].setdefault("bands", {})[m] = i

    licenses = {}
    for r in _rows(store, prefix + "SELECT ?ns ?lic WHERE { ?a vann:preferredNamespaceUri ?ns ; dcterms:license ?lic }"):
        licenses.setdefault(r["ns"], set()).add(r["lic"])
    namespaces = {}
    for ns in sorted({namespace(c) for c in types}):
        found = sorted(licenses.get(ns, ()))
        namespaces[ns] = found[0] if len(found) == 1 else None
        if len(found) != 1:
            print(f"warning: the catalog gives {ns} {len(found)} licenses: {', '.join(found) or 'none'}", file=sys.stderr)
    unclaimed = sorted(ns for ns in namespaces if ns != ARCH and not any(ns in m["namespaces"] for m in metamodels.values()))
    for ns in unclaimed:
        print(f"warning: no metamodel's arch:modelConcepts is {ns}", file=sys.stderr)

    out = {
        "about": "Element types of the Linked.Archi metamodels la-gram bundles, with their English names, the "
                 "ontologies each metamodel's concepts are in, and the bands a diagram keeps them in "
                 "(arch:diagramGroupOrder): each type's band by metamodel, counted from 0, the top. Generated by "
                 "tools/build_element_types.py; do not edit by hand.",
        "source": a.source,
        "license": "Derived from the Linked.Archi metamodel ontologies (https://meta.linked.archi), each under the "
                   "license its namespace has in `namespaces`, from the ontologies' catalog.",
        "namespaces": namespaces,
        "core": ARCH,
        "metamodels": metamodels,
        "types": types,
    }
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{len(types)} element types of {len(metamodels)} metamodels from {len(files)} files -> "
          f"{os.path.normpath(a.out)}")
    for m, entry in metamodels.items():
        if entry.get("bands"):
            placed = sum(1 for t in types.values() if m in t.get("bands", {}))
            print(f"  {entry['label']}: {len(entry['bands'])} bands, {placed} types in them")
    for lic in sorted({str(v) for v in namespaces.values()}):
        print(f"  {lic}: {', '.join(ns for ns, v in namespaces.items() if str(v) == lic)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
