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
from linked_archi_model.add import add_content
from linked_archi_model.elements import Contents, ElementTypes, resolve
from linked_archi_model.inventory import inventory
from linked_archi_model.new import new_model
from linked_archi_model.rdf import AM4, ARCH, DCT, PROV, RDF, RDFS, SCHEMA, SKOS, VANN, ModelFile, nn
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
# The modules both skills run, each skill with its own copy: the same file in both.
SHARED = ("bootstrap.py", "rdf.py", "forms.py", "writer.py", "lagramgit.py", "provenance.py")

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
        self.assertTrue(filecmp.cmp(os.path.join(VIEW_SKILL, "assets", "relationship-forms.json"),
                                    os.path.join(MODEL_SKILL, "assets", "relationship-forms.json"), shallow=False),
                        "relationship-forms.json differs between the skills: run make forms")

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
        self.assertEqual(table.types[AM4 + "ApplicationComponent"], {"label": "Application Component"})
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
        self.assertIn("relationship 3 (Card payment → ?): to: an element's name or IRI is required", problems)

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
        self.assertIn("source: 'Nothing so named' is no IRI, and no concept of the model is named so", self.problems(out))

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
        self.assertIn("unknown key 'element': a spec has elements, lang, relationships, source", problems)
        self.assertIn("element 1: unknown key 'colour'", problems)
        code, out = self.run_add(self.spec({}))
        self.assertIn("the spec adds nothing", self.problems(out))

    def test_reads_the_yaml_example_spec(self):
        code, out = self.run_add(SPEC)
        self.assertEqual(code, 0, out)
        self.assertIn("elements to add: 2  relationships to add: 3", out)
        self.assertNotIn("without a source", out)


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

    def test_refuses_a_relationship_the_metamodel_does_not_allow(self):
        spec = {"source": ADR, "relationships": [{"type": "Composition", "from": "Order", "to": "Web shop"}]}
        code, out = self.run_add(self.spec(spec), fix=True)
        self.assertEqual(code, 1, out)
        self.assertIn("la-gram-git check fails on what the change adds:", self.problems(out))


if __name__ == "__main__":
    unittest.main()
