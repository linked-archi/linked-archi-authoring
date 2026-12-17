#!/usr/bin/env python3
"""Build skills/linked-archi-view/assets/relationship-forms.json from metamodel ontologies.

Maintainer-only: the table is committed, and the skill never reads an ontology at run time.

Usage:
  tools/build_relationship_forms.py DIR [DIR ...] [--source LABEL] [-o FILE]

DIR is searched for *.ttl files: the ontologies of the metamodels la-gram bundles, such
as the `assets/` folder of the @linked.archi/kernel npm package. Each relationship class,
an owl:Class with an arch:unqualifiedForm, gets two IRIs:

  unqualified  the plain predicate the relationship stands for (am4:accesses);
  qualified    the property from the source element to the relationship resource: the
               one declaring the class as its rdfs:range and having an
               arch:unqualifiedForm, else its nearest superclass's, else core's
               arch:hasQualifiedRelationship.

That is how la-gram resolves both when it creates a relationship, so a relationship the
skill adds is written as la-gram would write it. A class that says it has no direction,
with arch:undirected true, gets

  undirected   true: a relationship of it from A to B is the same as one from B to A.
               Only the class's own statement counts, as the annotation is not inherited.

The table also records the license of each namespace its classes come from, as the
ontologies' catalog (catalog.ttl, read from the same directories) declares it: NOTICE
states it, and a test holds NOTICE to it.
"""
import argparse
import json
import os
import sys

import pyoxigraph as ox

ARCH = "https://meta.linked.archi/core#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
OWL = "http://www.w3.org/2002/07/owl#"
DCT = "http://purl.org/dc/terms/"
VANN = "http://purl.org/vocab/vann/"
FALLBACK = ARCH + "hasQualifiedRelationship"


def namespace(iri):
    return iri.rsplit("#", 1)[0] + "#" if "#" in iri else iri.rsplit("/", 1)[0] + "/"


def load(dirs):
    store = ox.Store()
    files = []
    for d in dirs:
        for root, _, names in os.walk(d):
            for name in sorted(names):
                if name.endswith(".ttl"):
                    files.append(os.path.join(root, name))
    for path in sorted(files):
        store.load(path=path, format=ox.RdfFormat.TURTLE, to_graph=ox.NamedNode("file://" + os.path.abspath(path)))
    return store, files


def _rows(store, query):
    result = store.query(query, use_default_graph_as_union=True)
    names = [v.value for v in result.variables]
    return [{n: (None if s[n] is None else s[n].value) for n in names} for s in result]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--source", default="", help="where the ontologies came from, e.g. '@linked.archi/kernel 0.1.11'")
    ap.add_argument("-o", "--out", default=os.path.join(os.path.dirname(__file__), "..", "skills", "linked-archi-view",
                                                       "assets", "relationship-forms.json"))
    a = ap.parse_args()

    store, files = load(a.dirs)
    if not files:
        sys.exit(f"no .ttl files under {', '.join(a.dirs)}")
    prefix = (f"PREFIX arch: <{ARCH}> PREFIX rdfs: <{RDFS}> PREFIX owl: <{OWL}> PREFIX dcterms: <{DCT}> "
              f"PREFIX vann: <{VANN}>\n")
    classes = _rows(store, prefix + "SELECT DISTINCT ?c ?u WHERE { ?c a owl:Class ; arch:unqualifiedForm ?u }")
    supers = {}
    for r in _rows(store, prefix + "SELECT ?c ?s WHERE { ?c rdfs:subClassOf ?s . FILTER(isIRI(?s)) }"):
        supers.setdefault(r["c"], []).append(r["s"])
    declared = {}
    for r in _rows(store, prefix + "SELECT ?p ?c WHERE { ?p rdfs:range ?c ; arch:unqualifiedForm ?x . FILTER(isIRI(?p)) }"):
        declared.setdefault(r["c"], set()).add(r["p"])

    def qualified(cls):
        # The class's own, else the nearest superclass's, breadth first, as la-gram's kernel reads it.
        seen, level = set(), [cls]
        while level:
            for c in level:
                seen.add(c)
                if declared.get(c):
                    return sorted(declared[c])[0]
            level = sorted({s for c in level for s in supers.get(c, []) if s not in seen})
        return FALLBACK

    undirected = {r["c"] for r in _rows(store, prefix + "SELECT ?c WHERE { ?c arch:undirected ?v . FILTER(?v = true) }")}
    table = {}
    for r in sorted(classes, key=lambda r: r["c"]):
        if r["c"] in table:
            continue
        table[r["c"]] = {"unqualified": r["u"], "qualified": qualified(r["c"])}
        if r["c"] in undirected:
            table[r["c"]]["undirected"] = True
    licenses = {}
    for r in _rows(store, prefix + "SELECT ?ns ?lic WHERE { ?a vann:preferredNamespaceUri ?ns ; dcterms:license ?lic }"):
        licenses.setdefault(r["ns"], set()).add(r["lic"])
    namespaces = {}
    for ns in sorted({namespace(c) for c in table}):
        found = sorted(licenses.get(ns, ()))
        namespaces[ns] = found[0] if len(found) == 1 else None
        if len(found) != 1:
            print(f"warning: the catalog gives {ns} {len(found)} licenses: {', '.join(found) or 'none'}", file=sys.stderr)
    out = {
        "about": "Relationship classes of the Linked.Archi metamodels: the plain predicate each stands for, and the "
                 "property from its source to the relationship resource. Generated by "
                 "tools/build_relationship_forms.py; do not edit by hand.",
        "source": a.source,
        "license": "Derived from the Linked.Archi metamodel ontologies (https://meta.linked.archi), each under the "
                   "license its namespace has in `namespaces`, from the ontologies' catalog.",
        "namespaces": namespaces,
        "fallbackQualified": FALLBACK,
        "classes": table,
    }
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, sort_keys=False)
        f.write("\n")
    print(f"{len(table)} relationship classes, {sum(1 for v in table.values() if v.get('undirected'))} with no direction, "
          f"from {len(files)} files -> {os.path.normpath(a.out)}")
    for lic in sorted({str(v) for v in namespaces.values()}):
        print(f"  {lic}: {', '.join(ns for ns, v in namespaces.items() if str(v) == lic)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
