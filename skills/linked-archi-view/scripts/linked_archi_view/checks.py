"""Integrity and hygiene of a model file, and an inventory of its views.

Errors break what reads the model: a validator, a query that joins a relationship to its
triple, la-gram drawing a diagram. Warnings are modelling findings worth showing.

  ERROR reifies-mismatch        rdf:reifies names other ends than arch:source / arch:target
  ERROR reified-not-asserted    the triple a relationship reifies is not stated as well
  ERROR link-end-mismatch       a line's ends are not its relationship's ends
  ERROR dangling-reference      a node, line, relationship end or arch:inView names nothing
  ERROR inview-drift            drawn in a diagram without arch:inView, or the reverse
  WARN  foreign-namespace       instance IRIs outside the model's namespace
  WARN  duplicate-relationship  one type, source and target more than once
  WARN  unrelated-element       an element in no relationship
  WARN  element-not-in-view     an element in no view
  WARN  empty-diagram           a diagram with no boxes
  WARN  nesting-without-relationship  a box drawn inside another with no relationship between them
  INFO  duplicate-label         two elements share a name (a name is not a key)
"""
from collections import defaultdict

import pyoxigraph as ox

CHECKS = [
    ("ERROR", "reifies-mismatch", """
SELECT ?r ?s ?o ?src ?tgt WHERE {
  ?r rdf:reifies <<( ?s ?p ?o )>> .
  OPTIONAL { ?r arch:source ?src } OPTIONAL { ?r arch:target ?tgt }
  FILTER(!BOUND(?src) || !BOUND(?tgt) || ?s != ?src || ?o != ?tgt)
} ORDER BY ?r"""),
    ("ERROR", "reified-not-asserted", """
SELECT ?r ?s ?p ?o WHERE {
  ?r rdf:reifies <<( ?s ?p ?o )>> .
  OPTIONAL { ?s ?p ?o . BIND(1 AS ?x) } FILTER(!BOUND(?x))
} ORDER BY ?r"""),
    ("ERROR", "link-end-mismatch", """
SELECT ?view ?link ?r ?se ?te ?rs ?rt WHERE {
  ?link a av:Link ; av:view ?view ; av:archRelationship ?r ; av:source ?sn ; av:target ?tn .
  ?sn av:archElement ?se . ?tn av:archElement ?te .
  OPTIONAL { ?r arch:source ?rs } OPTIONAL { ?r arch:target ?rt }
  FILTER(!BOUND(?rs) || !BOUND(?rt) || ?rs != ?se || ?rt != ?te)
} ORDER BY ?view"""),
    ("ERROR", "dangling-reference", """
SELECT ?from ?via ?to WHERE {
  VALUES ?via { av:archElement av:archRelationship av:source av:target av:inNode av:view arch:source arch:target arch:inView }
  ?from ?via ?to . FILTER(isIRI(?to))
  OPTIONAL { ?to a ?t . BIND(1 AS ?x) } FILTER(!BOUND(?x))
} ORDER BY ?via ?from"""),
    ("ERROR", "inview-drift", """
SELECT ?view ?e ?problem WHERE {
  { ?x av:view ?view . { ?x av:archElement ?e } UNION { ?x av:archRelationship ?e }
    OPTIONAL { ?e arch:inView ?view . BIND(1 AS ?ok) } FILTER(!BOUND(?ok))
    BIND("drawn, no arch:inView" AS ?problem) }
  UNION
  { ?e arch:inView ?view . ?view a arch:Diagram .
    FILTER NOT EXISTS { ?e a arch:View }
    OPTIONAL { ?x av:view ?view . { ?x av:archElement ?e } UNION { ?x av:archRelationship ?e } BIND(1 AS ?ok2) }
    FILTER(!BOUND(?ok2)) BIND("arch:inView, not drawn" AS ?problem) }
} ORDER BY ?view ?problem"""),
    ("WARN", "duplicate-relationship", """
SELECT ?type ?src ?tgt (COUNT(DISTINCT ?r) AS ?n) (GROUP_CONCAT(STR(?r); separator=" ") AS ?rels) WHERE {
  ?r arch:source ?src ; arch:target ?tgt ; a ?type . FILTER(!STRSTARTS(STR(?type), STR(arch:)))
} GROUP BY ?type ?src ?tgt HAVING (COUNT(DISTINCT ?r) > 1) ORDER BY DESC(?n)"""),
    ("WARN", "unrelated-element", """
SELECT ?e ?type WHERE {
  ?e arch:inModel ?m ; a ?type . FILTER NOT EXISTS { ?e arch:source ?s } FILTER NOT EXISTS { ?e a arch:View }
  FILTER(!STRSTARTS(STR(?type), STR(arch:)))
  OPTIONAL { ?r1 arch:source ?e . BIND(1 AS ?a) } OPTIONAL { ?r2 arch:target ?e . BIND(1 AS ?b) }
  FILTER(!BOUND(?a) && !BOUND(?b))
} ORDER BY ?e"""),
    ("WARN", "element-not-in-view", """
SELECT ?e ?type WHERE {
  ?e arch:inModel ?m ; a ?type . FILTER NOT EXISTS { ?e arch:source ?s } FILTER NOT EXISTS { ?e a arch:View }
  FILTER(!STRSTARTS(STR(?type), STR(arch:)))
  OPTIONAL { ?e arch:inView ?v . BIND(1 AS ?x) } FILTER(!BOUND(?x))
} ORDER BY ?e"""),
    ("WARN", "empty-diagram", """
SELECT ?view WHERE {
  ?view a arch:Diagram .
  OPTIONAL { ?n av:view ?view ; a av:ArchNode . BIND(1 AS ?x) } FILTER(!BOUND(?x))
}"""),
    ("WARN", "nesting-without-relationship", """
SELECT ?view ?child ?parent WHERE {
  ?n av:view ?view ; av:inNode ?p ; av:archElement ?child . ?p av:archElement ?parent .
  OPTIONAL { ?r arch:source ?parent ; arch:target ?child . BIND(1 AS ?a) }
  OPTIONAL { ?r2 arch:source ?child ; arch:target ?parent . BIND(1 AS ?b) }
  FILTER(!BOUND(?a) && !BOUND(?b))
} ORDER BY ?view"""),
    ("INFO", "duplicate-label", """
SELECT ?label (COUNT(DISTINCT ?e) AS ?n) (GROUP_CONCAT(STR(?e); separator=" ") AS ?elements) WHERE {
  ?e arch:inModel ?m ; skos:prefLabel ?l . FILTER NOT EXISTS { ?e arch:source ?s } FILTER NOT EXISTS { ?e a arch:View }
  BIND(STR(?l) AS ?label)
} GROUP BY ?label HAVING (COUNT(DISTINCT ?e) > 1)"""),
]

VOCABULARIES = ("https://meta.linked.archi/", "http://www.w3.org/", "https://www.w3.org/", "http://purl.org/",
                "http://xmlns.com/", "https://schema.org/", "http://schema.org/", "https://app.linked.archi/")

INVENTORY = """
SELECT ?label ?kind ?viewpoint
       (COALESCE(?n, 0) AS ?nodes) (COALESCE(?l, 0) AS ?links) (COALESCE(?m, 0) AS ?members) ?view
WHERE {
  ?view a arch:View .
  OPTIONAL { ?view skos:prefLabel ?label }
  OPTIONAL { ?view a ?kindClass . FILTER(?kindClass IN (arch:Diagram, arch:Catalog, arch:Matrix)) }
  BIND(STRAFTER(STR(?kindClass), "#") AS ?kind)
  OPTIONAL { ?view arch:viewConformsToViewpoint ?vp }
  BIND(STRAFTER(STR(?vp), "#") AS ?viewpoint)
  OPTIONAL { SELECT ?view (COUNT(?node) AS ?n) WHERE { ?node a av:ArchNode ; av:view ?view } GROUP BY ?view }
  OPTIONAL { SELECT ?view (COUNT(?link) AS ?l) WHERE { ?link a av:Link ; av:view ?view } GROUP BY ?view }
  OPTIONAL { SELECT ?view (COUNT(DISTINCT ?member) AS ?m) WHERE { ?member arch:inView ?view } GROUP BY ?view }
}
ORDER BY ?label ?view"""


def view_checks(model, store, view_iri):
    """The checks of one view, as (name, count) pairs: what a write must leave at 0."""
    v = f"<{view_iri}>"
    queries = {
        "line ends = relationship ends": f"""SELECT (COUNT(*) AS ?n) WHERE {{ ?l av:view {v} ; av:archRelationship ?r ;
            av:source ?sn ; av:target ?tn . ?sn av:archElement ?se . ?tn av:archElement ?te .
            ?r arch:source ?rs ; arch:target ?rt . FILTER(?rs != ?se || ?rt != ?te) }}""",
        "drawn without arch:inView": f"""SELECT (COUNT(*) AS ?n) WHERE {{ ?x av:view {v} .
            {{ ?x av:archElement ?e }} UNION {{ ?x av:archRelationship ?e }}
            OPTIONAL {{ ?e arch:inView {v} . BIND(1 AS ?ok) }} FILTER(!BOUND(?ok)) }}""",
        "arch:inView without drawing": f"""SELECT (COUNT(*) AS ?n) WHERE {{ ?e arch:inView {v} .
            FILTER NOT EXISTS {{ ?e a arch:View }}
            OPTIONAL {{ ?x av:view {v} . {{ ?x av:archElement ?e }} UNION {{ ?x av:archRelationship ?e }} BIND(1 AS ?ok) }}
            FILTER(!BOUND(?ok)) }}""",
        "rdf:reifies mismatches (whole model)": """SELECT (COUNT(*) AS ?n) WHERE { ?r rdf:reifies <<( ?s ?p ?o )>> .
            OPTIONAL { ?r arch:source ?a } OPTIONAL { ?r arch:target ?b } FILTER(!BOUND(?a) || !BOUND(?b) || ?s != ?a || ?o != ?b) }""",
    }
    return [(name, int(model.select(q, store=store)[0]["n"])) for name, q in queries.items()]


def run_checks(model, limit=40):
    """(summary lines, markdown report, error count) for the whole model."""
    labels = {}
    for r in model.select("SELECT ?x ?l WHERE { ?x skos:prefLabel ?l }"):
        labels.setdefault(r["x"], r["l"])

    def show(value):
        if not value:
            return ""
        short = model.compact(value) if value.startswith(("http://", "https://", "urn:")) else value
        return f"{labels[value]} ({short})" if value in labels else short

    out = [f"# Model check: {model.path}", "",
           f"Model `{model.model_iri}`, namespace `{model.namespace}`, {len(model.store)} quads.", ""]
    summary, errors = [], 0
    for severity, name, query in CHECKS:
        rows = model.select(query)
        if severity == "ERROR":
            errors += len(rows)
        summary.append(f"{severity:5} {name:30} {len(rows)}")
        out.append(f"## {severity} {name}: {len(rows)}")
        if rows:
            names = list(rows[0].keys())
            out += ["", "| " + " | ".join(names) + " |", "|" + "---|" * len(names)]
            for r in rows[:limit]:
                cells = []
                for v in (r[n] for n in names):
                    v = v or ""
                    if " " in v and all(p.startswith("http") for p in v.split(" ")):
                        cells.append(", ".join(show(p) for p in v.split(" ")))
                    else:
                        cells.append(show(v))
                out.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
            if len(rows) > limit:
                out.append(f"\n… {len(rows) - limit} more")
        out.append("")

    foreign, samples = defaultdict(int), {}

    def visit(term, quad):
        if isinstance(term, ox.Triple):
            visit(term.subject, quad)
            visit(term.object, quad)
        elif isinstance(term, ox.NamedNode):
            v = term.value
            if v.startswith(model.namespace) or v.startswith(VOCABULARIES) or v.startswith("urn:"):
                return
            ns = v.rsplit("#", 1)[0] + "#" if "#" in v else v.rsplit("/", 1)[0] + "/"
            foreign[ns] += 1
            samples.setdefault(ns, str(quad)[:220])

    for q in model.store:
        visit(q.subject, q)
        visit(q.object, q)
    summary.append(f"{'WARN':5} {'foreign-namespace':30} {len(foreign)}")
    out.append(f"## WARN foreign-namespace: {len(foreign)}")
    if foreign:
        out += ["", "| namespace | uses | example |", "|---|---|---|"]
        for ns, n in sorted(foreign.items(), key=lambda x: -x[1]):
            out.append(f"| `{ns}` | {n} | `{samples[ns]}` |")
    out.append("")
    return summary, "\n".join(out) + "\n", errors


def inventory(model):
    """Every view: name, kind, viewpoint, boxes, lines, members and IRI."""
    return model.select(INVENTORY)
