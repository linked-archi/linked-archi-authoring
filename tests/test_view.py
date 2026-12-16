"""Tests of linked-archi-view on the example model, the way a model in a repository is changed.

Most tests write with `fix=False`, so they need neither Node.js nor the network. The tests at
the end run la-gram-git itself, when it is installed or $LA_GRAM_GIT names it; npx is never
used here, so a test never downloads anything.
"""
import contextlib
import datetime
import io
import json
import os
import re
import shutil
import struct
import tempfile
import unittest
import zlib
from unittest import mock

import pyoxigraph as ox

from linked_archi_view import __version__, checks, cli, geometry, lagramgit, provenance, render
from linked_archi_view.add import add_view
from linked_archi_view.forms import Forms, resolve_type
from linked_archi_view.rdf import AM4, ARCH, PROV, RDF, SCHEMA, SKOS, VIS, XSD, DCT, ModelError, ModelFile, nn
from linked_archi_view.reifies import fix_reifies

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(ROOT, "skills", "linked-archi-view", "assets", "examples")
MODEL = os.path.join(EXAMPLES, "acme-shop.trig")
SPEC = os.path.join(EXAMPLES, "order-data-flow.yaml")
NS = "https://example.org/acme/shop/"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
DERIV = "https://meta.linked.archi/archimate4/derivation#"
DRAFTER = "https://example.org/acme/agents/view-drafter"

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


def png_file(path, width, rows, before=(), after=()):
    """A PNG of 8-bit RGB `rows`, each a filter byte and the row's bytes; its data in two IDAT chunks."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    data = zlib.compress(b"".join(rows))
    with open(path, "wb") as f:
        f.write(render.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, len(rows), 8, 2, 0, 0, 0))
                + b"".join(chunk(k, b) for k, b in before) + chunk(b"IDAT", data[:7]) + chunk(b"IDAT", data[7:])
                + b"".join(chunk(k, b) for k, b in after) + chunk(b"IEND", b""))


def png_chunks(path):
    """Each chunk of a PNG: its kind, its body, and whether its CRC is right."""
    with open(path, "rb") as f:
        data = f.read()
    out, pos = [], 8
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + size]
        crc = struct.unpack(">I", data[pos + 8 + size:pos + 12 + size])[0]
        out.append((kind, body, crc == zlib.crc32(kind + body)))
        pos += 12 + size
    return out


# la-gram-git check's output, as it prints it, for the tests that give it rather than run it.
OWNER = ("warning: Web shop (Application Component) · Application component Web shop has no owner. "
         "(https://example.org/shapes#Owner)")
VIEWPOINT = ("info: Order data flow (Diagram) · Element Stock of type https://meta.linked.archi/archimate4/onto#DataObject "
             "is not allowed in viewpoint https://meta.linked.archi/archimate4/viewpoints#TechnologyViewpoint. "
             "(https://example.org/shapes#InViewpoint)")
BROKEN = "Order (Data Object) · the first invalid combination. (https://example.org/shapes#Ends)"
WORSE = "Stock (Data Object) · the second invalid combination. (https://example.org/shapes#Ends)"


def check_output(failures=(), warnings=2, notes=(OWNER,)):
    lines = [("✗ " if failures else "✓ ") + "FILE"] + [f"    {f}" for f in failures]
    lines.append(f"  · {warnings} warnings, 0 info")
    if notes:
        lines += [f"  · {len(notes)} from the shapes' SPARQL-based rules (advisory):"] + [f"  ·   {n}" for n in notes]
    lines += ["::error file=FILE,title=la-gram-git::in GitHub Actions only"] if failures else []
    return "\n".join(lines + ["", "1 model file checked: " + ("1 failed." if failures else "all well.")])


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

    def extend_model(self, statements):
        """Add (subject, predicate, object, graph kind) statements to the model's copy."""
        store = ox.Store()
        with open(self.model, "rb") as f:
            store.extend(ox.parse(f.read(), format=ox.RdfFormat.TRIG))
        store.extend(ox.Quad(nn(s), nn(p), nn(o) if isinstance(o, str) else o, nn(f"{NS}graph/{g}"))
                     for s, p, o, g in statements)
        with open(self.model, "wb") as f:
            ox.serialize(store, f, format=ox.RdfFormat.TRIG)

    def element(self, label):
        return ModelFile(self.model).select(f'SELECT ?e WHERE {{ ?e skos:prefLabel "{label}"@en }}')[0]["e"]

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
                             "PREFIX prov: <%s> PREFIX am4: <%s> PREFIX dcterms: <%s> PREFIX schema: <%s> %s"
                             % (ARCH, VIS, SKOS, RDF, PROV, AM4, DCT, SCHEMA, query), use_default_graph_as_union=True)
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

    def test_finds_la_gram_git_named_relative_to_here(self):
        # la-gram-git runs in the work directory, where a relative path would name nothing.
        here = os.path.relpath(__file__)
        with mock.patch.dict(os.environ, {"LA_GRAM_GIT": f"node {here} --flag"}):
            self.assertEqual(lagramgit.resolve(), (["node", os.path.abspath(here), "--flag"], "$LA_GRAM_GIT"))

    def test_runs_la_gram_git_0_through_npx(self):
        # Another major version may lay a file out otherwise, or print its findings otherwise.
        which = {"npx": "/bin/npx"}.get
        with mock.patch.dict(os.environ, {"LA_GRAM_GIT": "", "LA_GRAM_GIT_NPX": "1"}), \
                mock.patch.object(lagramgit.shutil, "which", which):
            self.assertEqual(lagramgit.resolve(), (["/bin/npx", "--yes", "@linked.archi/la-gram-git@0"], "npx"))

    def test_reads_what_la_gram_git_check_prints(self):
        form = "not as la-gram writes it (line 3): `la-gram-git fix FILE` rewrites it"
        after = lagramgit.CheckOutput(
            check_output(failures=(BROKEN, form), warnings=3, notes=(VIEWPOINT, OWNER, "… and 12 more"))
            .replace("FILE", "/work/m.new.trig"), names=("/work/m.new.trig", "m.new.trig"))
        before = lagramgit.CheckOutput(check_output().replace("FILE", "m.before.trig"), names=("m.before.trig",))
        form = form.replace("FILE", "<file>")
        self.assertEqual(after.failures, [BROKEN, form])
        self.assertEqual((after.warnings, after.info, after.rules, after.cut), (3, 0, 3, True))
        self.assertEqual(after.notes, [VIEWPOINT, OWNER])
        self.assertEqual(lagramgit.compare(before, after), ([BROKEN, form], [VIEWPOINT], []))
        self.assertEqual(lagramgit.compare(after, before), ([], [], [VIEWPOINT]))


class Layout(unittest.TestCase):
    def test_fits_a_name_as_la_gram_does(self):
        # What la-gram's labelLayout gives each, with the type's badge in the top right corner.
        cases = [("Payments", 120, 55, ["Payments"], False),
                 ("Payment service provider integration gateway adapter", 120, 55,
                  ["Payment service", "provider", "integration…"], True),
                 ("Supercalifragilisticexpialidocious", 120, 55, ["Supercalifragil", "isticexpialidoc", "ious"], False),
                 ("A very long name that needs more than three lines here", 120, 80,
                  ["A very long", "name that needs", "more than three", "lines here"], False),
                 ("Customer relationship management platform", 160, 55,
                  ["Customer relationship", "management platform"], False),
                 ("Warehouse management", 70, 40, ["Wareho", "use", "manag…"], True)]
        for name, w, h, lines, cut in cases:
            with self.subTest(name):
                shown, needed = geometry.name_lines(name, w, h)
                self.assertEqual((shown, needed > len(shown)), (lines, cut))


class Provenance(unittest.TestCase):
    def test_writes_a_time_as_la_gram_saves_it(self):
        # la-gram-git fix writes a typed literal in its canonical form, as a store gives it back.
        for ms, text in ((120, "2026-12-15T10:20:30.12Z"), (0, "2026-12-15T10:20:30Z"),
                         (100, "2026-12-15T10:20:30.1Z"), (123, "2026-12-15T10:20:30.123Z"),
                         (999.6, "2026-12-15T10:20:30.999Z")):
            with self.subTest(ms):
                when = datetime.datetime(2026, 12, 15, 11, 20, 30, int(ms * 1000),
                                         tzinfo=datetime.timezone(datetime.timedelta(hours=1)))
                stamp = provenance.timestamp(when)
                self.assertEqual(stamp, ox.Literal(text, datatype=nn(XSD + "dateTime")))
                store = ox.Store()
                store.add(ox.Quad(nn("urn:x:s"), nn("urn:x:p"), stamp))
                self.assertEqual(next(iter(store)).object, stamp)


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

        added = self.rows(store, """SELECT ?r ?s ?p ?t ?ptr ?def WHERE {
            ?r prov:wasDerivedFrom ?d ; arch:source ?s ; arch:target ?t ; rdf:reifies <<( ?s ?p ?t )>> ;
               skos:definition ?def ; arch:inModel ?m .
            ?s ?p ?t . ?s ?ptr ?r . FILTER(?ptr != arch:source) }""")
        self.assertEqual(len({r["r"] for r in added}), 4)
        for r in added:
            self.assertRegex(r["r"], "^" + re.escape(NS) + "relationship/" + UUID + "$")
            self.assertRegex(r["def"], "^Derived by ArchiMate's DR3: [A-Z][a-z]+ is assigned to ")
            self.assertEqual(r["p"], AM4 + "accesses")
            self.assertEqual(r["ptr"], AM4 + "qualifiedAccess")
        proposed = list(store.quads_for_pattern(None, nn(ARCH + "approvalState"), nn(ARCH + "Proposed"),
                                                nn(NS + "graph/semantic")))
        self.assertEqual({q.subject.value for q in proposed}, {r["r"] for r in added})
        self.assertEqual(len(self.rows(store, "SELECT ?x WHERE { ?x arch:approvalState ?state }")), 4)
        derived = self.rows(store, "SELECT ?r (COUNT(?d) AS ?n) WHERE { ?r prov:wasDerivedFrom ?d } GROUP BY ?r")
        self.assertTrue(all(int(r["n"]) == 2 for r in derived))
        in_provenance = list(store.quads_for_pattern(None, nn(PROV + "wasDerivedFrom"), None,
                                                     nn(NS + "graph/provenance")))
        self.assertEqual(len(in_provenance), 8)

        _, _, errors = checks.run_checks(ModelFile(out))
        self.assertEqual(errors, 0)

    def test_records_the_edit_as_la_gram_does(self):
        out = os.path.join(self.dir, "out.trig")
        code, text = self.run_add(self.spec(ORDER_FLOW), out=out)
        self.assertEqual(code, 0, text)
        store = ox.Store()
        with open(out, "rb") as f:
            store.extend(ox.parse(f.read(), format=ox.RdfFormat.TRIG))

        runs = self.rows(store, "SELECT ?a ?start ?end ?agent WHERE { ?a a prov:Activity ; prov:startedAtTime ?start ; "
                                "prov:endedAtTime ?end ; prov:wasAssociatedWith ?agent }")
        self.assertEqual(len(runs), 1)
        run = runs[0]
        self.assertRegex(run["a"], "^" + re.escape(NS) + "provenance/edit-" + UUID + "$")
        self.assertEqual(run["agent"], "https://github.com/linked-archi/linked-archi-authoring/releases/tag/v"
                         + __version__ + "#linked-archi-view")
        self.assertEqual(self.rows(store, f"SELECT ?n ?v WHERE {{ <{run['agent']}> a prov:SoftwareAgent, "
                                          f"schema:SoftwareApplication ; schema:name ?n ; schema:softwareVersion ?v }}"),
                         [{"n": "linked-archi-view", "v": __version__}])

        stamped = self.rows(store, f"SELECT ?c ?at ?m WHERE {{ ?c prov:wasGeneratedBy <{run['a']}> ; "
                                   f"prov:generatedAtTime ?at ; dcterms:modified ?m }}")
        drawn = self.rows(store, "SELECT DISTINCT ?c WHERE { ?v skos:prefLabel \"Order data flow\"@en . "
                                 "{ ?c skos:prefLabel \"Order data flow\"@en } UNION { ?c arch:inView ?v } "
                                 "UNION { ?c a arch:Model } }")
        # The model, the view, the six elements and five relationships it draws, four of them added.
        self.assertEqual({r["c"] for r in stamped}, {r["c"] for r in drawn})
        self.assertEqual(len(stamped), 13)
        self.assertEqual({(r["at"], r["m"]) for r in stamped}, {(run["end"], run["end"])})
        created = self.rows(store, "SELECT ?c WHERE { ?c dcterms:created ?t }")
        self.assertEqual(len(created), 5)  # the view and the four relationships
        self.assertEqual(self.rows(store, "SELECT ?c WHERE { ?c prov:wasAttributedTo ?a }"), [])
        for p, g in ((PROV + "wasGeneratedBy", "provenance"), (PROV + "generatedAtTime", "provenance"),
                     (PROV + "startedAtTime", "provenance")):
            self.assertTrue(all(q.graph_name == nn(NS + f"graph/{g}") for q in store.quads_for_pattern(None, nn(p), None)))
        self.assertEqual(len(list(store.quads_for_pattern(nn(NS + "model"), nn(DCT + "modified"), None,
                                                          nn(NS + "graph/model")))), 1)

    def test_names_the_agent_that_ran_it(self):
        out = os.path.join(self.dir, "out.trig")
        with contextlib.redirect_stdout(io.StringIO()) as text:
            code = cli.main(["add", self.model, self.spec(ORDER_FLOW), "--outdir", self.outdir, "--out", out,
                             "--agent", f"<{DRAFTER}>", "--no-fix", "--no-png"])
        self.assertEqual(code, 0, text.getvalue())
        self.assertIn(f"recorded as an edit by <{DRAFTER}> with linked-archi-view {__version__}: ", text.getvalue())
        store = ox.Store()
        with open(out, "rb") as f:
            store.extend(ox.parse(f.read(), format=ox.RdfFormat.TRIG))
        run = self.rows(store, "SELECT ?a WHERE { ?a a prov:Activity }")
        self.assertEqual(len(run), 1)
        agents = self.rows(store, f"SELECT ?g WHERE {{ <{run[0]['a']}> prov:wasAssociatedWith ?g }}")
        self.assertEqual({r["g"] for r in agents}, {provenance.AGENT, DRAFTER})
        # Named only: nothing of it stays when the activity goes, and la-gram's panel shows the skill.
        self.assertEqual(list(store.quads_for_pattern(nn(DRAFTER), None, None)), [])
        # What the edit makes is the agent's: the view and the four relationships, not what it only draws.
        attributed = {r["c"] for r in self.rows(store, f"SELECT ?c WHERE {{ ?c prov:wasAttributedTo <{DRAFTER}> }}")}
        self.assertEqual(attributed, {r["c"] for r in self.rows(store, "SELECT ?c WHERE { ?c dcterms:created ?t }")})
        self.assertEqual(len(attributed), 5)
        self.assertIn("relationships added, marked Proposed for a person to approve, attributed to "
                      f"<{DRAFTER}>:", text.getvalue())

    def test_refuses_an_agent_named_otherwise_than_by_an_iri(self):
        for ref in ("drafter", "<drafter>", "ex:drafter"):
            with self.subTest(ref), self.assertRaises(ModelError):
                self.run_add(self.spec(ORDER_FLOW), agent=ref)
        self.assertFalse(os.path.exists(os.path.join(self.outdir, "add-view-report.txt")))

    def test_replaces_an_earlier_record(self):
        lagram, mp = "https://app.linked.archi/la-gram/v0.3.0", NS + "provenance/"
        web_shop, order, customer = self.element("Web shop"), self.element("Order"), self.element("Customer")
        earlier = ox.Literal("2026-11-30T09:15:42.12Z", datatype=nn(XSD + "dateTime"))
        importer = "https://example.org/acme/agents/importer"
        self.extend_model([(web_shop, DCT + "modified", earlier, "semantic"),
                           (web_shop, PROV + "wasAttributedTo", importer, "provenance"),
                           (web_shop, PROV + "wasGeneratedBy", mp + "edit-1", "provenance"),
                           (web_shop, PROV + "generatedAtTime", earlier, "provenance"),
                           (order, PROV + "wasGeneratedBy", mp + "edit-1", "provenance"),
                           (customer, PROV + "wasGeneratedBy", mp + "edit-2", "provenance"),
                           (mp + "edit-1", RDF + "type", PROV + "Activity", "provenance"),
                           (mp + "edit-1", PROV + "endedAtTime", earlier, "provenance"),
                           (mp + "edit-1", PROV + "wasAssociatedWith", lagram, "provenance"),
                           (mp + "edit-1", PROV + "wasAssociatedWith", mp + "user-1", "provenance"),
                           (mp + "edit-1", PROV + "wasAssociatedWith", DRAFTER, "provenance"),
                           (mp + "user-1", RDF + "type", PROV + "Person", "provenance"),
                           (mp + "user-1", SCHEMA + "name", ox.Literal("Lead Architect"), "provenance"),
                           (mp + "edit-2", RDF + "type", PROV + "Activity", "provenance"),
                           (mp + "edit-2", PROV + "wasAssociatedWith", lagram, "provenance"),
                           (mp + "edit-2", PROV + "wasAssociatedWith", mp + "user-2", "provenance"),
                           (mp + "user-2", RDF + "type", PROV + "Person", "provenance"),
                           # la-gram removed the activity of an earlier version of this skill, not its agent.
                           (provenance.RELEASES + "v0.0.1", RDF + "type", PROV + "SoftwareAgent", "provenance"),
                           (provenance.RELEASES + "v0.0.1", SCHEMA + "name", ox.Literal("linked-archi-view"), "provenance")])
        spec = {"view": {"label": "Ordering"}, "nodes": {"web-shop": {"label": "Web shop", "x": 40, "y": 40},
                                                         "order": {"label": "Order", "x": 240, "y": 40}}}
        code, out = self.run_add(self.spec(spec), write=True)
        self.assertEqual(code, 0, out)
        self.assertIn("unexpected removals 0; unexpected additions 0; missing 0", out)
        m = ModelFile(self.model)
        run = m.select("SELECT ?a WHERE { ?a a prov:Activity ; prov:wasAssociatedWith ?g "
                       f"FILTER(STRSTARTS(STR(?g), \"{provenance.RELEASES}\")) }}")[0]["a"]
        for p in (DCT + "modified", PROV + "wasGeneratedBy", PROV + "generatedAtTime"):
            values = [q.object for q in m.store.quads_for_pattern(nn(web_shop), nn(p), None)]
            self.assertEqual(len(values), 1, p)
        self.assertEqual(m.select(f"SELECT ?a WHERE {{ <{web_shop}> prov:wasGeneratedBy ?a }}")[0]["a"], run)
        # The earlier activity names nothing now: it goes, with its user; la-gram's agent is la-gram's to remove.
        for gone in (mp + "edit-1", mp + "user-1", provenance.RELEASES + "v0.0.1"):
            self.assertFalse(m.exists(gone), gone)
        for kept in (mp + "edit-2", mp + "user-2"):
            self.assertTrue(m.exists(kept), kept)
        self.assertFalse(m.ask(f"ASK {{ ?a prov:wasAssociatedWith <{DRAFTER}> }}"))
        # Origin is no part of the record: a later edit leaves it.
        self.assertTrue(m.ask(f"ASK {{ <{web_shop}> prov:wasAttributedTo <{importer}> }}"))
        self.assertTrue(m.ask(f"ASK {{ <{customer}> prov:wasGeneratedBy <{mp}edit-2> }}"))

    def test_takes_as_premises_only_what_the_model_states(self):
        # A potential derivation is a proposition: it holds once a modeller confirms it.
        web_shop, reserve = self.element("Web shop"), self.element("Reserve stock")
        proposed = NS + "relationship/0123456789abcdef0123"
        self.extend_model([(proposed, RDF + "type", AM4 + "Assignment", "semantic"),
                           (proposed, ARCH + "source", web_shop, "semantic"),
                           (proposed, ARCH + "target", reserve, "semantic"),
                           (proposed, RDF + "reifies", ox.Triple(nn(web_shop), nn(AM4 + "assignedTo"), nn(reserve)), "semantic"),
                           (proposed, DERIV + "derivationCertainty", DERIV + "Potential", "semantic")])
        spec = {"view": {"label": "Stock keeping"},
                "nodes": {"web-shop": {"label": "Web shop", "x": 40, "y": 40}, "stock": {"label": "Stock", "x": 240, "y": 40}},
                "links": [{"from": "web-shop", "to": "stock", "type": "WriteAccess", "create": {"derivedFrom": "auto"}}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        self.assertIn("derivedFrom auto found no Assignment from Web shop", out)
        self.extend_model([(web_shop, AM4 + "assignedTo", reserve, "semantic"),
                           (web_shop, AM4 + "qualifiedAssignment", proposed, "semantic")])
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 0, out)
        self.assertIn("Derived by ArchiMate's DR3: Web shop is assigned to Reserve stock, which writes Stock.", out)

    def test_lifts_from_a_derived_access_as_the_rules_do(self):
        # DR3 takes a valid derivation as a premise as it takes a stated relationship.
        reads = ModelFile(self.model).select("""SELECT ?r WHERE { ?r a am4:ReadAccess ; arch:source ?f ; arch:target ?o .
            ?f skos:prefLabel "Take payment"@en . ?o skos:prefLabel "Order"@en }""")[0]["r"]
        self.extend_model([(reads, PROV + "wasDerivedFrom", NS + "relationship/elsewhere", "provenance")])
        spec = {"view": {"label": "Payments read"},
                "nodes": {"payments": {"label": "Payments", "x": 40, "y": 40}, "order": {"label": "Order", "x": 240, "y": 40}},
                "links": [{"from": "payments", "to": "order", "type": "ReadAccess", "create": {"derivedFrom": "auto"}}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 0, out)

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
        code, out = self.run_add(self.spec(spec), write=True, agent=DRAFTER)
        self.assertEqual(code, 0, out)
        m = ModelFile(self.model)
        self.assertEqual(len(m.select(f"SELECT ?n WHERE {{ ?n av:view <{before}> ; a av:ArchNode }}")), 2)
        self.assertEqual(len(m.select('SELECT ?v WHERE { ?v skos:prefLabel "Payment data flow"@en }')), 1)
        # The diagram was there: only the relationship the edit makes is the agent's.
        attributed = m.select(f"SELECT ?c WHERE {{ ?c prov:wasAttributedTo <{DRAFTER}> }}")
        self.assertEqual(len(attributed), 1)
        self.assertTrue(m.ask(f"ASK {{ <{attributed[0]['c']}> a am4:WriteAccess }}"))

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

    def test_draws_a_refused_spec_with_what_is_wrong_in_red(self):
        code, out = self.run_add(self.spec(ORDER_FLOW))
        self.assertEqual(code, 0, out)
        earlier = os.path.join(self.outdir, "acme-shop.new.trig")
        self.assertTrue(os.path.exists(earlier))
        spec = json.loads(json.dumps(ORDER_FLOW))
        spec["nodes"]["payment"].update(x=500, y=80)  # onto Payments; the line between them goes diagonal
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        self.assertIn("preview of the spec, what is wrong in red: ", out)
        self.assertFalse(os.path.exists(earlier), "the earlier run's result is left, as if it were this run's")
        with open(os.path.join(self.outdir, "order-data-flow.svg"), encoding="utf-8") as f:
            red = [line for line in f if f'stroke="{render.FAULT}"' in line]
        self.assertEqual(sum(line.startswith("<rect") for line in red), 2)  # Payments and Payment
        self.assertEqual(sum(line.startswith("<polyline") for line in red), 1)  # the line between them

    def test_warns_of_what_la_gram_would_show_badly(self):
        cases = {
            "a name cut short": ({"a": {"label": "Online ordering", "x": 40, "y": 40, "w": 40, "h": 40}},
                                 "box a: 'Online ordering' needs 5 lines in a 40×40 box, which holds 3; "
                                 "la-gram cuts it with …"),
            "a drawing far out": ({"a": {"label": "Web shop", "x": 40, "y": 600}, "b": {"label": "Order", "x": 600, "y": 600}},
                                  "the drawing starts at (40, 600); la-gram opens a view at (0, 0)"),
        }
        for name, (nodes, warning) in cases.items():
            with self.subTest(name):
                code, out = self.run_add(self.spec({"view": {"label": f"Test {name}"}, "nodes": nodes}))
                self.assertEqual(code, 0, out)
                self.assertIn(warning, self.report())
        code, out = self.run_add(self.spec(ORDER_FLOW))
        self.assertNotIn("la-gram cuts", self.report())
        self.assertNotIn("la-gram opens", self.report())

    def test_numbers_lines_as_the_spec_does(self):
        spec = {"view": {"label": "Numbered"},
                "nodes": {"a": {"label": "Web shop", "x": 0, "y": 0}, "b": {"label": "Order", "x": 300, "y": 200}},
                "links": [{"from": "nowhere", "to": "a"},
                          {"from": "a", "to": "b", "type": "WriteAccess", "points": [[120, 20], [300, 220]]}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        self.assertIn("link 1 (nowhere → a): from and to must be boxes of the spec", out)
        self.assertIn("link 2 (a → b): diagonal segment", out)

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

    def test_cuts_a_png_to_the_drawing(self):
        # Chrome is given a window taller than the drawing; its screenshot is cut to the drawing.
        rows = [bytes([0 if i == 0 else 2]) + bytes(range(i, i + 9)) for i in range(6)]  # 3 pixels a row
        path = os.path.join(self.dir, "p.png")
        png_file(path, 3, rows, before=[(b"pHYs", bytes(9))], after=[(b"tEXt", b"Software\0test")])
        render.crop_png(path, 3, 4)
        chunks = png_chunks(path)
        self.assertEqual([kind for kind, _, _ in chunks], [b"IHDR", b"pHYs", b"IDAT", b"tEXt", b"IEND"])
        self.assertTrue(all(ok for _, _, ok in chunks))
        self.assertEqual(struct.unpack(">II", chunks[0][1][:8]), (3, 4))
        self.assertEqual(zlib.decompress(chunks[2][1]), b"".join(rows[:4]))

    def test_cuts_a_png_at_a_device_scale_in_proportion(self):
        path = os.path.join(self.dir, "p.png")
        png_file(path, 6, [bytes(19)] * 10)  # 6 pixels a row for a drawing 3 wide
        render.crop_png(path, 3, 2)
        self.assertEqual(struct.unpack(">II", png_chunks(path)[0][1][:8]), (6, 4))

    def test_leaves_a_png_no_taller_than_the_drawing(self):
        path = os.path.join(self.dir, "p.png")
        png_file(path, 3, [bytes(10)] * 3)
        with open(path, "rb") as f:
            before = f.read()
        render.crop_png(path, 3, 5)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    @unittest.skipUnless(render.chrome(), "no Chrome or Chromium")
    def test_a_png_preview_has_the_drawing_s_size(self):
        m = ModelFile(self.model)
        os.makedirs(self.outdir)
        svg, png = render.render_view(m, m.store, render.find_view(m, "Service realization"),
                                      os.path.join(self.outdir, "sr.svg"))
        with open(svg, encoding="utf-8") as f:
            w, h = map(int, re.search(r'width="(\d+)" height="(\d+)"', f.read()).groups())
        pw, ph = struct.unpack(">II", png_chunks(png)[0][1][:8])
        self.assertEqual(ph, round(h * pw / w))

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


class LaGramGitSays(Work):
    """What a write makes of la-gram-git check's output, given here rather than run: no Node.js."""

    def add_with(self, after, before=None, after_code=0, before_code=0):
        def run(command, args, cwd=None, timeout=600):
            if args[0] == "fix":
                return 0, "1 file rewritten"
            name = os.path.basename(args[-1])
            text, code = (after, after_code) if ".new." in name else (before or check_output(), before_code)
            return code, text.replace("FILE", name)
        with mock.patch.object(lagramgit, "resolve", return_value=(["la-gram-git"], "PATH")), \
                mock.patch.object(lagramgit, "run", side_effect=run):
            return self.run_add(self.spec(ORDER_FLOW), fix=True)

    def test_lists_the_findings_the_change_adds(self):
        code, out = self.add_with(check_output(warnings=3, notes=(VIEWPOINT, OWNER)))
        self.assertEqual(code, 0, out)
        self.assertIn("warnings 2 -> 3, info 0 -> 0, SPARQL-based rules 1 -> 2; listed: 1 new, 0 gone", out)
        warnings = out.split("\nwarnings:\n", 1)[1]
        self.assertIn("la-gram-git lists 1 finding the model did not have:", warnings)
        self.assertIn("Element Stock of type am4:DataObject is not allowed in viewpoint am4vp:TechnologyViewpoint",
                      warnings)
        self.assertNotIn("has no owner", warnings)  # the model had it
        self.assertIn("la-gram-git counts 1 warning more than the model had", warnings)

    def test_refuses_a_failure_the_change_brings(self):
        code, out = self.add_with(check_output(failures=(BROKEN,)), after_code=1)
        self.assertEqual(code, 1, out)
        self.assertIn("la-gram-git check fails on what the change adds:\n      " + BROKEN, out)

    def test_lets_a_model_fail_as_it_did(self):
        code, out = self.add_with(check_output(failures=(BROKEN,)), check_output(failures=(BROKEN,)), 1, 1)
        self.assertEqual(code, 0, out)
        self.assertIn("la-gram-git check fails on the model already, and on nothing the change adds", out)

    def test_refuses_a_failure_added_to_a_failing_model(self):
        code, out = self.add_with(check_output(failures=(BROKEN, WORSE)), check_output(failures=(BROKEN,)), 1, 1)
        self.assertEqual(code, 1, out)
        problems = out.split("\nproblems:\n", 1)[1]
        self.assertIn(WORSE, problems)
        self.assertNotIn(BROKEN, problems)

    def test_refuses_when_la_gram_git_cannot_check(self):
        code, out = self.add_with("Error: out of memory", after_code=2)
        self.assertEqual(code, 1, out)
        self.assertIn("la-gram-git check could not run: Error: out of memory", out)


@unittest.skipUnless(la_gram_git_installed(), "la-gram-git is not installed and $LA_GRAM_GIT is not set")
class WithLaGramGit(Work):
    def test_the_example_model_is_as_la_gram_writes_it(self):
        code, out = lagramgit.run(la_gram_git_installed(), ["check", MODEL], cwd=ROOT)
        self.assertEqual(code, 0, out)

    def test_a_written_view_passes_la_gram_git_check(self):
        code, out = self.run_add(self.spec(ORDER_FLOW), write=True, fix=True, agent=DRAFTER)
        self.assertEqual(code, 0, out)
        self.assertIn("la-gram-git check: passed", self.report())
        self.assertIn("la-gram-git findings, the model -> the result: ", self.report())
        code, out = lagramgit.run(la_gram_git_installed(), ["check", self.model], cwd=self.dir)
        self.assertEqual(code, 0, out)

    def test_lists_what_la_gram_git_finds_in_a_view_outside_its_viewpoint(self):
        spec = json.loads(json.dumps(ORDER_FLOW))
        spec["view"]["viewpoint"] = "am4vp:TechnologyViewpoint"  # fits none of the boxes
        code, out = self.run_add(self.spec(spec), fix=True)
        self.assertEqual(code, 0, out)
        warnings = out.split("\nwarnings:\n", 1)[1]
        self.assertRegex(warnings, r"la-gram-git lists \d+ findings? the model did not have:")
        self.assertIn("am4vp:TechnologyViewpoint", warnings)

    def test_refuses_a_relationship_the_metamodel_does_not_allow(self):
        spec = {"view": {"label": "Order inside Web shop"},
                "nodes": {"order": {"label": "Order", "x": 40, "y": 40},
                          "web-shop": {"label": "Web shop", "x": 240, "y": 40}},
                "links": [{"from": "order", "to": "web-shop", "type": "Composition", "create": True}]}
        code, out = self.run_add(self.spec(spec), fix=True)
        self.assertEqual(code, 1, out)
        problems = out.split("\nproblems:\n", 1)[1]
        self.assertIn("la-gram-git check fails on what the change adds:", problems)
        self.assertIn("(Composition)", problems)


if __name__ == "__main__":
    unittest.main()
