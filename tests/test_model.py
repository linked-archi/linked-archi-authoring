"""Tests of linked-archi-model on the package's example model, the way a model in a repository is changed.

Most tests write with `fix=False`, so they need neither Node.js nor the network. The tests at
the end run la-gram-git itself, when it is installed or $LA_GRAM_GIT names it; npx is never
used here, so a test never downloads anything.
"""
import contextlib
import filecmp
import io
import json
import os
import re
import shutil
import tempfile
import unittest

import pyoxigraph as ox

import linked_archi_model
import linked_archi_view
from linked_archi_model import lagramgit, provenance
from linked_archi_model import cli
from linked_archi_model.add import add_content
from linked_archi_model.elements import ElementTypes, resolve
from linked_archi_model.findings import Concepts
from linked_archi_model.inventory import inventory
from linked_archi_model.names import Contents
from linked_archi_model.new import new_model
from linked_archi_model.rdf import AM4, ARCH, DCT, PROV, RDF, RDFS, SCHEMA, SKOS, VANN, ModelError, ModelFile, nn
from linked_archi_model.sources import Document, selection
from linked_archi_view import provenance as view_provenance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIEW_SKILL = os.path.join(ROOT, "skills", "linked-archi-view")
MODEL_SKILL = os.path.join(ROOT, "skills", "linked-archi-model")
MODEL = os.path.join(VIEW_SKILL, "assets", "examples", "acme-shop.trig")
SPEC = os.path.join(MODEL_SKILL, "assets", "examples", "order-events.yaml")
NS = "https://example.org/acme/shop/"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
AM3 = "https://meta.linked.archi/archimate3/onto#"
DRAFTER = "https://example.org/acme/agents/model-drafter"
ADR = "https://example.org/acme/decisions/ADR-7"
NOTES = "https://example.org/acme/notes/2026-12-09-order-review.md"
TRANSCRIPT = "https://example.org/acme/recordings/2026-12-09-order-review.txt"
RECORDING = "https://example.org/acme/recordings/2026-12-09-order-review.mp4"
# The notes of a review, with what a quote meets in Markdown: a line ending inside it, emphasis, and a
# sentence said twice.
NOTES_TEXT = ["# Review of the order flow, 2026-12-09",
              "",
              "- The web shop keeps its own copy of each order.",
              "- We decided to publish **order changes** as events,",
              "  once for each change.",
              "- Payments reads the order events.",
              "- The web shop keeps its own copy of each order."]
# The modules both skills run, each skill with its own copy: the same file in both.
SHARED = ("bootstrap.py", "rdf.py", "forms.py", "writer.py", "lagramgit.py", "provenance.py", "names.py", "sources.py",
          "findings.py", "elements.py")

ORDER_EVENTS = {
    "source": ADR,
    "elements": [
        {"name": "Order events", "type": "ApplicationComponent",
         "definition": "Publishes each change of an order once."},
        {"name": "Publish order changes", "type": "Function"},
    ],
    "relationships": [
        {"type": "Assignment", "from": "Order events", "to": "Publish order changes"},
        {"type": "ReadAccess", "from": "Publish order changes", "to": "Order"},
        {"type": "Flow", "from": "Web shop", "to": "Order events"},
    ],
}


def la_gram_git_installed():
    """la-gram-git when it is there without downloading: $LA_GRAM_GIT or PATH."""
    if os.environ.get("LA_GRAM_GIT") or shutil.which("la-gram-git"):
        command, how = lagramgit.resolve()
        return command if how != "npx" else None
    return None


def rows(store, query):
    result = store.query("PREFIX arch: <%s> PREFIX skos: <%s> PREFIX rdf: <%s> PREFIX prov: <%s> PREFIX am4: <%s> "
                         "PREFIX dcterms: <%s> PREFIX schema: <%s> PREFIX vann: <%s> %s"
                         % (ARCH, SKOS, RDF, PROV, AM4, DCT, SCHEMA, VANN, query), use_default_graph_as_union=True)
    names = [v.value for v in result.variables]
    return [{n: (None if s[n] is None else s[n].value) for n in names} for s in result]


def ask(store, query):
    return bool(store.query("PREFIX arch: <%s> PREFIX rdf: <%s> PREFIX dcterms: <%s> %s" % (ARCH, RDF, DCT, query),
                            use_default_graph_as_union=True))


def read(path):
    store = ox.Store()
    with open(path, "rb") as f:
        store.extend(ox.parse(f.read(), format=ox.RdfFormat.TRIG if path.endswith(".trig") else ox.RdfFormat.TURTLE))
    return store


class Work(unittest.TestCase):
    """A temporary copy of the example model, and quiet runs of the commands."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="la-model-test-")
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

    def run_add(self, spec, model=None, **kwargs):
        kwargs.setdefault("fix", False)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = add_content(model or self.model, spec, self.outdir, **kwargs)
        return code, out.getvalue()

    def run_new(self, path, name="Acme depot", **kwargs):
        kwargs.setdefault("fix", False)
        kwargs.setdefault("namespace", "https://example.org/acme/depot/")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = new_model(path, name, self.outdir, **kwargs)
        return code, out.getvalue()

    def extend_model(self, statements):
        """Add (subject, predicate, object) statements to the model's copy, in its semantic graph."""
        store = read(self.model)
        store.extend(ox.Quad(nn(s), nn(p), nn(o) if isinstance(o, str) else o, nn(NS + "graph/semantic"))
                     for s, p, o in statements)
        with open(self.model, "wb") as f:
            ox.serialize(store, f, format=ox.RdfFormat.TRIG)

    def element(self, label, store=None):
        found = rows(store or read(self.model), f'SELECT ?e WHERE {{ ?e skos:prefLabel "{label}"@en }}')
        self.assertEqual(len(found), 1, label)
        return found[0]["e"]

    @staticmethod
    def problems(out):
        return out.split("\nproblems:\n", 1)[1] if "\nproblems:\n" in out else ""

    @staticmethod
    def warnings(out):
        return out.split("\nwarnings:\n", 1)[1].split("\nproblems:\n", 1)[0]


class SharedRuntime(unittest.TestCase):
    def test_the_shared_modules_are_the_same_file_in_both_skills(self):
        # Each skill installs and runs alone, so each has its own copy; a fix to one is a fix to both.
        view = os.path.join(VIEW_SKILL, "scripts", "linked_archi_view")
        model = os.path.join(MODEL_SKILL, "scripts", "linked_archi_model")
        for name in SHARED:
            self.assertTrue(filecmp.cmp(os.path.join(view, name), os.path.join(model, name), shallow=False),
                            f"{name} differs between the skills: make the change in both")
        for table in ("relationship-forms.json", "element-types.json"):
            self.assertTrue(filecmp.cmp(os.path.join(VIEW_SKILL, "assets", table),
                                        os.path.join(MODEL_SKILL, "assets", table), shallow=False),
                            f"{table} differs between the skills: run make forms")

    def test_each_skill_names_itself(self):
        self.assertEqual((linked_archi_view.SKILL, linked_archi_view.COMMAND), ("linked-archi-view", "la-view"))
        self.assertEqual((linked_archi_model.SKILL, linked_archi_model.COMMAND), ("linked-archi-model", "la-model"))
        self.assertEqual(view_provenance.NAME, "linked-archi-view")
        self.assertEqual(provenance.NAME, "linked-archi-model")
        # One release of the package, a software agent for each skill in it.
        self.assertTrue(provenance.AGENT.endswith(f"/releases/tag/v{linked_archi_model.__version__}#linked-archi-model"))
        self.assertNotEqual(view_provenance.AGENT, provenance.AGENT)


class ElementTypeTable(unittest.TestCase):
    def test_lists_the_element_types_of_the_bundled_metamodels(self):
        table = ElementTypes()
        am4 = "https://meta.linked.archi/archimate4/metamodel#ArchiMate4"
        # With its band in ArchiMate 4's diagrams, counted from the top: Application Domain is the fourth.
        self.assertEqual(table.types[AM4 + "ApplicationComponent"], {"label": "Application Component",
                                                                     "bands": {am4: 3}})
        self.assertEqual([name for _, name in table.metamodels[am4]["bands"]],
                         ["Motivation Domain", "Strategy Domain", "Business Domain", "Application Domain",
                          "Technology Domain", "Implementation and Migration Domain"])
        # Behaviour is of no one domain in ArchiMate 4, nor a grouping; the metamodels without bands give none.
        self.assertNotIn("bands", table.types[AM4 + "Process"])
        self.assertNotIn("bands", table.types[AM4 + "Grouping"])
        self.assertNotIn("bands", table.metamodels["https://meta.linked.archi/basic/metamodel#Basic"])
        self.assertIn(ARCH + "Stakeholder", table.types)
        self.assertNotIn(AM4 + "ActiveStructureElement", table.types)  # abstract
        self.assertNotIn(AM4 + "Serving", table.types)  # a relationship
        self.assertEqual(table.metamodels["https://meta.linked.archi/archimate4/metamodel#ArchiMate4"]["namespaces"],
                         [AM4])
        # Basic names its ontology without the `#` its classes have.
        self.assertEqual(table.metamodels["https://meta.linked.archi/basic/metamodel#Basic"]["namespaces"],
                         ["https://meta.linked.archi/basic#"])

    def test_notice_states_the_element_tables_license(self):
        # NOTICE says the tables derive from CC BY 4.0 ontologies. A rebuild that takes types from a
        # namespace under another license must change NOTICE too.
        with open(os.path.join(MODEL_SKILL, "assets", "element-types.json")) as f:
            data = json.load(f)
        with open(os.path.join(ROOT, "NOTICE")) as f:
            notice = f.read()
        self.assertIn("CC-BY-4.0", notice)
        self.assertIn("skills/linked-archi-model/assets/element-types.json", notice)
        for ns, lic in data["namespaces"].items():
            self.assertRegex(lic or "", r"^https?://creativecommons\.org/licenses/by/4\.0/$", ns)
        ns_of = {c.rsplit("#", 1)[0] + "#" if "#" in c else c.rsplit("/", 1)[0] + "/" for c in data["types"]}
        self.assertLessEqual(ns_of, set(data["namespaces"]))


class ElementTypesOfAModel(Work):
    def resolve(self, ref):
        model = ModelFile(self.model)
        return resolve(model, ElementTypes(), Contents(model), ref)

    def test_takes_a_type_by_name_label_or_iri(self):
        for ref in ("ApplicationComponent", "Application Component", "application component",
                    "am4:ApplicationComponent", "<" + AM4 + "ApplicationComponent>"):
            self.assertEqual(self.resolve(ref), (AM4 + "ApplicationComponent", None, None), ref)

    def test_prefers_the_metamodel_s_type_to_core_s(self):
        self.assertEqual(self.resolve("Stakeholder")[0], AM4 + "Stakeholder")
        self.assertEqual(self.resolve("arch:Stakeholder")[0], ARCH + "Stakeholder")

    def test_refuses_a_type_no_metamodel_of_the_model_has(self):
        iri, why, _ = self.resolve("NoSuchThing")
        self.assertIsNone(iri)
        self.assertIn("no element type 'NoSuchThing' in ArchiMate 4.0", why)
        self.assertIn("is no element type", self.resolve("am4:NoSuchThing")[1])
        self.assertIn("did you mean ApplicationComponent", self.resolve("ApplicationComponnt")[1])
        self.assertIn("is no element type", self.resolve("am4:ActiveStructureElement")[1])  # abstract

    def test_refuses_a_type_of_a_metamodel_the_model_does_not_conform_to(self):
        self.assertIn("one of ArchiMate 3.2 Metamodel, which the model does not conform to", self.resolve("Contract")[1])
        self.assertIn("is a type of ArchiMate 3.2 Metamodel", self.resolve(f"<{AM3}ApplicationComponent>")[1])

    def test_takes_a_specialization_the_model_declares(self):
        self.extend_model([(NS + "Microservice", RDFS + "subClassOf", AM4 + "ApplicationComponent"),
                           (NS + "Microservice", SKOS + "prefLabel", ox.Literal("Microservice", language="en"))])
        self.assertEqual(self.resolve("Microservice")[0], NS + "Microservice")

    def test_takes_a_type_of_a_metamodel_la_gram_does_not_bundle_by_iri_unchecked(self):
        self.extend_model([(NS + "model", ARCH + "modelConformsToMetamodel", "https://example.org/c4/metamodel#C4")])
        iri, why, warning = self.resolve("<https://example.org/c4/onto#Container>")
        self.assertEqual((iri, why), ("https://example.org/c4/onto#Container", None))
        self.assertIn("is not checked", warning)


class AddContent(Work):
    def test_dry_run_leaves_the_model_alone(self):
        with open(self.model, "rb") as f:
            before = f.read()
        code, out = self.run_add(self.spec(ORDER_EVENTS))
        self.assertEqual(code, 0, out)
        with open(self.model, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertIn("dry run: the model is unchanged", out)
        self.assertTrue(os.path.exists(os.path.join(self.outdir, "acme-shop.new.trig")))
        self.assertTrue(os.path.exists(os.path.join(self.outdir, "add-model-report.txt")))

    def test_writes_elements_and_relationships_as_la_gram_does(self):
        code, out = self.run_add(self.spec(ORDER_EVENTS), write=True)
        self.assertEqual(code, 0, out)
        self.assertIn("unexpected removals 0; unexpected additions 0; missing 0", out)
        store = read(self.model)
        events = self.element("Order events", store)
        self.assertRegex(events, "^" + re.escape(NS) + "element/" + UUID + "$")
        self.assertEqual(rows(store, f"""SELECT ?t ?m ?d ?s ?src WHERE {{ <{events}> a ?t ; arch:inModel ?m ;
            skos:definition ?d ; arch:approvalState ?s ; prov:wasDerivedFrom ?src }}"""),
                         [{"t": AM4 + "ApplicationComponent", "m": NS + "model",
                           "d": "Publishes each change of an order once.", "s": ARCH + "Proposed", "src": ADR}])
        function = self.element("Publish order changes", store)
        rel = rows(store, f"""SELECT ?r ?s WHERE {{ ?r a am4:Assignment ; arch:source <{events}> ;
            arch:target <{function}> ; arch:inModel <{NS}model> ; arch:approvalState ?s ;
            prov:wasDerivedFrom <{ADR}> }}""")
        self.assertEqual(len(rel), 1)
        r = rel[0]["r"]
        self.assertRegex(r, "^" + re.escape(NS) + "relationship/" + UUID + "$")
        self.assertEqual(rel[0]["s"], ARCH + "Proposed")
        # Both forms, as la-gram writes a relationship: the plain triple, the pointer to it, rdf:reifies.
        with open(os.path.join(MODEL_SKILL, "assets", "relationship-forms.json"), encoding="utf-8") as f:
            assignment = json.load(f)["classes"][AM4 + "Assignment"]
        plain, pointer = assignment["unqualified"], assignment["qualified"]
        self.assertTrue(ask(store, f"ASK {{ <{events}> <{plain}> <{function}> ; <{pointer}> <{r}> . "
                                   f"<{r}> rdf:reifies <<( <{events}> <{plain}> <{function}> )>> }}"))
        self.assertEqual(len(rows(store, "SELECT ?x WHERE { ?x arch:approvalState arch:Proposed }")), 5)

    def test_records_the_edit_and_attributes_what_it_adds(self):
        code, out = self.run_add(self.spec(ORDER_EVENTS), write=True, agent=DRAFTER)
        self.assertEqual(code, 0, out)
        store = read(self.model)
        run = rows(store, "SELECT DISTINCT ?a WHERE { ?a a prov:Activity }")
        self.assertEqual(len(run), 1)
        agents = {r["g"] for r in rows(store, f"SELECT ?g WHERE {{ <{run[0]['a']}> prov:wasAssociatedWith ?g }}")}
        self.assertEqual(agents, {DRAFTER, provenance.AGENT})
        self.assertEqual(rows(store, f"SELECT ?n WHERE {{ <{provenance.AGENT}> schema:name ?n }}"),
                         [{"n": "linked-archi-model"}])
        attributed = {r["x"] for r in rows(store, f"SELECT ?x WHERE {{ ?x prov:wasAttributedTo <{DRAFTER}> }}")}
        self.assertEqual(len(attributed), 5)  # what it adds, not the Web shop a relationship starts at
        self.assertNotIn(self.element("Web shop", store), attributed)
        self.assertIn(f"recorded as an edit by <{DRAFTER}> with linked-archi-model", out)

    def test_refuses_a_second_element_of_a_type_and_name(self):
        spec = {"elements": [{"name": "web shop", "type": "ApplicationComponent"}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        self.assertIn("the model has an Application Component named 'Web shop'", self.problems(out))
        spec["elements"][0]["duplicate"] = True
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 0, out)

    def test_refuses_two_alike_in_the_spec(self):
        spec = {"elements": [{"name": "Order events", "type": "ApplicationComponent"},
                             {"name": "Order Events", "type": "Application Component"}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        self.assertIn("element 1 of the spec is an Application Component of that name too", self.problems(out))

    def test_warns_of_a_name_the_model_has_for_another_type(self):
        code, out = self.run_add(self.spec({"source": ADR, "elements": [{"name": "Order", "type": "BusinessObject"}]}))
        self.assertEqual(code, 0, out)
        self.assertIn("the model has an element of that name already, a Data Object", self.warnings(out))

    def test_refuses_a_second_relationship_between_the_same_elements(self):
        spec = {"relationships": [{"type": "Flow", "from": "Web shop", "to": "Payments"}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        self.assertIn("the model has this Flow already", self.problems(out))
        spec["relationships"][0]["duplicate"] = True
        self.assertEqual(self.run_add(self.spec(spec))[0], 0)

    def test_an_association_the_other_way_round_is_the_one_the_model_has(self):
        # ArchiMate's association has no direction (arch:undirected in its metamodel); a flow has one.
        spec = {"source": ADR, "relationships": [{"type": "Association", "from": "Web shop", "to": "Payments"}]}
        code, out = self.run_add(self.spec(spec), write=True)
        self.assertEqual(code, 0, out)
        spec["relationships"][0].update({"from": "Payments", "to": "Web shop"})
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        self.assertIn("the model has this Association already", self.problems(out))
        both = {"source": ADR, "relationships": [{"type": "Association", "from": "Order", "to": "Payments"},
                                                 {"type": "Association", "from": "Payments", "to": "Order"}]}
        code, out = self.run_add(self.spec(both))
        self.assertEqual(code, 1, out)
        self.assertIn("relationship 1 of the spec is the same", self.problems(out))
        flow = {"source": ADR, "relationships": [{"type": "Flow", "from": "Payments", "to": "Web shop"}]}
        self.assertEqual(self.run_add(self.spec(flow))[0], 0)

    def test_refuses_a_relationship_type_of_a_metamodel_the_model_does_not_conform_to(self):
        # la-gram-git check passes it: no shape of the model's metamodels names the class.
        serving = "https://meta.linked.archi/archimate3/onto#Serving"
        spec = {"source": ADR, "relationships": [{"type": f"<{serving}>", "from": "Payments", "to": "Web shop"}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        self.assertIn("is a relationship type of ArchiMate 3.2 Metamodel, which the model does not conform to",
                      self.problems(out))
        spec["relationships"][0]["type"] = "Serving"  # by name: ArchiMate 4's, which the model conforms to
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 0, out)
        self.assertIn("+ Serving: Payments → Web shop", out)

    def test_finds_an_end_by_name_or_iri_and_says_when_it_cannot(self):
        web_shop = self.element("Web shop")
        spec = {"source": ADR, "relationships": [{"type": "Serving", "from": "Card payment", "to": f"<{web_shop}>",
                                                  "duplicate": True},
                                                 {"type": "Serving", "from": "Card paymnt", "to": "Web shop"},
                                                 {"type": "Serving", "from": "Card payment"}]}
        code, out = self.run_add(self.spec(spec))
        problems = self.problems(out)
        self.assertNotIn("relationship 1", problems)
        self.assertIn("relationship 2 (Card paymnt → Web shop): from: no element named 'Card paymnt'; did you mean "
                      "'Card payment'", problems)
        self.assertIn("relationship 3 (Card payment → ?): to: an element's key, name or IRI is required", problems)

    def test_names_what_comes_from_no_source(self):
        spec = {"elements": [{"name": "Order events", "type": "ApplicationComponent", "source": ADR},
                             {"name": "Publish order changes", "type": "Function"}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 0, out)
        self.assertIn("1 added without a source (prov:wasDerivedFrom): element 2 (Publish order changes)",
                      self.warnings(out))

    def test_takes_a_source_by_iri_or_by_the_name_of_a_concept_of_the_model(self):
        recording = "https://example.org/acme/recordings/2026-12-01-review.mp4#t=754,812"
        spec = {"elements": [{"name": "Order events", "type": "ApplicationComponent",
                              "source": [recording, "Online ordering"]}]}
        code, out = self.run_add(self.spec(spec), write=True)
        self.assertEqual(code, 0, out)
        store = read(self.model)
        sources = {r["s"] for r in rows(store, f"SELECT ?s WHERE {{ <{self.element('Order events', store)}> "
                                               f"prov:wasDerivedFrom ?s }}")}
        self.assertEqual(sources, {recording, self.element("Online ordering", store)})
        code, out = self.run_add(self.spec({"elements": [{"name": "X", "type": "Node", "source": "Nothing so named"}]}))
        self.assertIn("source: 'Nothing so named' is no IRI, no document of sources:, and no concept of the model is "
                      "named so", self.problems(out))

    def test_files_an_element_in_a_folder_of_the_model(self):
        spec = {"source": ADR, "elements": [{"name": "Order events", "type": "ApplicationComponent",
                                             "folder": "Data flows"}]}
        code, out = self.run_add(self.spec(spec), write=True)
        self.assertEqual(code, 0, out)
        self.assertIn("+ Application Component 'Order events'", out)
        self.assertIn(", in Data flows\n", out)  # by its name, which la-gram writes as schema:name
        store = read(self.model)
        folder = rows(store, 'SELECT ?f WHERE { ?f a arch:Folder ; schema:name "Data flows"@en }')[0]["f"]
        self.assertTrue(ask(store, f"ASK {{ <{self.element('Order events', store)}> dcterms:isPartOf <{folder}> }}"))
        spec["elements"][0].update(name="Order history", folder="Nowhere")
        code, out = self.run_add(self.spec(spec))
        self.assertIn("folder 'Nowhere' is no folder of the model (it has: 'Data flows')", self.problems(out))

    def test_refuses_what_it_does_not_read(self):
        code, out = self.run_add(self.spec({"elements": [{"name": "X", "type": "Node", "colour": "red"}],
                                            "element": []}))
        problems = self.problems(out)
        self.assertIn("unknown key 'element': a spec has elements, lang, relationships, source, sources", problems)
        self.assertIn("element 1: unknown key 'colour'", problems)
        code, out = self.run_add(self.spec({}))
        self.assertIn("the spec adds nothing", self.problems(out))

    def test_reads_the_yaml_example_spec(self):
        code, out = self.run_add(SPEC)
        self.assertEqual(code, 0, out)
        self.assertIn("elements to add: 2  relationships to add: 3", out)
        self.assertNotIn("without a source", out)


class Sources(Work):
    """What a change comes from: a document, a part of it, a recording's time, by RFC 5147 and Media Fragments."""

    def write(self, name, lines, ending="\n", bom=False):
        with open(os.path.join(self.dir, name), "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
            f.write(ending.join(lines) + ending)
        return name

    def setUp(self):
        super().setUp()
        # Windows line endings and a byte order mark, which RFC 5147 does not count.
        self.notes = {"iri": NOTES, "file": self.write("notes.md", NOTES_TEXT, "\r\n", bom=True)}
        self.transcript = {"iri": TRANSCRIPT, "file": self.write("transcript.txt", [
            "00:12:34 Ana: Orbit will be retired by the end of next year.",
            "00:13:01 Ben: Then the order events move to the new broker."])}

    def part(self, **ref):
        return selection(ref, self.dir, {"notes": Document(NOTES, os.path.join(self.dir, "notes.md"))})

    def refused(self, **ref):
        with self.assertRaises(ModelError) as e:
            self.part(**ref)
        return str(e.exception)

    def test_names_lines_and_characters_as_rfc_5147_counts_them(self):
        self.assertEqual(self.part(document="notes", lines=[3, 4]), NOTES + "#line=2,4")
        self.assertEqual(self.part(document="notes", lines=7), NOTES + "#line=6,7")
        self.assertEqual(self.part(**self.transcript, chars=[9, 12]), TRANSCRIPT + "#char=9,12")
        with open(os.path.join(self.dir, "transcript.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read()[9:12], "Ana")
        self.assertIn("notes.md has 7 lines", self.refused(document="notes", lines=[7, 8]))
        self.assertIn("transcript.txt has 121 characters", self.refused(**self.transcript, chars=[100, 200]))
        self.assertIn("RFC 7763 defines line= alone", self.refused(document="notes", chars=[0, 10]))
        self.assertIn("lines count from 1", self.refused(document="notes", lines=[0, 2]))

    def test_names_a_quote_by_the_lines_it_is_on(self):
        # Across a line ending, and without the emphasis of the Markdown.
        self.assertEqual(self.part(document="notes", quote="We decided to publish order changes as events, "
                                                           "once for each change."), NOTES + "#line=3,5")
        # Said twice: the lines tell which.
        twice = "the web shop keeps its own copy of each order"
        self.assertIn("the quote is in notes.md 2 times (line 3, line 7): give lines too, or quote more",
                      self.refused(document="notes", quote=twice))
        self.assertEqual(self.part(document="notes", quote=twice, lines=[6, 7]), NOTES + "#line=6,7")
        self.assertIn("the quote is not in notes.md; the closest line is 6: '- Payments reads the order events.'",
                      self.refused(document="notes", quote="Payments writes the order events"))
        self.assertIn("a quote is found in the document's file", self.refused(iri=NOTES, quote="Orbit"))

    def test_names_the_time_of_a_recording_as_media_fragments_does(self):
        self.assertEqual(self.part(iri=RECORDING, time=[754, 781.5]), RECORDING + "#t=754,781.5")
        self.assertEqual(self.part(iri=RECORDING, time=["12:34", "00:13:01"]), RECORDING + "#t=754,781")
        self.assertEqual(self.part(iri=RECORDING, time="1:02:03"), RECORDING + "#t=3723")  # from then on
        self.assertIn("minutes and seconds go up to 59", self.refused(iri=RECORDING, time=["12:75", "13:00"]))
        self.assertIn("the end after the start", self.refused(iri=RECORDING, time=[781, 754]))

    def test_refuses_what_a_source_cannot_be(self):
        self.assertIn("has a fragment already", self.refused(iri=RECORDING + "#t=1,2", time=[3, 4]))
        self.assertIn("one of lines, chars, quote, time, not lines and chars",
                      self.refused(document="notes", lines=1, chars=[0, 1]))
        self.assertIn("give document, or iri and file, not both", self.refused(document="notes", iri=NOTES))
        self.assertIn("document 'minutes' is not one of sources: (notes)", self.refused(document="minutes"))
        self.assertIn("unknown key 'page'", self.refused(iri=NOTES, page=3))
        self.assertIn("file gone.md is not there", self.refused(iri=NOTES, file="gone.md", lines=1))

    def test_writes_each_entry_s_sources_and_lists_them(self):
        spec = {"sources": {"review": self.notes},
                "source": {"document": "review", "quote": "We decided to publish order changes as events,"},
                "elements": [{"name": "Order events", "type": "ApplicationComponent"},
                             {"name": "Publish order changes", "type": "Function",
                              "source": [{"document": "review", "lines": [4, 5]}, "review", ADR]}]}
        code, out = self.run_add(self.spec(spec), write=True)
        self.assertEqual(code, 0, out)
        store = read(self.model)

        def derived(label):
            return {r["s"] for r in rows(store, f"SELECT ?s WHERE {{ <{self.element(label, store)}> "
                                                f"prov:wasDerivedFrom ?s }}")}
        self.assertEqual(derived("Order events"), {NOTES + "#line=3,4"})
        self.assertEqual(derived("Publish order changes"), {NOTES + "#line=3,5", NOTES, ADR})
        self.assertRegex(out, r"\+ Application Component 'Order events' \S+; from 1\n")
        self.assertRegex(out, r"\+ Function 'Publish order changes' \S+; from 2, 3, 4\n")
        self.assertIn(f"derived from (prov:wasDerivedFrom):\n  1. <{NOTES}#line=3,4>\n  2. <{NOTES}#line=3,5>\n"
                      f"  3. <{NOTES}>\n  4. <{ADR}>\n", out)
        # One source for everything: listed once.
        code, out = self.run_add(self.spec({"source": ADR, "elements": [{"name": "Orbit", "type": "Node"}]}))
        self.assertIn(f"derived from (prov:wasDerivedFrom), for everything added:\n  <{ADR}>\n", out)

    def test_says_once_what_is_wrong_with_the_change_s_source(self):
        spec = {"sources": {"review": {"iri": NOTES, "file": "minutes.md"}}, "source": {"document": "review"},
                "elements": [{"name": "Orbit", "type": "Node"}, {"name": "Broker", "type": "Node"}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        problems = self.problems(out)
        self.assertIn("  - sources: review: file minutes.md is not there", problems)
        self.assertEqual(problems.count("document 'review' is not one of sources:"), 1, problems)
        self.assertIn("  - source: document 'review' is not one of sources: (the spec has none)", problems)


class NewModel(Work):
    def test_starts_a_model_as_la_gram_does(self):
        path = os.path.join(self.dir, "depot.trig")
        code, out = self.run_new(path, agent=DRAFTER)
        self.assertEqual(code, 0, out)
        store = read(path)
        ns = "https://example.org/acme/depot/"
        self.assertEqual(rows(store, f"""SELECT ?l ?p ?u ?mm WHERE {{ <{ns}model> a arch:Model ; skos:prefLabel ?l ;
            vann:preferredNamespacePrefix ?p ; vann:preferredNamespaceUri ?u ; arch:modelConformsToMetamodel ?mm ;
            dcterms:created ?c }}"""), [{"l": "Acme depot", "p": "m", "u": ns,
                                         "mm": "https://meta.linked.archi/archimate4/metamodel#ArchiMate4"}])
        views = rows(store, f'SELECT ?v WHERE {{ ?v a arch:View, arch:Diagram ; arch:inModel <{ns}model> ; '
                            f'skos:prefLabel "Default View"@en }}')
        self.assertEqual(len(views), 1)
        self.assertRegex(views[0]["v"], "^" + re.escape(ns) + "view/" + UUID + "$")
        attributed = {r["x"] for r in rows(store, f"SELECT ?x WHERE {{ ?x prov:wasAttributedTo <{DRAFTER}> }}")}
        self.assertEqual(attributed, {ns + "model", views[0]["v"]})
        self.assertEqual(ModelFile(path).namespace, ns)

    def test_never_writes_over_a_file(self):
        from linked_archi_model.rdf import ModelError
        with self.assertRaises(ModelError):
            self.run_new(self.model)

    def test_mints_a_namespace_as_la_gram_does(self):
        path = os.path.join(self.dir, "depot.trig")
        code, out = self.run_new(path, namespace=None, metamodels=["ArchiMate 3.2"])
        self.assertEqual(code, 0, out)
        self.assertRegex(ModelFile(path).namespace, r"^https://example\.org/archimate/" + UUID + "/$")
        self.assertEqual(ModelFile(path).metamodels, ["https://meta.linked.archi/archimate3/metamodel#ArchiMate3.2"])

    def test_refuses_what_it_cannot_write(self):
        from linked_archi_model.rdf import ModelError
        with self.assertRaises(ModelError):
            self.run_new(os.path.join(self.dir, "a.trig"), prefix="1m")
        code, out = self.run_new(os.path.join(self.dir, "b.trig"), metamodels=["ArchiMate 5"])
        self.assertEqual(code, 1)
        self.assertIn("no metamodel 'ArchiMate 5' among those la-gram bundles", out)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "b.trig")))

    def test_adds_to_a_new_model_and_says_la_gram_will_lay_it_out(self):
        path = os.path.join(self.dir, "depot.trig")
        self.assertEqual(self.run_new(path)[0], 0)
        code, out = self.run_add(self.spec({"source": ADR, "elements": [{"name": "Sorting hall", "type": "Facility"}]}),
                                 model=path, write=True)
        self.assertEqual(code, 0, out)
        self.assertIn("the model has no drawing: la-gram, when it opens it, places every element in a grid on its "
                      "first diagram, with the relationships between them", self.warnings(out))


class Inventory(Work):
    def run_inventory(self, find=None):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = inventory(ModelFile(self.model), find=find)
        return code, out.getvalue()

    def test_lists_what_the_model_holds(self):
        code, out = self.run_inventory()
        self.assertEqual(code, 0)
        self.assertIn("conforms to ArchiMate 4.0 Metamodel", out)
        self.assertIn("elements: 12", out)
        self.assertRegex(out, r"Web shop\s+Application Component\s+")
        self.assertIn("relationships: 14", out)
        self.assertRegex(out, r"Flow\s+Web shop\s+Payments")
        self.assertRegex(out, r"folders: 1\n.*\n\s+Data flows\s+1")

    def test_finds_what_a_name_could_mean(self):
        code, out = self.run_inventory("paymnts")
        self.assertIn("Payments", out)
        self.assertNotIn("Warehouse  ", out.split("relationships:")[0])
        code, out = self.run_inventory("shop")
        self.assertIn("elements: 1", out)
        code, out = self.run_inventory("zeppelin")
        self.assertIn("nothing named like 'zeppelin'", out)


class Types(Work):
    def test_lists_the_types_a_spec_may_name_as_it_names_them(self):
        from linked_archi_model.elements import ElementTypes, resolve
        from linked_archi_model.forms import Forms, resolve_type
        from linked_archi_model.names import Contents
        from linked_archi_model.typelist import run
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = run(ModelFile(self.model), as_json=True)
        self.assertEqual(code, 0)
        found = json.loads(out.getvalue())
        elements = {e["type"]: e for e in found["elements"]}
        self.assertEqual((elements["ApplicationComponent"]["band"], elements["ApplicationComponent"]["metamodel"]),
                         ("Application Domain", "ArchiMate 4.0 Metamodel"))
        self.assertNotIn("ApplicationService", elements)  # ArchiMate 3.2's: the model conforms to 4.0
        relationships = [r["type"] for r in found["relationships"]]
        self.assertIn("Serving", relationships)
        self.assertIn("arch:Association", relationships)  # core's, as ArchiMate's is Association
        # Each means its own type when a spec names it so.
        model, table, forms = ModelFile(self.model), ElementTypes(), Forms()
        contents = Contents(model)
        for e in found["elements"]:
            self.assertEqual(resolve(model, table, contents, e["type"])[0], e["iri"], e["type"])
        for r in found["relationships"]:
            self.assertEqual(resolve_type(model, forms, r["type"])[0], r["iri"], r["type"])


class Resolve(Work):
    def run_resolve(self, names=(), type_=None, path=None, as_json=False, limit=5):
        from linked_archi_model.resolve import run
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = run(ModelFile(self.model), names, type_, path, as_json=as_json, limit=limit)
        return code, out.getvalue()

    def looked_up(self, *names, type_=None, path=None):
        code, out = self.run_resolve(names, type_, path, as_json=True)
        self.assertEqual(code, 0, out)
        return {r["name"]: r for r in json.loads(out)["names"]}

    def test_says_what_each_name_could_mean(self):
        found = self.looked_up("web-shop", "Ordr", "Order service")
        self.assertEqual(found["web-shop"]["status"], "one")
        best = found["web-shop"]["matches"][0]
        self.assertEqual((best["name"], best["match"], best["type"]), ("Web shop", "name", "Application Component"))
        # What tells it apart from another of the name: its relationships and the views it is drawn in.
        self.assertEqual(best["relationships"]["count"], 5)
        self.assertIn({"type": "WriteAccess", "direction": "out", "other": "Order",
                       "other_iri": self.element("Order")}, best["relationships"]["listed"])
        self.assertEqual(best["views"], ["Service realization"])
        self.assertEqual(found["Ordr"]["status"], "close")
        self.assertEqual([(m["name"], m["match"]) for m in found["Ordr"]["matches"]][0], ("Order", "close"))
        self.assertEqual((found["Order service"]["status"], found["Order service"]["matches"]), ("none", []))

    def test_with_a_type_offers_a_name_with_a_word_more_or_less(self):
        # "Stock figures" is not close enough to "Stock" letter by letter; of the type asked for, it has its word.
        self.assertEqual(self.looked_up("Stock figures")["Stock figures"]["status"], "none")
        found = self.looked_up("Stock figures", type_="DataObject")["Stock figures"]
        self.assertEqual((found["status"], [(m["name"], m["match"]) for m in found["matches"]]),
                         ("close", [("Stock", "close")]))
        self.assertEqual(self.looked_up("Stock figures", type_="ApplicationComponent")["Stock figures"]["status"],
                         "none")

    def test_reads_a_name_without_its_article(self):
        # A text names things with an article, a model does not: "the payments" is Payments' own name.
        found = self.looked_up("the payments")["the payments"]
        self.assertEqual((found["status"], found["matches"][0]["name"], found["matches"][0]["match"]),
                         ("one", "Payments", "name"))
        # Of the type asked for, "the card" has a word of "Card payment", as "card" has.
        for name in ("card", "the card"):
            found = self.looked_up(name, type_="Service")[name]
            self.assertEqual([(m["name"], m["match"]) for m in found["matches"]], [("Card payment", "close")], name)

    def test_with_a_type_weighs_the_word_that_tells_a_name_apart(self):
        statements = []
        for n, name in enumerate(("Customer accounts", "Stock service")):
            iri = NS + f"element/word-{n}"
            statements += [(iri, RDF + "type", AM4 + "ApplicationComponent"),
                           (iri, SKOS + "prefLabel", ox.Literal(name, language="en")), (iri, ARCH + "inModel", NS + "model")]
        self.extend_model(statements)
        # "The account service" is Customer accounts by its word "account", plural or not; "service" says what kind
        # of thing it is, as the type does, and Stock service shares no more than that.
        found = self.looked_up("the account service", type_="ApplicationComponent")["the account service"]
        self.assertEqual([(m["name"], m["match"]) for m in found["matches"]][:2],
                         [("Customer accounts", "close"), ("Stock service", "close")])
        # Without a type, a word alone offers nothing: "service" would offer every service.
        self.assertNotIn("Customer accounts", [m["name"] for m in self.looked_up("account service")["account service"]
                                               ["matches"]])

    def test_puts_an_element_of_another_type_after_those_of_the_type(self):
        found = self.looked_up("Payment", type_="ApplicationComponent")["Payment"]
        # The Data Object of that very name comes after the close name of the type asked for.
        self.assertEqual([(m["name"], m["match"], m["type_agrees"]) for m in found["matches"][:2]],
                         [("Payments", "close", True), ("Payment", "name", False)])
        self.assertEqual(found["status"], "close")
        self.assertEqual(found["type_iri"], AM4 + "ApplicationComponent")

    def test_finds_an_element_by_another_name_and_two_of_one_name(self):
        shop, other = self.element("Web shop"), NS + "element/another-order"
        self.extend_model([(shop, SKOS + "altLabel", ox.Literal("Storefront", language="en")),
                           (other, RDF + "type", AM4 + "BusinessObject"),
                           (other, SKOS + "prefLabel", ox.Literal("Order", language="en")),
                           (other, ARCH + "inModel", NS + "model")])
        found = self.looked_up("storefront", "Order")
        self.assertEqual(found["storefront"]["status"], "one")
        self.assertEqual(found["storefront"]["matches"][0]["match"], "other name")
        self.assertEqual(found["storefront"]["matches"][0]["other_names"], ["Storefront"])
        self.assertEqual(found["Order"]["status"], "several")
        self.assertEqual({m["type"] for m in found["Order"]["matches"][:2]}, {"Data Object", "Business Object"})
        # A type tells them apart.
        self.assertEqual(self.looked_up("Order", type_="DataObject")["Order"]["status"], "one")

    def test_reads_the_names_of_a_spec(self):
        found = self.looked_up(path=SPEC)
        # Its elements, then the ends of its relationships that it does not add itself.
        self.assertEqual(list(found), ["Order events", "Publish order changes", "Order", "Web shop"])
        self.assertEqual(found["Order events"]["from"], ["element 1"])
        self.assertEqual(found["Order"]["from"], ["relationship 2 to"])
        self.assertEqual((found["Order"]["status"], found["Web shop"]["status"]), ("one", "one"))
        self.assertNotEqual(found["Order events"]["status"], "one")
        view_spec = os.path.join(VIEW_SKILL, "assets", "examples", "order-data-flow.yaml")
        boxes = self.looked_up(path=view_spec)
        self.assertTrue(all(r["status"] == "one" for r in boxes.values()), boxes)
        self.assertTrue(all(r["from"][0].startswith("box ") for r in boxes.values()))

    def test_refuses_a_type_it_cannot_take(self):
        code, out = self.run_resolve(["Shop"], type_="Gadget")
        self.assertEqual(code, 1, out)
        self.assertIn("problems:\n  - 'Shop': no element type 'Gadget'", out)
        code, out = self.run_resolve(["Shop"], type_="Gadget", as_json=True)
        self.assertEqual(code, 1)
        self.assertIn("no element type 'Gadget'", json.loads(out)["names"][0]["problem"])

    def test_counts_what_it_does_not_show(self):
        code, out = self.run_resolve(["Payments"], limit=1)
        self.assertEqual(code, 0, out)
        self.assertIn("  1. Payments [Application Component]", out)
        self.assertIn("  … and 3 more (--limit)", out)


class Findings(Work):
    """Each problem and warning with the entries of the spec it is about, and the report as JSON."""

    def report_json(self):
        with open(os.path.join(self.outdir, "add-model-report.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_names_the_entry_of_each_problem(self):
        spec = {"source": ADR, "elements": [{"name": "Order events", "type": "ApplicationComponent"},
                                            {"name": "Sorter", "type": "Gizmo"}],
                "relationships": [{"type": "Flow", "from": "Web shp", "to": "Order events"}]}
        code, out = self.run_add(self.spec(spec))
        self.assertEqual(code, 1, out)
        report = self.report_json()
        self.assertEqual((report["outcome"], report["exit"]), ("refused", 1))
        about = {tuple(p["entries"]): p["message"] for p in report["problems"]}
        self.assertIn("no element type 'Gizmo'", about[("element 2",)])
        self.assertIn("from: no element named 'Web shp'; did you mean 'Web shop'?", about[("relationship 1",)])
        self.assertEqual({p["by"] for p in report["problems"]}, {"la-model add"})

    def test_reports_what_it_adds_as_json(self):
        code, out = self.run_add(self.spec(ORDER_EVENTS), as_json=True)
        self.assertEqual(code, 0, out)
        report = json.loads(out)  # nothing else is printed
        self.assertEqual(report, self.report_json())
        self.assertEqual((report["command"], report["version"], report["outcome"], report["written_to"]),
                         ("la-model add", linked_archi_model.__version__, "dry_run", None))
        self.assertEqual([(e["entry"], e["name"], e["type"], e["type_iri"]) for e in report["elements"]],
                         [("element 1", "Order events", "Application Component", AM4 + "ApplicationComponent"),
                          ("element 2", "Publish order changes", "Function", AM4 + "Function")])
        reads = report["relationships"][1]
        self.assertEqual((reads["entry"], reads["type"], reads["from_name"], reads["to_name"], reads["sources"]),
                         ("relationship 2", "ReadAccess", "Publish order changes", "Order", [ADR]))
        self.assertEqual((reads["from"], reads["to"]), (report["elements"][1]["iri"], self.element("Order")))
        self.assertTrue(report["checked_file"].endswith("acme-shop.new.trig"))
        self.assertEqual([w["entries"] for w in report["warnings"]], [[]])  # written without fix: the whole change
        code, out = self.run_add(self.spec(ORDER_EVENTS), write=True, as_json=True)
        self.assertEqual((json.loads(out)["outcome"], json.loads(out)["written_to"]), ("written", self.model))

    def test_prints_json_also_when_it_cannot_run(self):
        missing = os.path.join(self.dir, "missing.trig")
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["add", missing, self.spec(ORDER_EVENTS), "--outdir", self.outdir, "--json"])
        self.assertEqual(code, 2)
        report = json.loads(out.getvalue())
        self.assertEqual((report["command"], report["exit"]), ("la-model add", 2))
        self.assertIn("missing.trig", report["error"])

    def test_names_the_entry_each_line_of_la_gram_git_is_about(self):
        # Lines as la-gram-git check prints them: a concept by its IRI when it has no name, else by its name.
        events, composed, assigned = NS + "element/new-events", NS + "relationship/new-1", NS + "relationship/new-2"
        concepts = Concepts(Contents(ModelFile(self.model)))
        concepts.add("element 1", iris=[events], names=["Order events"], type_label="Application Component")
        concepts.add("relationship 1", iris=[composed], ends=[self.element("Order"), self.element("Web shop")],
                     predicate=AM4 + "composedOf", type_=AM4 + "Composition")
        concepts.add("relationship 2", iris=[assigned], ends=[self.element("Payment"), events],
                     predicate=AM4 + "assignedTo", type_=AM4 + "Assignment")
        shapes = "https://meta.linked.archi/archimate4/shapes#"
        cases = {
            f"{assigned} (Assignment) · Assignment relationship has an invalid source/target combination per the "
            f"ArchiMate 4.0 specification. ({shapes}AssignmentShape)": ["relationship 2"],
            # On an element the change does not add: the relationship it adds to it that the message names.
            "Payment (Data Object) · Assigned To: DataObject cannot have assignment to anything — the ArchiMate 4.0 "
            f"relationship tables permit none. ({shapes}DataObjectUnqualifiedShape)": ["relationship 2"],
            "Order (Data Object) · Composed Of: DataObject cannot have composition to {$value} — permitted targets: "
            f"DataObject, Grouping, or a junction. ({shapes}DataObjectUnqualifiedShape)": ["relationship 1"],
            "warning: Order events (Application Component) · Application component Order events has no business "
            "actor or role associated with it as its owner. (https://meta.linked.archi/archimate4/principle-shapes"
            "#ApplicationComponentOwnershipShape)": ["element 1"],
            "Customer (Business Actor) · a finding on what the change does not touch": [],
            "3 IRIs outside the layout": [],
        }
        for line, entries in cases.items():
            self.assertEqual(concepts.entries_of(line), entries, line)


@unittest.skipUnless(la_gram_git_installed(), "la-gram-git is not installed and $LA_GRAM_GIT is not set")
class WithLaGramGit(Work):
    def test_added_content_passes_la_gram_git_check(self):
        code, out = self.run_add(SPEC, write=True, fix=True, agent=DRAFTER)
        self.assertEqual(code, 0, out)
        self.assertIn("la-gram-git check: passed", out)
        code, text = lagramgit.run(la_gram_git_installed(), ["check", self.model], cwd=self.dir)
        self.assertEqual(code, 0, text)

    def test_a_new_model_and_what_is_added_to_it_pass_la_gram_git_check(self):
        path = os.path.join(self.dir, "depot.trig")
        code, out = self.run_new(path, fix=True)
        self.assertEqual(code, 0, out)
        self.assertIn("la-gram-git check: passed", out)
        code, out = self.run_add(self.spec({"source": ADR, "elements": [
            {"name": "Sorting hall", "type": "Facility"}, {"name": "Scanner", "type": "Equipment"}],
            "relationships": [{"type": "Composition", "from": "Sorting hall", "to": "Scanner"}]}),
            model=path, write=True, fix=True)
        self.assertEqual(code, 0, out)
        self.assertIn("la-gram-git check: passed", out)

    def test_a_part_of_a_document_as_a_source_comes_through_la_gram_git_fix(self):
        with open(os.path.join(self.dir, "notes.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(NOTES_TEXT) + "\n")
        spec = {"sources": {"review": {"iri": NOTES, "file": "notes.md"}},
                "elements": [{"name": "Order events", "type": "ApplicationComponent",
                              "source": [{"document": "review", "quote": "publish order changes as events"},
                                         {"iri": RECORDING, "time": ["12:34", "13:01.5"]}]}]}
        code, out = self.run_add(self.spec(spec), write=True, fix=True)
        self.assertEqual(code, 0, out)
        self.assertIn("la-gram-git check: passed", out)
        store = read(self.model)
        self.assertEqual({r["s"] for r in rows(store, f"SELECT ?s WHERE {{ <{self.element('Order events', store)}> "
                                                      f"prov:wasDerivedFrom ?s }}")},
                         {NOTES + "#line=3,4", RECORDING + "#t=754,781.5"})

    def test_refuses_a_relationship_the_metamodel_does_not_allow(self):
        spec = {"source": ADR, "relationships": [{"type": "Serving", "from": "Card payment", "to": "Customer"},
                                                 {"type": "Composition", "from": "Order", "to": "Web shop"}]}
        code, out = self.run_add(self.spec(spec), fix=True)
        self.assertEqual(code, 1, out)
        self.assertIn("la-gram-git check fails on what the change adds:", self.problems(out))
        # Each line it fails on is named with the entry that added it.
        with open(os.path.join(self.outdir, "add-model-report.json"), encoding="utf-8") as f:
            failed = [p for p in json.load(f)["problems"] if p["by"] == "la-gram-git check"]
        self.assertTrue(failed)
        self.assertEqual([p["entries"] for p in failed], [["relationship 2"]] * len(failed), failed)


if __name__ == "__main__":
    unittest.main()
