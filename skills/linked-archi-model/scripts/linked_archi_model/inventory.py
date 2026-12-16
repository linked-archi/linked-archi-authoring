"""What a model holds, by type, and what a name could mean in it: what an agent reads before it adds.

`inventory` lists the elements with their type and IRI, the relationships with their ends, and
the folders. With `--find TEXT` it lists only the elements whose name has every word of TEXT, the
names close to it, and the relationships either end of which is one of them: an agent looks
before it adds, and refers to what is there by its name instead of adding it again.
"""
import difflib

from .elements import ElementTypes
from .names import Contents, key
from .rdf import local


def inventory(model, find=None):
    table, contents = ElementTypes(), Contents(model)
    c = model.compact
    elements = contents.elements
    if find:
        words = [w.casefold() for w in str(find).split()]
        hits = [e for e in elements if all(w in e["label"].casefold() for w in words)]
        close = set(difflib.get_close_matches(key(find), [key(e["label"]) for e in elements], n=5, cutoff=0.7))
        hits += [e for e in elements if key(e["label"]) in close and e not in hits]
        elements = hits
    shown = {e["iri"] for e in elements}
    relationships = [r for r in contents.relationships if not find or r["source"] in shown or r["target"] in shown]

    conforms = [table.metamodels.get(m, {}).get("label", c(m)) for m in model.metamodels]
    print(f"model: {model.label(model.model_iri)} ({c(model.model_iri)}), namespace {model.namespace}, "
          f"conforms to {', '.join(conforms) or 'no metamodel'}")
    _table("elements", [(e["label"], table.label(e["type"]) if e["type"] else "?", c(e["iri"])) for e in
                        sorted(elements, key=lambda e: (table.label(e["type"]) if e["type"] else "", e["label"]))],
           ("name", "type", "IRI"))
    label = {e["iri"]: e["label"] for e in contents.elements}
    _table("relationships", [(local(r["type"]) if r["type"] else "?", label.get(r["source"], c(r["source"])),
                              label.get(r["target"], c(r["target"])), c(r["iri"]))
                             for r in sorted(relationships, key=lambda r: (r["type"] or "", label.get(r["source"], ""),
                                                                           label.get(r["target"], "")))],
           ("type", "from", "to", "IRI"))
    if not find:
        folders = model.select("""SELECT ?f (SAMPLE(?n) AS ?name) (COUNT(DISTINCT ?m) AS ?held) WHERE {
            ?f a arch:Folder . { ?f schema:name ?n } UNION { ?f skos:prefLabel ?n }
            OPTIONAL { ?m dcterms:isPartOf ?f } } GROUP BY ?f ORDER BY ?name""")
        _table("folders", [(r["name"], r["held"], c(r["f"])) for r in folders], ("name", "holds", "IRI"))
    elif not elements:
        print(f"nothing named like {find!r}")
    return 0


def _table(title, rows, header):
    print(f"{title}: {len(rows)}")
    if not rows:
        return
    table = [header] + [tuple(str(v) for v in row) for row in rows]
    widths = [max(len(row[i]) for row in table) for i in range(len(header))]
    for row in table:
        print("  " + "  ".join(v.ljust(widths[i]) for i, v in enumerate(row)).rstrip())
