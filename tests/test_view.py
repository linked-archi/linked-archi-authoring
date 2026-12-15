"""Tests of linked-archi-view on the example model, the way a model in a repository is changed.

Most tests write with `fix=False`, so they need neither Node.js nor the network. The tests at
the end run la-gram-git itself, when it is installed or $LA_GRAM_GIT names it; npx is never
used here, so a test never downloads anything.
"""
import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest

import pyoxigraph as ox

from linked_archi_view import checks, lagramgit, render
from linked_archi_view.add import add_view
from linked_archi_view.forms import Forms, resolve_type
from linked_archi_view.rdf import AM4, ARCH, PROV, RDF, SKOS, VIS, DCT, ModelError, ModelFile, nn
from linked_archi_view.reifies import fix_reifies

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(ROOT, "skills", "linked-archi-view", "assets", "examples")
MODEL = os.path.join(EXAMPLES, "acme-shop.trig")
SPEC = os.path.join(EXAMPLES, "order-data-flow.yaml")
NS = "https://example.org/acme/shop/"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"

ORDER_FLOW = {
    "view": {"label": "Order data flow", "folder": "Data flows"},
    "nodes": {
        "web-shop": {"label": "Web shop", "x": 40, "y": 160},
        "order": {"label": "Order", "x": 240, "y": 160},
        "payments": {"label": "Payments", "x": 440, "y": 60},
        "warehouse": {"label": "Warehouse", "x": 440, "y": 260},
        "payment": {"label": "Payment", "x": 640, "y": 60},
        "stock": {"label": "Stock", "x": 640, "y": 260},
    },
    "links": [
        {"from": "web-shop", "to": "order", "type": "WriteAccess"},
        {"from": "payments", "to": "order", "type": "ReadAccess", "bends": [[400, 87], [400, 175]],
         "create": {"derivedFrom": "auto"}},
        {"from": "warehouse", "to": "order", "type": "ReadAccess", "bends": [[400, 287], [400, 200]],
         "create": {"derivedFrom": "auto"}},
        {"from": "payments", "to": "payment", "type": "WriteAccess", "create": {"derivedFrom": "auto"}},
        {"from": "warehouse", "to": "stock", "type": "WriteAccess", "create": {"derivedFrom": "auto"}},
    ],
}


def la_gram_git_installed():
    """la-gram-git when it is there without downloading: $LA_GRAM_GIT or PATH."""
    if os.environ.get("LA_GRAM_GIT") or shutil.which("la-gram-git"):
        command, how = lagramgit.resolve()
        return command if how != "npx" else None
    return None


class Work(unittest.TestCase):
    """A temporary copy of the example model, and quiet runs of the commands."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="la-view-test-")
        self.model = os.path.join(self.dir, "acme-shop.trig")
        shutil.copyfile(MODEL, self.model)
        self.outdir = os.path.join(self.dir, "work")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def spec(self, data, name="spec.json"):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def run_add(self, spec, **kwargs):
        kwargs.setdefault("fix", False)
        kwargs.setdefault("png", False)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = add_view(self.model, spec, self.outdir, **kwargs)
        return code, out.getvalue()

    def report(self):
        with open(os.path.join(self.outdir, "add-view-report.txt"), encoding="utf-8") as f:
            return f.read()

    @staticmethod
    def rows(store, query):
        result = store.query("PREFIX arch: <%s> PREFIX av: <%s> PREFIX skos: <%s> PREFIX rdf: <%s> "
                             "PREFIX prov: <%s> PREFIX am4: <%s> PREFIX dcterms: <%s> %s"
                             % (ARCH, VIS, SKOS, RDF, PROV, AM4, DCT, query), use_default_graph_as_union=True)
        names = [v.value for v in result.variables]
        return [{n: (None if s[n] is None else s[n].value) for n in names} for s in result]


class ModelAndForms(unittest.TestCase):
    def test_reads_the_example_model(self):
        m = ModelFile(MODEL)
        self.assertEqual(m.model_iri, NS + "model")
        self.assertEqual(m.namespace, NS)
        self.assertEqual(m.lang, "en")
        self.assertTrue(m.named)
        self.assertEqual(m.graphs["semantic"], NS + "graph/semantic")
        self.assertEqual(m.graphs["views"], NS + "graph/views")

    def test_expands_references(self):
        m = ModelFile(MODEL)
        web_shop = m.select('SELECT ?e WHERE { ?e skos:prefLabel "Web shop"@en }')[0]["e"]
        self.assertEqual(m.expand(web_shop.rsplit("/", 1)[1]), web_shop)
        self.assertEqual(m.expand("am4:Flow"), AM4 + "Flow")
        self.assertEqual(m.expand("model"), NS + "model")
        with self.assertRaises(ModelError):
            m.expand("nope:thing")

    def test_relationship_forms_follow_the_metamodel(self):
        forms = Forms()
        self.assertEqual(forms.classes[AM4 + "ReadAccess"],
                         {"unqualified": AM4 + "accesses", "qualified": AM4 + "qualifiedAccess"})
        self.assertEqual(forms.classes[AM4 + "Serving"]["qualified"], AM4 + "qualifiedServing")

    def test_notice_states_the_forms_tables_license(self):
        # NOTICE says the table derives from CC BY 4.0 ontologies. A rebuild that takes classes
        # from a namespace under another license (EDGY's is share-alike) must change NOTICE too.
        with open(os.path.join(ROOT, "skills", "linked-archi-view", "assets", "relationship-forms.json")) as f:
            namespaces = json.load(f)["namespaces"]
        with open(os.path.join(ROOT, "NOTICE")) as f:
            self.assertIn("CC-BY-4.0", f.read())
        for ns, lic in namespaces.items():
            self.assertRegex(lic or "", r"^https?://creativecommons\.org/licenses/by/4\.0/$", ns)
        ns_of = [c.rsplit("#", 1)[0] + "#" if "#" in c else c.rsplit("/", 1)[0] + "/" for c in Forms().classes]
        self.assertLessEqual(set(ns_of), set(namespaces))

    def test_resolves_types(self):
        m, forms = ModelFile(MODEL), Forms()
        self.assertEqual(resolve_type(m, forms, "ReadAccess"), (AM4 + "ReadAccess", None))
        self.assertEqual(resolve_type(m, forms, "Triggering")[0], AM4 + "Triggering")  # not used in the model
        self.assertIsNone(resolve_type(m, forms, "Teleportation")[0])

    def test_refuses_a_file_with_no_model(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.ttl")
            with open(path, "w") as f:
                f.write("<https://example.org/a> <https://example.org/b> <https://example.org/c> .\n")
            with self.assertRaises(ModelError):
                ModelFile(path)


class AddView(Work):
    def test_dry_run_leaves_the_model_alone(self):
        with open(self.model, "rb") as f:
            before = f.read()
        code, out = self.run_add(self.spec(ORDER_FLOW))
        self.assertEqual(code, 0, out)
        with open(self.model, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertIn("dry run", out)
        self.assertIn("unexpected removals 0; unexpected additions 0; missing 0", self.report())
        self.assertTrue(os.path.exists(os.path.join(self.outdir, "order-data-flow.svg")))

    def test_writes_the_view_as_la_gram_does(self):
        out = os.path.join(self.dir, "out.trig")
        code, text = self.run_add(self.spec(ORDER_FLOW), out=out)
        self.assertEqual(code, 0, text)
        store = ox.Store()
        with open(out, "rb") as f:
            store.extend(ox.parse(f.read(), format=ox.RdfFormat.TRIG))

        view = self.rows(store, 'SELECT ?v WHERE { ?v a arch:View, arch:Diagram ; skos:prefLabel "Order data flow"@en ; '
                                'arch:inModel ?m ; dcterms:isPartOf ?f . ?f a arch:Folder }')
        self.assertEqual(len(view), 1)
        v = view[0]["v"]
        self.assertRegex(v, "^" + re.escape(NS) + "view/" + UUID + "$")

        nodes = self.rows(store, f"SELECT ?n ?e WHERE {{ ?n a av:ArchNode ; av:view <{v}> ; av:archElement ?e ; "
                                 f"av:bounds-x ?x ; av:bounds-y ?y ; av:bounds-w ?w ; av:bounds-h ?h }}")
        self.assertEqual(len(nodes), 6)
        for n in nodes:
            self.assertRegex(n["n"], "^" + re.escape(v) + "#node-" + UUID + "$")

        links = self.rows(store, f"SELECT ?l ?head WHERE {{ ?l a av:Link ; av:view <{v}> ; av:archRelationship ?r ; "
                                 f"av:source ?s ; av:target ?t ; av:points ?head }}")
        self.assertEqual(len(links), 5)
        for lk in links:
            self.assertRegex(lk["l"], "^" + re.escape(v) + "#link-" + UUID + "$")
            self.assertEqual(lk["head"], lk["l"] + "-points-0")
            first = self.rows(store, f"SELECT ?p WHERE {{ <{lk['head']}> rdf:first ?p . ?p a av:Point ; "
                                     f"av:point-x ?x ; av:point-y ?y }}")
            self.assertEqual(first[0]["p"], lk["l"] + "-point-0")

        members = self.rows(store, f"SELECT ?m WHERE {{ ?m arch:inView <{v}> }}")
        self.assertEqual(len(members), 11)  # six elements, five relationships

        added = self.rows(store, """SELECT ?r ?s ?p ?t ?ptr WHERE {
            ?r prov:wasDerivedFrom ?d ; arch:source ?s ; arch:target ?t ; rdf:reifies <<( ?s ?p ?t )>> ;
               skos:definition ?def ; arch:inModel ?m .
            ?s ?p ?t . ?s ?ptr ?r . FILTER(?ptr != arch:source) }""")
        self.assertEqual(len({r["r"] for r in added}), 4)
        for r in added:
            self.assertRegex(r["r"], "^" + re.escape(NS) + "relationship/" + UUID + "$")
            self.assertEqual(r["p"], AM4 + "accesses")
            self.assertEqual(r["ptr"], AM4 + "qualifiedAccess")
        derived = self.rows(store, "SELECT ?r (COUNT(?d) AS ?n) WHERE { ?r prov:wasDerivedFrom ?d } GROUP BY ?r")
        self.assertTrue(all(int(r["n"]) == 2 for r in derived))
        in_provenance = list(store.quads_for_pattern(None, nn(PROV + "wasDerivedFrom"), None,
                                                     nn(NS + "graph/provenance")))
        self.assertEqual(len(in_provenance), 8)

        _, _, errors = checks.run_checks(ModelFile(out))
        self.assertEqual(errors, 0)

    def test_reads_the_yaml_example_spec(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("PyYAML is not installed")
        code, out = self.run_add(SPEC)
        self.assertEqual(code, 0, out)
        self.assertIn("relationships to add: 4", out)

    def test_fills_an_empty_diagram(self):
        spec = {"view": {"label": "Payment data flow", "use_existing": True},
                "nodes": {"payments": {"label": "Payments", "x": 40, "y": 40},
                          "payment": {"label": "Payment", "x": 240, "y": 40}},
                "links": [{"from": "payments", "to": "payment", "type": "WriteAccess",
                           "create": {"derivedFrom": "auto"}}]}
        before = ModelFile(self.model).select('SELECT ?v WHERE { ?v skos:prefLabel "Payment data flow"@en }')[0]["v"]
        code, out = self.run_add(self.spec(spec), write=True)
        self.assertEqual(code, 0, out)
        m = ModelFile(self.model)
        self.assertEqual(len(m.select(f"SELECT ?n WHERE {{ ?n av:view <{before}> ; a av:ArchNode }}")), 2)
        self.assertEqual(len(m.select('SELECT ?v WHERE { ?v skos:prefLabel "Payment data flow"@en }')), 1)

    def test_refuses_what_la_gram_would_not_draw(self):
        cases = {
            "overlapping boxes": {"nodes": {"a": {"label": "Web shop", "x": 0, "y": 0},
                                            "b": {"label": "Order", "x": 60, "y": 20}}},
            "an unknown name": {"nodes": {"a": {"label": "Teleporter", "x": 0, "y": 0}}},
            "one element twice": {"nodes": {"a": {"label": "Order", "x": 0, "y": 0},
                                            "b": {"label": "Order", "x": 300, "y": 0}}},
            "a taken name": {"view": {"label": "Service realization"}, "nodes": {}},
            "a diagonal": {"nodes": {"a": {"label": "Web shop", "x": 0, "y": 0},
                                     "b": {"label": "Order", "x": 300, "y": 200}},
                           "links": [{"from": "a", "to": "b", "type": "WriteAccess", "points": [[120, 20], [300, 220]]}]},
            "a missing relationship": {"nodes": {"a": {"label": "Order", "x": 0, "y": 0},
                                                 "b": {"label": "Stock", "x": 300, "y": 0}},
                                       "links": [{"from": "a", "to": "b", "type": "Flow"}]},
        }
        with open(self.model, "rb") as f:
            before = f.read()
        for name, spec in cases.items():
            with self.subTest(name):
                spec = {"view": {"label": f"Test {name}"}, **spec}
                code, out = self.run_add(self.spec(spec), write=True)
                self.assertEqual(code, 1, out)
                self.assertIn("problems:", out)
                with open(self.model, "rb") as f:
                    self.assertEqual(f.read(), before)

    def test_writes_a_turtle_model(self):
        flat = os.path.join(self.dir, "acme-shop.ttl")
        store = ox.Store()
        with open(MODEL, "rb") as f:
            store.extend(ox.parse(f.read(), format=ox.RdfFormat.TRIG))
        with open(flat, "wb") as f:
            ox.serialize((q.triple for q in store), f, format=ox.RdfFormat.TURTLE)
        self.model = flat
        out = os.path.join(self.dir, "out.ttl")
        code, text = self.run_add(self.spec(ORDER_FLOW), out=out)
        self.assertEqual(code, 0, text)
        m = ModelFile(out)
        self.assertFalse(m.named)
        self.assertEqual(len(m.select('SELECT ?v WHERE { ?v skos:prefLabel "Order data flow"@en }')), 1)


class LookAndRepair(Work):
    def test_renders_every_diagram(self):
        m = ModelFile(self.model)
        os.makedirs(self.outdir)
        v = render.find_view(m, "Service realization")
        svg, png = render.render_view(m, m.store, v, os.path.join(self.outdir, "sr.svg"), png=False)
        with open(svg, encoding="utf-8") as f:
            text = f.read()
        for name in ("Customer", "Place order", "Web shop", "Payments", "Card payment", "Online ordering"):
            self.assertIn(name, text)
        self.assertEqual(text.count("<polyline"), 5)
        self.assertIsNone(png)

    def test_inventory_and_checks(self):
        m = ModelFile(self.model)
        rows = {r["label"]: r for r in checks.inventory(m)}
        self.assertEqual(int(rows["Service realization"]["nodes"]), 6)
        self.assertEqual(int(rows["Payment data flow"]["nodes"]), 0)
        summary, report, errors = checks.run_checks(m)
        self.assertEqual(errors, 0)
        self.assertIn("WARN  empty-diagram                  1", "\n".join(summary))

    def test_repairs_reifies_left_by_a_namespace_change(self):
        m = ModelFile(self.model)
        r = m.select("SELECT ?r ?s ?p ?t WHERE { ?r rdf:reifies <<( ?s ?p ?t )>> } ORDER BY ?r LIMIT 1")[0]
        old_ns = "https://example.org/archimate/old/"
        stale = ox.Triple(nn(r["s"].replace(NS, old_ns)), nn(r["p"]), nn(r["t"].replace(NS, old_ns)))
        q = next(m.store.quads_for_pattern(nn(r["r"]), nn(RDF + "reifies"), None))
        m.store.remove(q)
        m.store.add(ox.Quad(q.subject, q.predicate, stale, q.graph_name))
        with open(self.model, "wb") as f:
            ox.serialize(m.store, f, format=ox.RdfFormat.TRIG)
        broken = ModelFile(self.model)
        _, _, errors = checks.run_checks(broken)
        self.assertGreater(errors, 0)

        out = os.path.join(self.dir, "repaired.trig")
        with contextlib.redirect_stdout(io.StringIO()) as text:
            code = fix_reifies(broken, self.outdir, out=out, fix=False)
        self.assertEqual(code, 0, text.getvalue())
        repaired = ModelFile(out)
        self.assertEqual(len(repaired.store), len(broken.store))
        self.assertEqual(checks.run_checks(repaired)[2], 0)


@unittest.skipUnless(la_gram_git_installed(), "la-gram-git is not installed and $LA_GRAM_GIT is not set")
class WithLaGramGit(Work):
    def test_the_example_model_is_as_la_gram_writes_it(self):
        code, out = lagramgit.run(la_gram_git_installed(), ["check", MODEL], cwd=ROOT)
        self.assertEqual(code, 0, out)

    def test_a_written_view_passes_la_gram_git_check(self):
        code, out = self.run_add(self.spec(ORDER_FLOW), write=True, fix=True)
        self.assertEqual(code, 0, out)
        self.assertIn("la-gram-git check: passed", self.report())
        code, out = lagramgit.run(la_gram_git_installed(), ["check", self.model], cwd=self.dir)
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
