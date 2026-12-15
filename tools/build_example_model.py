#!/usr/bin/env python3
"""Build skills/linked-archi-view/assets/examples/acme-shop.trig, the example and test model.

Maintainer-only: the model is committed. It is invented — Acme, example.org — and written as
la-gram writes a model it made: the IRI layout, both forms of every relationship, the four
graphs. Then `la-gram-git fix` lays the file out as la-gram's Save does, and `la-gram-git
check` validates it against ArchiMate 4's shapes; `--raw` skips both.

The model: a customer places orders through a web shop; payments and a warehouse read the
orders through the functions assigned to them. One diagram is drawn (Service realization);
one is empty, in a folder (Payment data flow), for `use_existing`.
"""
import argparse
import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "linked-archi-view",
                                "scripts"))
import pyoxigraph as ox  # noqa: E402

from linked_archi_view import lagramgit  # noqa: E402
from linked_archi_view.forms import Forms  # noqa: E402
from linked_archi_view.rdf import (AM4, ARCH, DCT, RDF, SCHEMA, SKOS, VANN, VIS, double, literal,  # noqa: E402
                                   nn, part)

NS = "https://example.org/acme/shop/"
MODEL = NS + "model"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "linked-archi-view", "assets",
                   "examples", "acme-shop.trig")

ELEMENTS = [
    ("customer", "Customer", "BusinessActor"),
    ("place-order", "Place order", "Process"),
    ("online-ordering", "Online ordering", "Service"),
    ("web-shop", "Web shop", "ApplicationComponent"),
    ("payments", "Payments", "ApplicationComponent"),
    ("warehouse", "Warehouse", "ApplicationComponent"),
    ("take-payment", "Take payment", "Function"),
    ("reserve-stock", "Reserve stock", "Function"),
    ("card-payment", "Card payment", "Service"),
    ("order", "Order", "DataObject"),
    ("payment", "Payment", "DataObject"),
    ("stock", "Stock", "DataObject"),
]
RELATIONSHIPS = [
    ("WriteAccess", "web-shop", "order"),
    ("Assignment", "payments", "take-payment"),
    ("ReadAccess", "take-payment", "order"),
    ("WriteAccess", "take-payment", "payment"),
    ("Assignment", "warehouse", "reserve-stock"),
    ("ReadAccess", "reserve-stock", "order"),
    ("WriteAccess", "reserve-stock", "stock"),
    ("Realization", "payments", "card-payment"),
    ("Serving", "card-payment", "web-shop"),
    ("Realization", "web-shop", "online-ordering"),
    ("Serving", "online-ordering", "place-order"),
    ("Assignment", "customer", "place-order"),
    ("Flow", "web-shop", "payments"),
    ("Flow", "web-shop", "warehouse"),
]
# Service realization: boxes (x, y), 120 x 55, and each line's whole route.
BOXES = {"customer": (40, 40), "place-order": (240, 40), "online-ordering": (240, 160), "web-shop": (240, 280),
         "card-payment": (440, 280), "payments": (440, 400)}
ROUTES = {
    ("Assignment", "customer", "place-order"): [(160, 67), (240, 67)],
    ("Serving", "online-ordering", "place-order"): [(300, 160), (300, 95)],
    ("Realization", "web-shop", "online-ordering"): [(300, 280), (300, 215)],
    ("Serving", "card-payment", "web-shop"): [(440, 307), (360, 307)],
    ("Realization", "payments", "card-payment"): [(500, 400), (500, 335)],
}


def fixed_id(*names):
    """A UUID that is the same on every run, so the committed model changes only when its content does."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, NS + "/".join(names)))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the example model, then lay it out and check it with la-gram-git.")
    ap.add_argument("--raw", action="store_true", help="keep pyoxigraph's serialization; skip la-gram-git fix and check")
    args = ap.parse_args(argv)
    forms = Forms()
    g_model, g_sem, g_views = (nn(NS + "graph/" + k) for k in ("model", "semantic", "views"))
    quads = []

    def q(s, p, o, g):
        quads.append(ox.Quad(nn(s), nn(p), o if not isinstance(o, str) else nn(o), g))

    q(MODEL, RDF + "type", ARCH + "Model", g_model)
    q(MODEL, SKOS + "prefLabel", literal("Acme online shop", lang="en"), g_model)
    q(MODEL, ARCH + "modelConformsToMetamodel", "https://meta.linked.archi/archimate4/metamodel#ArchiMate4", g_model)
    q(MODEL, VANN + "preferredNamespaceUri", literal(NS), g_model)
    q(MODEL, VANN + "preferredNamespacePrefix", literal("m"), g_model)
    folder = f"{NS}folder/{fixed_id('folder', 'data-flows')}"
    q(folder, RDF + "type", ARCH + "Folder", g_model)
    q(folder, SCHEMA + "name", literal("Data flows", lang="en"), g_model)
    q(folder, DCT + "isPartOf", MODEL, g_model)

    drawn_view = f"{NS}view/{fixed_id('view', 'service-realization')}"
    empty_view = f"{NS}view/{fixed_id('view', 'payment-data-flow')}"
    for v, name in ((drawn_view, "Service realization"), (empty_view, "Payment data flow")):
        q(v, RDF + "type", ARCH + "View", g_sem)
        q(v, RDF + "type", ARCH + "Diagram", g_sem)
        q(v, ARCH + "inModel", MODEL, g_sem)
        q(v, SKOS + "prefLabel", literal(name, lang="en"), g_sem)
    q(empty_view, DCT + "isPartOf", folder, g_model)

    iri = {}
    for key, name, kind in ELEMENTS:
        e = iri[key] = f"{NS}element/{fixed_id('element', key)}"
        q(e, RDF + "type", AM4 + kind, g_sem)
        q(e, SKOS + "prefLabel", literal(name, lang="en"), g_sem)
        q(e, ARCH + "inModel", MODEL, g_sem)
        if key in BOXES:
            q(e, ARCH + "inView", drawn_view, g_sem)

    nodes = {}
    for key, (x, y) in BOXES.items():
        n = nodes[key] = f"{drawn_view}#node-{fixed_id('node', key)}"
        q(n, RDF + "type", VIS + "ArchNode", g_views)
        q(n, VIS + "view", drawn_view, g_views)
        q(n, VIS + "archElement", iri[key], g_views)
        for p, v in (("bounds-x", x), ("bounds-y", y), ("bounds-w", 120), ("bounds-h", 55)):
            q(n, VIS + p, double(v), g_views)

    for kind, s, t in RELATIONSHIPS:
        cls = AM4 + kind
        forms_of = forms.classes[cls]
        r = f"{NS}relationship/{fixed_id('relationship', kind, s, t)}"
        q(r, RDF + "type", cls, g_sem)
        q(r, ARCH + "source", iri[s], g_sem)
        q(r, ARCH + "target", iri[t], g_sem)
        q(r, ARCH + "inModel", MODEL, g_sem)
        q(iri[s], forms_of["qualified"], r, g_sem)
        q(iri[s], forms_of["unqualified"], iri[t], g_sem)
        q(r, RDF + "reifies", ox.Triple(nn(iri[s]), nn(forms_of["unqualified"]), nn(iri[t])), g_sem)
        route = ROUTES.get((kind, s, t))
        if route:
            q(r, ARCH + "inView", drawn_view, g_sem)
            link = f"{drawn_view}#link-{fixed_id('link', kind, s, t)}"
            q(link, RDF + "type", VIS + "Link", g_views)
            q(link, VIS + "view", drawn_view, g_views)
            q(link, VIS + "archRelationship", r, g_views)
            q(link, VIS + "source", nodes[s], g_views)
            q(link, VIS + "target", nodes[t], g_views)
            q(link, VIS + "points", part(link, "points", "0"), g_views)
            for i, (x, y) in enumerate(route):
                cell, point = part(link, "points", str(i)), part(link, "point", str(i))
                q(cell, RDF + "first", point, g_views)
                q(cell, RDF + "rest", part(link, "points", str(i + 1)) if i + 1 < len(route) else RDF + "nil", g_views)
                q(point, RDF + "type", VIS + "Point", g_views)
                q(point, VIS + "point-x", double(x), g_views)
                q(point, VIS + "point-y", double(y), g_views)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    prefixes = {"arch": ARCH, "arch-vis": VIS, "skos": SKOS, "rdf": RDF, "xsd": "http://www.w3.org/2001/XMLSchema#",
                "am4": AM4, "am4mm": "https://meta.linked.archi/archimate4/metamodel#", "dcterms": DCT,
                "schema": SCHEMA, "vann": VANN, "m": NS}
    with open(OUT, "wb") as f:
        ox.serialize(quads, f, format=ox.RdfFormat.TRIG, prefixes=prefixes)
    print(f"{len(quads)} statements -> {os.path.normpath(OUT)}")
    if args.raw:
        return 0
    command, how = lagramgit.resolve()
    if command is None:
        print(f"la-gram-git {how}", file=sys.stderr)
        return 2
    for verb in ("fix", "check"):
        code, out = lagramgit.run(command, [verb, OUT])
        print(f"la-gram-git {verb} ({how}): exit {code}")
        if out:
            print(out)
        if code != 0:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
