"""Tests of the register, `la-model register`, on an invented meeting about the example model.

A meeting's transcript is read as the pipeline reads it: the register is started on it, the
entries an agent would write are put in, and the commands locate the quotes, check the register,
write the review sheet, bind the answers and write the specs, which `la-model add` and
`la-view add` then run. Most tests write with `fix=False`; the last one runs la-gram-git when it is
installed or $LA_GRAM_GIT names it.
"""
import contextlib
import copy
import hashlib
import io
import json
import os
import tempfile
import unittest

from linked_archi_model import cli
from linked_archi_model.register import cut, dump, is_turn, normal
from linked_archi_model.sources import Document
from linked_archi_view.add import add_view

from tests.test_model import NS, Work, la_gram_git_installed, read, rows

IRI = "https://example.org/acme/meetings/2026-12-09-order-review.txt"
TEXT = """Acme order review, 2026-12-09

Dana: Thanks for joining. Today is about how orders leave the web shop.
Lee: Right now the web shop writes each order and calls Payments directly.
Dana: And the warehouse system gets a call too, for the stock.
Lee: We want one feed instead. Every change of an order goes out once, on the order events feed.
Sam: So Order events is a new component? It sounds like an application component to me.
Lee: Yes. The web shop publishes to it, and Payments and the warehouse read from it.
Dana: Should it be an interface of the web shop instead?
Lee: No, a component of its own. It keeps the history of every change.
Sam: The stock service, is that the warehouse?
Lee: Not quite. The stock service is a new part inside the warehouse system, it answers what is in stock.
Dana: Lee, can you write the decision record by Friday?
Lee: I will.
Sam: One more thing: we talked about a fraud check last time, but we dropped it.
Dana: Good. That's all, thanks everyone.
"""
WEB_SHOP = NS + "element/82eda386-b849-5dca-90fd-b289a47a20bb"
PAYMENTS = NS + "element/210984df-0ba5-5ed8-bb3e-b0b1f2aa2ddf"
WAREHOUSE = NS + "element/cbf4dd54-401f-5348-aeca-03d815d44c0c"
ORDER = NS + "element/bf8126e6-2522-57fd-8301-6aac841c7425"
FLOW_SHOP_PAYMENTS = NS + "relationship/40227ba8-6db6-5aa7-ad45-7d5e42304681"


def q(text, origin="source-explicit", **more):
    return {"source": "s1", "quote": text, "origin": origin, "segment": "s1-1", **more}


# What the agents and the coordinator write: every line of the transcript accounted for.
ENTRIES = [
    {"id": "e1", "kind": "element", "name": "Web shop", "type": "ApplicationComponent",
     "evidence": [q("how orders leave the web shop")]},
    {"id": "e2", "kind": "element", "name": "Order events", "names": ["the order events feed"],
     "type": "ApplicationComponent", "types_considered": ["ApplicationInterface"],
     "definition": "Publishes each change of an order once, and keeps the history of every change.",
     "evidence": [q("Every change of an order goes out once, on the order events feed."),
                  q("No, a component of its own."),
                  q("It sounds like an application component to me.", "inference"),
                  q("Should it be an interface of the web shop instead?")]},
    {"id": "e3", "kind": "element", "name": "Payments", "type": "ApplicationComponent",
     "evidence": [q("calls Payments directly")]},
    {"id": "e4", "kind": "element", "name": "warehouse system", "type": "ApplicationComponent",
     "evidence": [q("the warehouse system gets a call too")], "possibly_same_as": ["e5"]},
    {"id": "e5", "kind": "element", "name": "Warehouse", "type": "ApplicationComponent",
     "evidence": [q("The stock service, is that the warehouse?")], "possibly_same_as": ["e4"]},
    {"id": "e6", "kind": "element", "name": "Stock service", "type": "ApplicationComponent",
     "evidence": [q("The stock service is a new part inside the warehouse system, it answers what is in stock.")]},
    {"id": "r1", "kind": "relationship", "type": "Flow", "from": "e1", "to": "e2",
     "evidence": [q("The web shop publishes to it")]},
    {"id": "r2", "kind": "relationship", "type": "Flow", "from": "e2", "to": "e3",
     "evidence": [q("Payments and the warehouse read from it")]},
    {"id": "r3", "kind": "relationship", "type": "Flow", "from": "e1", "to": "e3",
     "evidence": [q("calls Payments directly")]},
    {"id": "r4", "kind": "relationship", "type": "Composition", "from": "e4", "to": "e6",
     "evidence": [q("a new part inside the warehouse system")]},
    {"id": "x1", "kind": "left-out", "name": "Dana", "reason": "a person", "evidence": [q("Dana: Thanks for joining.")]},
    {"id": "x2", "kind": "left-out", "name": "Write the decision record", "reason": "an action, for the meeting's record",
     "evidence": [q("Lee, can you write the decision record by Friday?")]},
    {"id": "x3", "kind": "left-out", "name": "Fraud check", "reason": "considered and dropped",
     "evidence": [q("we talked about a fraud check last time, but we dropped it")]},
]
COVERAGE = [{"lines": [1, 1], "status": "no-record"}, {"lines": [14, 14], "status": "no-record"},
            {"lines": [16, 16], "status": "no-record"}]
VIEWS = [{"name": "Order events", "entries": ["e1", "e2", "e3", "r1", "r2"]}]


class RegisterWork(Work):
    """The example model, the meeting's transcript, and a register started on them in the run's folder."""

    def setUp(self):
        super().setUp()
        self.text = os.path.join(self.dir, "texts", "order-review.txt")
        os.makedirs(os.path.dirname(self.text))
        with open(self.text, "w", encoding="utf-8") as f:
            f.write(TEXT)
        self.run_dir = os.path.join(self.dir, "run")
        self.path = os.path.join(self.run_dir, "register.json")

    def call(self, *argv):
        """la-model as a person runs it: (exit code, what it printed)."""
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = cli.main([str(a) for a in argv])
        return code, out.getvalue() + err.getvalue()

    def json_of(self, *argv):
        """The JSON report a command prints with --json: (exit code, the report)."""
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = cli.main([str(a) for a in argv] + ["--json"])
        return code, json.loads(out.getvalue())

    def register(self, *argv):
        """A register command on the model and the register: `check`, `review`, `bind`, `spec`."""
        return self.call("register", argv[0], self.model, self.path, *argv[1:])

    def start(self, entries=ENTRIES, coverage=COVERAGE, views=VIEWS, locate=True):
        code, out = self.call("register", "init", self.model, self.path, "--source", self.text, IRI)
        self.assertEqual(code, 0, out)
        data = self.data()
        data["entries"], data["views"] = copy.deepcopy(entries), copy.deepcopy(views)
        data["sources"][0]["coverage"] = copy.deepcopy(coverage)
        self.save(data)
        if locate:
            code, out = self.call("register", "locate", self.path)
            self.assertEqual(code, 0, out)

    def data(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def save(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def entry(self, eid):
        return next((e for e in self.data()["entries"] if e["id"] == eid), None)

    def change(self, eid, **keys):
        data = self.data()
        e = next(e for e in data["entries"] if e["id"] == eid)
        for k, v in keys.items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        self.save(data)

    def decide_all(self):
        for argv in (["--exact"], ["e5", "--same", "e4"], ["e2", "--new"], ["e6", "--new"]):
            code, out = self.register("bind", *argv)
            self.assertEqual(code, 0, out)

    def problem_list(self, report):
        return [p["message"] for p in report["problems"]]

    def sheet(self):
        with open(os.path.join(self.run_dir, "review.md"), encoding="utf-8") as f:
            return f.read()

    def run_add(self, spec, outdir_name, **kwargs):
        from linked_archi_model.add import add_content
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = add_content(self.model, spec, os.path.join(self.run_dir, outdir_name), fix=False, **kwargs)
        return code, out.getvalue()


class LayoutAndCutting(unittest.TestCase):
    def test_writes_json_as_a_person_reads_it(self):
        self.assertEqual(dump({"lines": [1, 2], "status": "no-record"}), '{"lines": [1, 2], "status": "no-record"}')
        long = {"id": "e1", "evidence": [{"source": "s1", "quote": "x" * 120}]}
        self.assertEqual(dump(long).splitlines()[0], "{")
        self.assertIn('  "id": "e1",', dump(long).splitlines())
        # Keys in one order, whatever wrote them: an entry's id and kind first, its binding last.
        data = normal({"views": [], "entries": [{"binding": {"by": "person", "state": "new"}, "name": "A", "kind": "element",
                                                  "id": "e1", "evidence": [{"origin": "inference", "quote": "a",
                                                                            "source": "s1"}]}], "model": "m"})
        self.assertEqual(list(data), ["model", "entries", "views"])
        self.assertEqual(list(data["entries"][0]), ["id", "kind", "name", "evidence", "binding"])
        self.assertEqual(list(data["entries"][0]["binding"]), ["state", "by"])
        self.assertEqual(list(data["entries"][0]["evidence"][0]), ["source", "quote", "origin"])

    def test_knows_a_speakers_turn(self):
        for line in ("Dana: hi", "[00:12:34] Dana: hi", "12:34 - Dana Lee (PM): so", "**Dana:** hi", "**Dana**: hi",
                     "<v Dana>hi", "- Dana: hi", "DANA:"):
            self.assertTrue(is_turn(line), line)
        for line in ("https://example.org/x", "note: lower case", "The plan is: one feed", "Dana said: hi", "12:30 lunch"):
            self.assertFalse(is_turn(line), line)

    def document(self, text):
        handle, path = tempfile.mkstemp(suffix=".txt")
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            f.write(text)
        self.addCleanup(os.remove, path)
        return Document("https://example.org/acme/text.txt", path)

    def test_cuts_at_speaker_turns_overlapping_by_one(self):
        turns = [f"{'Dana' if n % 2 else 'Lee'}: " + " ".join(f"w{n}x{i}" for i in range(20)) for n in range(30)]
        doc = self.document("\n".join(turns) + "\n")
        parts, how = cut(doc, target=100, overlap=1)
        self.assertEqual(how, "speaker turns")
        self.assertEqual((parts[0][0], parts[-1][1]), (1, 30))  # every line is in a part
        self.assertTrue(all(words <= 100 for _, _, words in parts[:-1]), parts)
        for (a1, b1, _), (a2, b2, _) in zip(parts, parts[1:]):
            self.assertEqual(a2, b1)  # the last turn of a part is the first of the next
        parts, _ = cut(doc, target=100, overlap=0)
        for (a1, b1, _), (a2, b2, _) in zip(parts, parts[1:]):
            self.assertEqual(a2, b1 + 1)

    def test_cuts_a_text_without_turns_at_its_paragraphs_and_a_long_one_at_its_lines(self):
        paragraphs = ["# Order events", "", "One two three four five.", "Six seven.", "", "Eight nine ten.", "",
                      "## Decision", "Eleven twelve."]
        parts, how = cut(self.document("\n".join(paragraphs) + "\n"), target=200)
        self.assertEqual((how, parts), ("paragraphs", [(1, 9, 17)]))
        parts, _ = cut(self.document("\n".join(paragraphs) + "\n"), target=8, overlap=0)
        self.assertEqual([(a, b) for a, b, _ in parts], [(1, 2), (3, 5), (6, 9)])
        lines = [" ".join(f"w{n}x{i}" for i in range(10)) for n in range(20)]  # one paragraph of 200 words
        parts, _ = cut(self.document("\n".join(lines) + "\n"), target=50, overlap=0)
        self.assertEqual([(a, b) for a, b, _ in parts], [(1, 5), (6, 10), (11, 15), (16, 20)])

    def test_reads_a_short_last_part_with_the_one_before(self):
        turns = ["Dana: " + " ".join(f"w{n}x{i}" for i in range(20)) for n in range(11)]
        parts, _ = cut(self.document("\n".join(turns) + "\n"), target=100, overlap=0)
        self.assertEqual(parts[-1][1], 11)
        self.assertGreater(parts[-1][1] - parts[-1][0], 0)  # turn 11 alone would be 20 words: joined to the part before


class StartAndLocate(RegisterWork):
    def test_starts_a_register_with_each_source_fingerprinted(self):
        code, out = self.call("register", "init", self.model, self.path, "--source", self.text, IRI)
        self.assertEqual(code, 0, out)
        with open(self.text, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(self.data(), {"model": NS + "model", "sources": [
            {"id": "s1", "iri": IRI, "file": "../texts/order-review.txt", "sha256": digest, "media_type": "text/plain",
             "coverage": []}], "entries": [], "views": []})
        self.assertIn("16 lines", out)
        code, out = self.call("register", "init", self.model, self.path, "--source", self.text, IRI)
        self.assertEqual(code, 2)
        self.assertIn("exists", out)
        code, out = self.call("register", "init", self.model, os.path.join(self.dir, "other", "register.json"),
                              "--source", self.text, IRI + "#line=2,3")
        self.assertEqual(code, 2)
        self.assertIn("without a fragment", out)

    def test_segments_the_sources_beside_the_register(self):
        self.start(locate=False)
        code, report = self.json_of("register", "segment", self.path, "--words", "200")
        self.assertEqual(code, 0, report)
        self.assertEqual([(s["id"], s["lines"], s["cut_at"]) for s in report["segments"]],
                         [("s1-1", [1, 16], "speaker turns")])
        with open(os.path.join(self.run_dir, "segments.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["segments"], report["segments"])
        code, out = self.call("register", "segment", self.path, "--words", "20")
        self.assertEqual(code, 2)
        self.assertIn("--words is 200 or more", out)

    def test_locates_each_quote_and_sends_back_what_it_cannot(self):
        entries = copy.deepcopy(ENTRIES)
        entries[0]["evidence"].append(q("the web shop"))  # three times in the text, as written
        entries[2]["evidence"].append(q("the web shop writes each order and calls Payment directly"))  # not in it
        self.start(entries=entries, locate=False)
        code, report = self.json_of("register", "locate", self.path)
        self.assertEqual(code, 1, report)
        back = {(b["entry"], b["quote"]): b for b in report["back"]}
        self.assertEqual(set(back), {("e1", 2), ("e3", 2)})
        self.assertIn("3 times (3, 4, 9): quote more", back[("e1", 2)]["why"])
        self.assertEqual(back[("e3", 2)]["closest"][0], 4)
        self.assertEqual(self.entry("e2")["evidence"][0]["selector"], {"kind": "lines", "start": 6, "end": 6})
        self.assertNotIn("selector", self.entry("e1")["evidence"][1])
        # The lines an agent gave narrow a quote found several times.
        data = self.data()
        data["entries"][0]["evidence"][1]["selector"] = {"kind": "lines", "start": 8, "end": 8}
        self.save(data)
        code, report = self.json_of("register", "locate", self.path)
        self.assertEqual([(b["entry"], b["quote"]) for b in report["back"]], [("e3", 2)])
        self.assertEqual(self.entry("e1")["evidence"][1]["selector"], {"kind": "lines", "start": 8, "end": 8})

    def test_imports_what_the_agents_found(self):
        self.start(entries=[], coverage=[], views=[], locate=False)
        first, second = os.path.join(self.dir, "s1-1.json"), os.path.join(self.dir, "s1-2.json")
        with open(first, "w", encoding="utf-8") as f:
            json.dump({"segment": "s1-1", "entries": [
                {"id": "s1-1.e1", "kind": "element", "name": "Web shop", "type": "ApplicationComponent",
                 "evidence": [{"source": "s1", "quote": "how orders leave the web shop", "origin": "source-explicit"}]}],
                "coverage": [{"source": "s1", "lines": [1, 1], "status": "no-record"}]}, f)
        with open(second, "w", encoding="utf-8") as f:
            json.dump({"segment": "s1-2", "entries": [
                {"id": "s1-2.e1", "kind": "element", "name": "web shop", "type": "Application Component",
                 "evidence": [{"source": "s1", "quote": "The web shop publishes to it", "origin": "source-explicit"}]},
                {"id": "s1-1.e1", "kind": "left-out", "name": "Dana", "reason": "a person",
                 "evidence": [{"source": "s1", "quote": "Dana: Thanks for joining.", "origin": "source-explicit"}]}]}, f)
        code, report = self.json_of("register", "import", self.path, first, second)
        self.assertEqual((code, report["entries"]), (1, 0))  # one id twice: nothing is imported
        self.assertIn("s1-2.json: s1-1.e1: the id of another entry", report["problems"][0]["message"])
        self.assertEqual(self.data()["entries"], [])
        with open(second, "w", encoding="utf-8") as f:
            json.dump({"segment": "s1-2", "entries": [
                {"id": "s1-2.e1", "kind": "element", "name": "web shop", "type": "Application Component",
                 "evidence": [{"source": "s1", "quote": "The web shop publishes to it", "origin": "source-explicit"}]}]},
                f)
        code, report = self.json_of("register", "import", self.path, first, second)
        self.assertEqual((code, report["entries"], report["coverage"]), (0, 2, 1), report)
        self.assertEqual(report["same_name_and_type"], [["s1-1.e1", "s1-2.e1"]])
        self.assertEqual(self.entry("s1-2.e1")["evidence"][0]["segment"], "s1-2")
        self.assertEqual(self.data()["sources"][0]["coverage"], [{"lines": [1, 1], "status": "no-record"}])

    def test_an_agent_checks_its_own_file_and_nothing_is_written(self):
        self.start(entries=[], coverage=[], views=[], locate=False)
        code, out = self.call("register", "segment", self.path)
        self.assertEqual(code, 0, out)
        path = os.path.join(self.dir, "s1-1.json")

        def write(entries, coverage):
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"segment": "s1-1", "entries": entries, "coverage": coverage}, f)

        def element(eid, name, type_, quote):
            return {"id": eid, "kind": "element", "name": name, "type": type_,
                    "evidence": [{"source": "s1", "quote": quote, "origin": "source-explicit"}]}
        write([element("s1-1.e1", "Web shop", "ApplicationComponent", "how orders leave the web shop"),
               element("s1-1.e2", "Order events", "Gadget", "So Order events is a new component?"),
               element("s1-1.e3", "Order bus", "ApplicationComponent", "the order bus")],
              [{"source": "s1", "lines": [1, 1], "status": "no-record"}])
        with open(self.path, "rb") as f:
            before = f.read()
        code, report = self.json_of("register", "check", self.model, self.path, "--candidates", path)
        self.assertEqual(code, 1, report)
        self.assertEqual((report["entries"], report["coverage"]), (3, 1))
        self.assertEqual(len(report["problems"]), 1, report["problems"])
        self.assertTrue(report["problems"][0]["message"].startswith("s1-1.e2 (Order events): type: no element type "
                                                                    "'Gadget'"), report["problems"])
        self.assertEqual([(b["entry"], b["quote"]) for b in report["back"]], [("s1-1.e3", 1)])
        self.assertEqual(report["not_accounted_for"], [{"segment": "s1-1", "source": "s1", "lines": [[4, 6], [8, 16]]}])
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)  # the coordinator's register, as it was
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "review.md")))
        # Corrected, it has nothing more to say; and its text report says so.
        write([element("s1-1.e1", "Web shop", "ApplicationComponent", "how orders leave the web shop"),
               element("s1-1.e2", "Order events", "ApplicationComponent", "So Order events is a new component?")],
              [{"source": "s1", "lines": [1, 1], "status": "no-record"},
               {"source": "s1", "lines": [4, 6], "status": "no-record"},
               {"source": "s1", "lines": [8, 16], "status": "omitted", "reason": "not this test's"}])
        code, out = self.register("check", "--candidates", path)
        self.assertEqual(code, 0, out)
        self.assertIn("s1-1.json: 2 entries, 0 views, 3 coverage ranges, as register import reads them; nothing "
                      "written", out)
        self.assertIn("nothing to correct", out)

    def test_imports_the_views_the_agents_propose_with_their_quotes(self):
        self.start(entries=[], coverage=[], views=[], locate=False)

        def evidence(text):
            return [{"source": "s1", "quote": text, "origin": "source-explicit"}]
        files = {"s1-1": ({"id": "s1-1.e1", "kind": "element", "name": "Web shop", "type": "ApplicationComponent",
                           "evidence": evidence("how orders leave the web shop")},
                          {"name": "Order events", "entries": ["s1-1.e1"],
                           "evidence": evidence("Today is about how orders leave the web shop.")}),
                 "s1-2": ({"id": "s1-2.e1", "kind": "element", "name": "Order events", "type": "ApplicationComponent",
                           "evidence": evidence("on the order events feed")},
                          {"name": "order events", "entries": ["s1-2.e1"],
                           "evidence": evidence("So Order events is a new component?")})}
        paths = []
        for seg, (entry, view) in files.items():
            paths.append(os.path.join(self.dir, f"{seg}.json"))
            with open(paths[-1], "w", encoding="utf-8") as f:
                json.dump({"segment": seg, "entries": [entry], "views": [view]}, f)
        code, report = self.json_of("register", "import", self.path, *paths)
        self.assertEqual((code, report["views"]), (0, 2), report)
        views = self.data()["views"]  # named as one file would be: one view
        self.assertEqual([(v["name"], v["entries"]) for v in views], [("Order events", ["s1-1.e1", "s1-2.e1"])])
        self.assertEqual([ev["segment"] for ev in views[0]["evidence"]], ["s1-1", "s1-2"])
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertIn("view 1 (Order events): quote 1 is not located: register locate",
                      [o["message"] for o in report["open"]])
        code, report = self.json_of("register", "locate", self.path)
        self.assertEqual(code, 0, report)
        self.assertEqual(self.data()["views"][0]["evidence"][1]["selector"], {"kind": "lines", "start": 7, "end": 7})
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertIn(7, {n for a, b in report["coverage"][0]["used"] for n in range(a, b + 1)})  # the view's quote
        data = self.data()  # and one the coordinator proposes, which no quote asks for
        data["views"].append({"name": "The web shop", "entries": ["s1-1.e1"]})
        self.save(data)
        self.register("review")
        self.assertIn("- **Order events**: Web shop, Order events\n  > Today is about how orders leave the web shop. "
                      "— order-review.txt, line 3\n  > So Order events is a new component? — order-review.txt, line 7\n"
                      "- **The web shop**: Web shop; proposed, no quote asks for it\n", self.sheet())
        data = self.data()
        data["views"].pop()
        self.save(data)
        # A view's quote not in the text goes back to the agent that read its segment, as an entry's.
        data = self.data()
        data["views"][0]["evidence"].append({"source": "s1", "quote": "a picture of the feed", "origin": "source-explicit",
                                             "segment": "s1-2"})
        self.save(data)
        code, report = self.json_of("register", "locate", self.path)
        self.assertEqual(code, 1, report)
        self.assertEqual([(b["view"], b["quote"], b["segment"]) for b in report["back"]], [("Order events", 3, "s1-2")])

    def test_a_source_that_changed_is_a_problem(self):
        self.start()
        with open(self.text, "a", encoding="utf-8") as f:
            f.write("Lee: One more line.\n")
        code, out = self.call("register", "locate", self.path)
        self.assertEqual(code, 1)
        self.assertIn("changed since the register was started", out)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(code, 1)
        self.assertTrue(any("changed since the register was started" in p for p in self.problem_list(report)))


class Check(RegisterWork):
    def test_lists_what_is_open_apart_from_problems(self):
        self.start()
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual((code, report["ready"], report["problems"]), (0, False, []))
        opened = [o["message"] for o in report["open"]]
        self.assertEqual(sum("not decided" in o for o in opened), 6)
        self.assertIn("e4 and e5 may be one thing: say so (la-model register bind MODEL REGISTER e4 --same e5) or "
                      "not (la-model register bind MODEL REGISTER e4 --not-same e5)", opened)
        self.assertEqual(report["coverage"][0]["not_covered"], [])
        self.assertEqual(report["counts"]["quotes"], report["counts"]["located"])
        # A relationship is not answered: it is new once its ends are decided, unless the model has it.
        self.assertEqual(report["counts"]["relationships"], {"with ends to decide": 4})
        self.decide_all()
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(report["counts"]["relationships"], {"existing": 1, "new": 3})

    def test_lines_no_entry_quotes_are_open(self):
        self.start(coverage=COVERAGE[:1])
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(report["coverage"][0]["not_covered"], [[14, 14], [16, 16]])
        self.assertTrue(any(o["message"].startswith("source s1 (../texts/order-review.txt): lines 14, 16 are not "
                                                    "accounted for") for o in report["open"]))
        coverage = COVERAGE[:1] + [{"lines": [14, 16], "status": "omitted"}]
        data = self.data()
        data["sources"][0]["coverage"] = coverage
        self.save(data)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertIn("source s1: coverage 2: omitted lines say why: reason", self.problem_list(report))

    def test_finds_what_la_model_add_would_refuse(self):
        self.start()
        self.change("e3", type="Serving")
        self.change("e6", type="<https://meta.linked.archi/archimate3/onto#ApplicationComponent>")
        self.change("e1", binding={"state": "existing", "iri": ORDER, "by": "person"})
        self.change("e2", evidence=[q("Every change of an order goes out once, on the order events feed.",
                                      selector={"kind": "lines", "start": 2, "end": 3})])
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(code, 1)
        problems = self.problem_list(report)
        self.assertTrue(any(p.startswith("e3 (Payments): type: no element type 'Serving'") for p in problems), problems)
        self.assertTrue(any(p.startswith("e6 (Stock service): type: ") and "ArchiMate 3.2" in p for p in problems),
                        problems)
        self.assertIn("e1 (Web shop): bound to 'Order' (me:bf8126e6-2522-57fd-8301-6aac841c7425), a Data Object, "
                      "and the entry says Application Component: bind it again, which takes the element's type, or "
                      "bind another", problems)
        self.assertIn("e2 (Order events): quote 1: not in lines 2-3 of order-review.txt; register locate places a "
                      "quote given by lines", problems)
        entries = {e for p in report["problems"] for e in p["entries"]}
        self.assertEqual(entries, {"e1", "e2", "e3", "e6"})

    def test_two_entries_of_one_type_and_name_are_one_or_named_apart(self):
        entries = copy.deepcopy(ENTRIES)
        entries[3]["name"] = "Warehouse"
        self.start(entries=entries)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(code, 0, report)  # marked possibly the same: a question for the person
        for e in entries[3:5]:
            e.pop("possibly_same_as")
        self.start_again(entries)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertIn("e4 and e5: each is an Application Component named 'Warehouse': make them one (la-model "
                      "register bind MODEL REGISTER e4 --same e5), or name them apart", self.problem_list(report))

    def test_relationships_one_once_their_ends_are_one_are_named_to_make_one(self):
        entries = copy.deepcopy(ENTRIES)
        entries.insert(10, {"id": "r5", "kind": "relationship", "type": "Composition", "from": "e5", "to": "e6",
                            "evidence": [q("The stock service is a new part inside the warehouse system")]})
        self.start(entries=entries)
        code, out = self.register("bind", "e5", "--same", "e4")  # r4, from e4, is now from e5, as r5
        self.assertEqual(code, 0, out)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(code, 1, report)
        self.assertIn("r4 and r5 are one Composition from e5 to e6: make them one (la-model register bind MODEL "
                      "REGISTER r4 --same r5)", self.problem_list(report))

    def test_a_relationship_the_text_only_implies_is_added_only_when_the_person_says(self):
        entries = copy.deepcopy(ENTRIES)
        next(e for e in entries if e["id"] == "r2")["evidence"] = [q("Payments and the warehouse read from it",
                                                                     "inference")]
        self.start(entries=entries)
        self.decide_all()
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertFalse(report["ready"])
        self.assertIn("r2 (e2 → e3): inferred, no quote states it: add it (la-model register bind MODEL REGISTER r2 "
                      "--new) or leave it out (--left-out WHY)", [o["message"] for o in report["open"]])
        self.assertEqual(report["counts"]["relationships"], {"existing": 1, "new": 2, "unresolved": 1})
        self.register("review")
        decided = self.sheet().split("## 4. Decided, and the relationships to add")[1].split("## 5.")[0]
        self.assertIn("- r2 Flow: Order events → Payments: inferred, no quote states it: to add only if you say so "
                      "(`--new`), else `--left-out WHY`\n  > Payments and the warehouse read from it — ", decided)
        code, out = self.register("bind", "r2", "--new")
        self.assertEqual(code, 0, out)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertTrue(report["ready"], report)

    def test_a_type_considered_must_be_one_the_model_could_have(self):
        entries = copy.deepcopy(ENTRIES)
        entries[1]["types_considered"] = ["ApplicationService"]  # ArchiMate 3.2's: the model conforms to 4.0
        self.start(entries=entries)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(code, 1, report)
        found = [p for p in self.problem_list(report) if p.startswith("e2 (Order events): types_considered: ")]
        self.assertEqual(len(found), 1, self.problem_list(report))
        self.assertIn("ArchiMate 3.2", found[0])

    def test_a_relationships_types_considered_are_ones_the_model_could_have(self):
        entries = copy.deepcopy(ENTRIES)
        entries[6]["types_considered"] = ["Serving"]  # r1
        entries[7]["types_considered"] = ["https://meta.linked.archi/archimate3/onto#Flow"]  # r2: ArchiMate 3.2's
        self.start(entries=entries)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(code, 1, report)
        found = [p for p in self.problem_list(report) if "types_considered" in p]
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].startswith("r2 (e2 → e3): types_considered: ") and "ArchiMate 3.2" in found[0], found)

    def start_again(self, entries):
        os.remove(self.path)
        self.start(entries=entries)

    def test_reads_the_form_of_the_register(self):
        entries = copy.deepcopy(ENTRIES)
        entries[0]["colour"] = "blue"
        entries[1]["kind"] = "thing"
        entries[2]["evidence"] = []
        entries[6]["to"] = "e9"
        entries[7]["binding"] = {"state": "existing", "by": "person"}
        entries[10]["evidence"][0]["origin"] = "heard"
        self.start(entries=entries, locate=False)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(code, 1)
        problems = self.problem_list(report)
        for expected in ("e1 (Web shop): unknown key 'colour'", "e2 (Order events): kind: one of element, relationship, "
                         "left-out", "e3 (Payments): evidence: the quotes that say it", "r1 (e1 → e9): to: e9 is no "
                         "element entry of the register", "r2 (e2 → e3): binding: an existing binding gives the IRI of "
                         "the model's relationship", "x1 (Dana): quote 1: origin: source-explicit or inference"):
            self.assertTrue(any(p.startswith(expected) for p in problems), (expected, problems))

    def test_a_register_of_another_model_is_refused(self):
        self.start()
        data = self.data()
        data["model"] = "https://example.org/acme/depot/model"
        self.save(data)
        code, out = self.register("check")
        self.assertEqual(code, 1)
        self.assertIn("model: the register is for https://example.org/acme/depot/model", out)


class ReviewAndBind(RegisterWork):
    def test_review_lists_the_same_name_and_type_first_and_keeps_the_candidates(self):
        self.start()
        code, report = self.json_of("register", "review", self.model, self.path)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["exact"], {"e1": WEB_SHOP, "e3": PAYMENTS, "e5": WAREHOUSE})
        self.assertEqual(report["exact_relationships"], {"r3": FLOW_SHOP_PAYMENTS})
        self.assertEqual(report["to_decide"], ["e2", "e4", "e6"])
        with open(os.path.join(self.run_dir, "review.md"), encoding="utf-8") as f:
            sheet = f.read()
        first, rest = sheet.split("## 2. To decide")
        self.assertIn("| e1 | Web shop | Application Component | `me:82eda386-b849-5dca-90fd-b289a47a20bb`", first)
        self.assertIn("| r3 | Flow: Web shop → Payments | `mr:40227ba8-6db6-5aa7-ad45-7d5e42304681` |", first)
        self.assertIn("### e2: Order events (Application Component)", rest)
        self.assertIn("1. Warehouse (Application Component) `me:cbf4dd54-401f-5348-aeca-03d815d44c0c`: a close name",
                      rest)
        self.assertIn("e4 “warehouse system” and e5 “Warehouse”: one thing?", rest)
        self.assertNotIn("not decided", rest)  # the questions are asked once, not listed again as open
        self.assertIn("`la-model register bind MODEL REGISTER e2 --existing N`, `--new` or `--left-out WHY`", rest)
        added = rest.split("## 4. Decided, and the relationships to add")[1].split("## 5.")[0]
        self.assertIn("- r1 Flow: Web shop → Order events: to add", added)
        self.assertNotIn("r3", added)  # the model's, in the first list: not to add
        self.assertIn("## 5. To remove in la-gram\n\nNone.\n", rest)
        self.assertIn("## 6. The views proposed\n\nKeep, change or drop", rest)
        self.assertIn("- **Order events**: Web shop, Order events, Payments; 2 relationships", rest)
        self.assertIn("## 7. The sources' lines", rest)
        self.assertIn("## 8. What else is open, and problems\n\nNone.\n", rest)  # asked every time, as the others
        self.assertEqual(self.entry("e4")["binding"], {"state": "unresolved", "candidates": [WAREHOUSE]})
        self.assertEqual(self.entry("e6")["binding"], {"state": "unresolved", "candidates": []})
        with open(os.path.join(self.run_dir, "resolve.json"), encoding="utf-8") as f:
            resolved = json.load(f)
        self.assertEqual(resolved["command"], "la-model resolve")
        self.assertIn(["e2 (another name)"], [n["from"] for n in resolved["names"]])

    def test_binds_the_answers(self):
        self.start()
        self.register("review")
        code, out = self.register("bind", "--exact")
        self.assertEqual(code, 0, out)
        self.assertIn("r3: existing, the model's Flow mr:40227ba8-6db6-5aa7-ad45-7d5e42304681, by rule", out)
        self.assertEqual(self.entry("e1")["binding"], {"state": "existing", "iri": WEB_SHOP, "by": "rule",
                                                       "candidates": [WEB_SHOP]})
        self.assertEqual(self.entry("r3")["binding"], {"state": "existing", "iri": FLOW_SHOP_PAYMENTS, "by": "rule"})
        # A candidate by its number: the model's element is what it is, and the entry takes its type.
        code, out = self.register("bind", "e4", "--existing", "1")
        self.assertEqual(code, 0, out)
        code, out = self.register("bind", "e2", "--existing", ORDER)
        self.assertEqual(code, 0, out)
        self.assertIn("its type is now the element's, Data Object", out)
        e2 = self.entry("e2")
        self.assertEqual((e2["type"], e2["types_considered"]), ("am4:DataObject", ["ApplicationInterface",
                                                                                   "ApplicationComponent"]))
        code, out = self.register("bind", "e2", "--new")
        self.assertEqual(self.entry("e2")["binding"]["state"], "new")
        code, out = self.register("bind", "e6", "--existing", "1")
        self.assertEqual(code, 1)
        self.assertIn("no candidate 1: the review listed none", out)
        code, out = self.register("bind", "e6", "--left-out", "an element of another model")
        self.assertEqual(self.entry("e6")["binding"], {"state": "left-out", "reason": "an element of another model",
                                                       "by": "person", "candidates": []})
        code, out = self.register("bind", "x1", "--new")
        self.assertEqual(code, 1)
        self.assertIn("x1 is a left-out entry", out)
        code, out = self.register("bind", "e9", "--new")
        self.assertEqual(code, 1)
        code, out = self.register("bind", "--new")
        self.assertEqual(code, 2)
        self.assertIn("give an entry and its answer, or --exact alone", out)

    def test_the_rule_leaves_what_the_person_answered(self):
        self.start()
        self.register("review")
        code, out = self.register("bind", "e1", "--new")  # another web shop than the model's
        self.assertEqual(code, 0, out)
        code, report = self.json_of("register", "review", self.model, self.path)
        self.assertNotIn("e1", report["exact"])
        code, out = self.register("bind", "--exact")
        self.assertEqual(code, 0, out)
        self.assertNotIn("e1:", out)
        self.assertEqual(self.entry("e1")["binding"], {"state": "new", "by": "person", "candidates": [WEB_SHOP]})
        self.assertEqual(self.entry("e3")["binding"]["by"], "rule")

    def test_makes_two_entries_one(self):
        self.start()
        code, out = self.register("bind", "e5", "--same", "e4")
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.entry("e4"))
        e5 = self.entry("e5")
        self.assertEqual((e5["names"], e5["merged"], len(e5["evidence"])), (["warehouse system"], ["e4"], 2))
        self.assertNotIn("possibly_same_as", e5)
        self.assertEqual((self.entry("r4")["from"], self.entry("r4")["to"]), ("e5", "e6"))
        code, out = self.register("bind", "e1", "--same", "r1")
        self.assertEqual(code, 1)
        self.assertIn("they are not one thing", out)

    def test_makes_two_names_one_with_their_articles_and_two_reasons_one(self):
        entries = copy.deepcopy(ENTRIES)
        entries[3]["name"], entries[3]["names"] = "the warehouse", ["Warehouse system"]  # e4
        entries.append({"id": "x4", "kind": "left-out", "name": "Dana", "reason": "she runs the meeting",
                        "evidence": [q("Thanks for joining.")]})
        self.start(entries=entries)
        code, out = self.register("bind", "e5", "--same", "e4")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.entry("e5")["names"], ["Warehouse system"])  # "the warehouse" is Warehouse
        code, out = self.register("bind", "x1", "--same", "x4")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.entry("x1")["reason"], "a person; she runs the meeting")

    def test_a_type_in_doubt_is_the_persons_to_choose(self):
        entries = copy.deepcopy(ENTRIES)
        entries[6]["types_considered"] = ["Serving"]  # r1, Flow from the web shop to the feed
        entries.append({"id": "r5", "kind": "relationship", "type": "Triggering", "from": "e1", "to": "e2",
                        "evidence": [q("The web shop publishes to it")]})
        self.start(entries=entries)
        self.register("review")
        sheet = self.sheet()
        self.assertIn("Types considered: ApplicationInterface; new as one of them: `la-model register bind MODEL "
                      "REGISTER e2 --new --type ApplicationInterface`.", sheet)
        self.assertIn("- r1 Flow: Web shop → Order events: to add; Serving considered too (`--new --type Serving`)",
                      sheet)
        # Two relationships between the same ends are one, its type in doubt: the other is kept as considered.
        code, out = self.register("bind", "r1", "--same", "r5")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.entry("r1")["type"], self.entry("r1")["types_considered"]), ("Flow", ["Serving", "Triggering"]))
        code, out = self.register("bind", "r1", "--new", "--type", "Serving")
        self.assertEqual(code, 0, out)
        self.assertIn("r1: new; its type is now Serving", out)
        r1 = self.entry("r1")
        self.assertEqual((r1["type"], r1["types_considered"], r1["binding"]["state"]),
                         ("Serving", ["Triggering", "Flow"], "new"))
        code, out = self.register("bind", "e2", "--new", "--type", "ApplicationInterface")
        self.assertEqual(code, 0, out)
        e2 = self.entry("e2")
        self.assertEqual((e2["type"], e2["types_considered"]), ("ApplicationInterface", ["ApplicationComponent"]))
        code, out = self.register("bind", "e2", "--new", "--type", "Gadget")
        self.assertEqual(code, 1)
        self.assertIn("--type: no element type 'Gadget'", out)
        code, out = self.register("bind", "e2", "--existing", ORDER, "--type", "DataObject")
        self.assertEqual(code, 1)
        self.assertIn("--type goes with --new", out)

    def test_a_left_out_entry_the_person_wants_modelled_becomes_an_element(self):
        entries = copy.deepcopy(ENTRIES)
        entries.append({"id": "x4", "kind": "left-out", "name": "payments", "reason": "a team's system",
                        "evidence": [q("calls Payments directly")]})
        self.start(entries=entries)
        self.register("review")
        self.assertIn("One left out that the model should have becomes an element: `la-model register bind MODEL "
                      "REGISTER ID --new --type TYPE`, or `--existing IRI`.", self.sheet())
        code, out = self.register("bind", "x3", "--new")
        self.assertEqual(code, 1)
        self.assertIn("x3 is a left-out entry: to model it, give its type (--new --type TYPE) or the model's element "
                      "(--existing IRI)", out)
        code, out = self.register("bind", "x3", "--new", "--type", "ApplicationComponent")
        self.assertEqual(code, 0, out)
        self.assertIn("x3: no longer left out (considered and dropped): an element, new", out)
        x3 = self.entry("x3")
        self.assertEqual((x3["kind"], x3["name"], x3["type"], x3["binding"]["state"], "reason" in x3),
                         ("element", "Fraud check", "ApplicationComponent", "new", False))
        code, out = self.register("bind", "x4", "--existing", PAYMENTS)
        self.assertEqual(code, 0, out)
        x4 = self.entry("x4")
        self.assertEqual((x4["kind"], x4["type"], x4["binding"]["iri"], "types_considered" in x4),
                         ("element", "am4:ApplicationComponent", PAYMENTS, False))
        # An element entry now, it is checked as one: with e3, two entries of one name and type.
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertIn("e3 and x4: each is an Application Component named 'Payments': make them one (la-model register "
                      "bind MODEL REGISTER e3 --same x4), or name them apart", self.problem_list(report))
        code, out = self.register("bind", "e3", "--same", "x4")
        self.assertEqual(code, 0, out)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual((code, report["problems"]), (0, []), report)

    def test_two_entries_marked_as_possibly_one_can_be_two(self):
        self.start()
        code, out = self.register("bind", "e5", "--not-same", "e4")
        self.assertEqual(code, 0, out)
        self.assertNotIn("possibly_same_as", self.entry("e4"))
        self.assertNotIn("possibly_same_as", self.entry("e5"))
        code, out = self.register("bind", "e5", "--not-same", "e4")
        self.assertEqual(code, 1)


class Specs(RegisterWork):
    def test_writes_nothing_while_anything_is_open(self):
        self.start()
        code, out = self.register("spec")
        self.assertEqual(code, 1)
        self.assertIn("nothing written", out)
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "model-spec.yaml")))

    def test_writes_the_model_spec_then_the_views_from_the_dry_run(self):
        self.start()
        self.decide_all()
        code, report = self.json_of("register", "spec", self.model, self.path)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["views"], [{"name": "Order events", "file": None, "waits_for": ["e2", "r1", "r2"]}])
        spec_path = os.path.join(self.run_dir, "model-spec.yaml")
        import yaml
        with open(spec_path, encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.startswith("# Written by la-model register spec from register.json"))
        spec = yaml.safe_load(text)
        self.assertEqual(spec["sources"], {"s1": {"iri": IRI, "file": "../texts/order-review.txt"}})
        self.assertEqual([(e["key"], e["name"], e["type"]) for e in spec["elements"]],
                         [("e2", "Order events", "am4:ApplicationComponent"),
                          ("e6", "Stock service", "am4:ApplicationComponent")])
        self.assertEqual(spec["elements"][0]["source"], [{"document": "s1", "lines": [n, n]} for n in (6, 7, 9, 10)])
        self.assertEqual([(r["key"], r["type"], r["from"], r["to"]) for r in spec["relationships"]],
                         [("r1", "am4:Flow", WEB_SHOP, "e2"), ("r2", "am4:Flow", "e2", PAYMENTS),
                          ("r4", "am4:Composition", WAREHOUSE, "e6")])  # r3 is the model's

        code, out = self.run_add(spec_path, as_json=True, outdir_name="model")
        self.assertEqual(code, 0, out)
        added = json.loads(out)
        minted = {x["key"]: x["iri"] for x in added["elements"] + added["relationships"]}
        self.assertEqual(set(minted), {"e2", "e6", "r1", "r2", "r4"})
        self.assertEqual(rows(read(added["checked_file"]),
                              f"SELECT ?s WHERE {{ <{minted['e2']}> prov:wasDerivedFrom ?s }} ORDER BY ?s"),
                         [{"s": f"{IRI}#line={n - 1},{n}"} for n in (6, 7, 9, 10)])
        report_path = os.path.join(self.run_dir, "model", "add-model-report.json")
        code, report = self.json_of("register", "spec", self.model, self.path, "--added", report_path)
        self.assertEqual(code, 0, report)
        view_path = os.path.join(self.run_dir, "view-order-events.yaml")
        with open(view_path, encoding="utf-8") as f:
            view = yaml.safe_load(f)
        self.assertEqual(view["nodes"], {"e1": {"element": WEB_SHOP}, "e2": {"element": minted["e2"]},
                                         "e3": {"element": PAYMENTS}})
        self.assertEqual(view["links"], [{"from": "e1", "to": "e2", "relationship": minted["r1"]},
                                         {"from": "e2", "to": "e3", "relationship": minted["r2"]}])
        self.assertEqual(report["next"][0], f"la-view add {os.path.relpath(added['checked_file'])} "
                                            f"{os.path.relpath(view_path)} --outdir "
                                            f"{os.path.relpath(os.path.join(self.run_dir, 'view-order-events'))}")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = add_view(added["checked_file"], view_path, os.path.join(self.run_dir, "view-order-events"), fix=False,
                            png=False)
        self.assertEqual(code, 0, out.getvalue())

        # The register changed after the dry run: its IRIs are not the register's any more.
        self.change("e6", definition="Answers what is in stock.")
        code, report = self.json_of("register", "spec", self.model, self.path, "--added", report_path)
        self.assertEqual(code, 1)
        self.assertIn("is not what the register gives now", report["problems"][0]["message"])

    def test_a_register_that_adds_nothing_has_its_views_drawn_at_once(self):
        entries = [e for e in copy.deepcopy(ENTRIES) if e["id"] in ("e1", "e3", "r3", "x1")]
        self.start(entries=entries, coverage=[{"lines": [1, 16], "status": "no-record"}],
                   views=[{"name": "Payments today", "entries": ["e1", "e3", "r3"]}])
        code, out = self.register("bind", "--exact")
        self.assertEqual(code, 0, out)
        code, report = self.json_of("register", "spec", self.model, self.path)
        self.assertEqual(code, 0, report)
        self.assertIsNone(report["model_spec"])
        self.assertTrue(report["next"][0].startswith(f"la-view add {os.path.relpath(self.model)} "))


class Removals(RegisterWork):
    """What the text says goes is the model's, marked removed: the register lists it, for the person to remove
    in la-gram, and adds nothing for it."""

    def start_removing(self, views=VIEWS, **more):
        """The meeting with the web shop's direct call to Payments going (r3), and more changes: {id: {key: value}}."""
        entries = copy.deepcopy(ENTRIES)
        call = next(e for e in entries if e["id"] == "r3")
        call["removed"] = True
        call["evidence"].append(q("We want one feed instead."))
        for eid, keys in more.items():
            next(e for e in entries if e["id"] == eid).update(keys)
        self.start(entries=entries, views=views)

    def opened(self):
        _, report = self.json_of("register", "check", self.model, self.path)
        return [o["message"] for o in report["open"]]

    def test_the_models_relationship_the_text_removes_is_listed_to_remove_in_la_gram(self):
        self.start_removing(views=[{"name": "Order events", "entries": ["e1", "e2", "e3", "r1", "r2", "r3"]}])
        code, report = self.json_of("register", "review", self.model, self.path)
        self.assertEqual(report["exact_relationships"], {"r3": FLOW_SHOP_PAYMENTS})
        self.assertIn("| r3 | Flow: Web shop → Payments | `mr:40227ba8-6db6-5aa7-ad45-7d5e42304681`; the text removes it |",
                      self.sheet())
        self.decide_all()  # --exact binds r3 to the model's Flow
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual((code, report["ready"]), (0, True), report)
        self.assertEqual(report["counts"]["to_remove"], 1)
        self.assertIn("view 1 (Order events): r3 is removed: the view will not show it",
                      [w["message"] for w in report["warnings"]])
        self.register("review")
        sheet = self.sheet()
        decided = sheet.split("## 4. Decided, and the relationships to add")[1].split("## 5.")[0]
        self.assertNotIn("r3", decided)
        removals = sheet.split("## 5. To remove in la-gram")[1].split("## 6.")[0]
        self.assertIn("- r3 Flow: Web shop → Payments: the model's `mr:40227ba8-6db6-5aa7-ad45-7d5e42304681` (by rule)",
                      removals)
        # Its quotes under it: they say when it goes, at once or once what replaces it is live.
        self.assertIn("  > We want one feed instead. — ", removals)
        self.assertIn("## 6. The views proposed", sheet)
        self.assertIn("## 8. What else is open, and problems", sheet)

        code, report = self.json_of("register", "spec", self.model, self.path)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["removals"], [{"entry": "r3", "kind": "relationship", "iri": FLOW_SHOP_PAYMENTS,
                                               "name": "Flow Web shop → Payments"}])
        self.assertEqual(report["next"][-1], "then, in la-gram, remove what the texts say goes, when they say it "
                                             "goes (the review sheet's section 5 quotes them): Flow Web shop → "
                                             "Payments (mr:40227ba8-6db6-5aa7-ad45-7d5e42304681)")
        spec_path = os.path.join(self.run_dir, "model-spec.yaml")
        code, out = self.run_add(spec_path, as_json=True, outdir_name="model")
        self.assertEqual(code, 0, out)
        code, report = self.json_of("register", "spec", self.model, self.path, "--added",
                                    os.path.join(self.run_dir, "model", "add-model-report.json"))
        self.assertEqual(code, 0, report)
        import yaml
        with open(os.path.join(self.run_dir, "view-order-events.yaml"), encoding="utf-8") as f:
            view = yaml.safe_load(f)
        self.assertEqual([(x["from"], x["to"]) for x in view["links"]], [("e1", "e2"), ("e2", "e3")])  # not r3

    def test_what_the_text_removes_is_not_new(self):
        self.start_removing(e6={"removed": True})
        code, out = self.register("bind", "r3", "--new")
        self.assertEqual(code, 1)
        self.assertIn("r3 is marked removed: the text says it goes, so it is the model's (--existing) or left out "
                      "(--left-out WHY), not new", out)
        self.change("r3", binding={"state": "new", "by": "person"})
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(code, 1)
        self.assertIn("r3 (e1 → e3): new, and marked removed: what the text says goes is the model's or left out; "
                      "take \"removed\" out of the entry if the text does not remove it", self.problem_list(report))
        self.register("review")
        to_decide = self.sheet().split("### e6: Stock service (Application Component)")[1].split("##")[0]
        self.assertIn("Marked removed: the text says it goes.", to_decide)
        self.assertNotIn("--new", to_decide)
        code, out = self.register("bind", "e6", "--new")
        self.assertEqual(code, 1)
        code, out = self.register("bind", "e6", "--left-out", "not in the model: nothing to remove")
        self.assertEqual(code, 0, out)

    def test_a_removal_of_a_close_name_only_says_that_binding_it_removes_that_element(self):
        # "We haven't had a separate payment gateway since the migration": gone before; the model has Payments.
        self.start_removing(e6={"name": "Payment gateway", "removed": True})
        self.register("review")
        to_decide = self.sheet().split("### e6: Payment gateway (Application Component)")[1].split("##")[0]
        self.assertIn("1. Payments (Application Component)", to_decide)
        self.assertIn("None of them is named so: the one bound is the one removed from the model. Bind one only if the "
                      "text means it by another name; what the model does not have, or no longer has, is left out.",
                      to_decide)
        # Bound all the same, the list to remove names what goes as the model names it.
        code, out = self.register("bind", "e6", "--existing", "1")
        self.assertEqual(code, 0, out)
        self.register("review")
        removals = self.sheet().split("## 5. To remove in la-gram")[1].split("## 6.")[0]
        self.assertIn("- e6 “Payment gateway” (Application Component): the model's “Payments”, "
                      "`me:210984df-0ba5-5ed8-bb3e-b0b1f2aa2ddf` (by person)", removals)

    def test_a_removal_is_the_models_relationship_or_left_out(self):
        self.start_removing(r3={"type": "Serving"})  # the model's is a Flow
        code, out = self.register("bind", "--exact")
        self.assertEqual(code, 0, out)
        self.assertIn("r3 (e1 → e3): marked removed, and the model has no Serving from 'Web shop' to 'Payments': "
                      "nothing to remove; leave it out (la-model register bind MODEL REGISTER r3 --left-out WHY); it "
                      "has a Flow between them, mr:40227ba8-6db6-5aa7-ad45-7d5e42304681: bind the entry to it "
                      "(la-model register bind MODEL REGISTER r3 --existing mr:40227ba8-6db6-5aa7-ad45-7d5e42304681)",
                      self.opened())
        code, out = self.register("bind", "r3", "--existing", "mr:40227ba8-6db6-5aa7-ad45-7d5e42304681")
        self.assertEqual(code, 0, out)
        self.assertIn("its type is now the relationship's, Flow", out)
        self.assertEqual(self.entry("r3")["type"], "am4:Flow")
        self.assertFalse(any(o.startswith("r3 ") for o in self.opened()))
        # Between an element of the model and a new one, the model has nothing to remove.
        self.change("r1", removed=True)
        self.register("bind", "e2", "--new")
        self.assertIn("r1 (e1 → e2): marked removed, and its end e2 is new: the model has no such Flow to remove; "
                      "leave it out (la-model register bind MODEL REGISTER r1 --left-out WHY)", self.opened())

    def test_a_relationship_to_what_goes_is_not_added(self):
        self.start_removing(e3={"removed": True})  # Payments goes, and r2 would be a new Flow to it
        self.decide_all()
        self.assertIn("r2 (e2 → e3): its end e3 is removed, and this Flow would be added: leave it out (la-model "
                      "register bind MODEL REGISTER r2 --left-out WHY)", self.opened())
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(report["counts"]["relationships"], {"existing": 1, "new": 2, "unresolved": 1})

    def test_two_entries_one_of_them_removed_are_one_removed(self):
        self.start_removing(e4={"removed": True})
        code, out = self.register("bind", "e5", "--same", "e4")
        self.assertEqual(code, 0, out)
        self.assertIs(self.entry("e5")["removed"], True)
        # Said, for the one kept was not: the mark may have been the other name's only.
        self.assertIn('e5 is now marked removed, as e4 was: take "removed" out of e5 if the text does not remove it',
                      out)


class NoDirection(RegisterWork):
    """ArchiMate's association has no direction (arch:undirected in its metamodel): from the web shop to Payments
    it is the association from Payments to the web shop. A flow has one."""

    def association(self, eid, a, b, kind="Association"):
        return {"id": eid, "kind": "relationship", "type": kind, "from": a, "to": b,
                "evidence": [q("calls Payments directly")]}

    def test_an_association_either_way_round_is_one(self):
        self.start(ENTRIES + [self.association("r5", "e1", "e3"), self.association("r6", "e3", "e1"),
                              self.association("r7", "e3", "e1", "Flow")])
        code, report = self.json_of("register", "check", self.model, self.path)
        problems = self.problem_list(report)
        self.assertIn("r5 and r6 are one Association between e1 and e3: make them one "
                      "(la-model register bind MODEL REGISTER r5 --same r6)", problems)
        self.assertEqual([p for p in problems if "r7" in p], [])  # r3's flow the other way round is another
        code, out = self.register("bind", "r3", "--same", "r7")
        self.assertEqual(code, 1, out)
        self.assertIn("r3 and r7 are not one relationship: their ends are the other way round, and a Flow has a "
                      "direction", out)
        code, out = self.register("bind", "r5", "--same", "r6")
        self.assertEqual(code, 0, out)
        self.assertIn("r5 and r6: one thing, r5", out)
        self.assertEqual((self.entry("r5")["from"], self.entry("r5")["to"]), ("e1", "e3"))

    def test_an_association_kept_takes_no_flow_the_other_way_round(self):
        # The one kept keeps its ends, so a type with a direction is kept only in its own order: the flow is kept.
        self.start(ENTRIES + [self.association("r5", "e1", "e3"), self.association("r7", "e3", "e1", "Flow")])
        code, out = self.register("bind", "r5", "--same", "r7")
        self.assertEqual(code, 1, out)
        self.assertIn("r5 and r7 are the other way round, and r7's Flow has a direction: keep r7 "
                      "(la-model register bind MODEL REGISTER r7 --same r5)", out)
        code, out = self.register("bind", "r7", "--same", "r5")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.entry("r7")["types_considered"], ["Association"])

    def test_the_models_association_is_the_entry_the_other_way_round(self):
        spec = self.spec({"source": "https://example.org/acme/decisions/ADR-7",
                          "relationships": [{"type": "Association", "from": "Web shop", "to": "Payments"}]})
        from linked_archi_model.add import add_content
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(add_content(self.model, spec, os.path.join(self.dir, "added"), write=True, fix=False), 0,
                             out.getvalue())
        association = rows(read(self.model), "SELECT ?r WHERE { ?r a am4:Association }")[0]["r"]
        self.start(ENTRIES + [self.association("r5", "e3", "e1")])
        for eid, iri in (("e1", WEB_SHOP), ("e3", PAYMENTS)):
            code, out = self.register("bind", eid, "--existing", iri)
            self.assertEqual(code, 0, out)
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertTrue([o for o in report["open"] if o["message"].startswith("r5")
                         and "the model has this Association already" in o["message"]], report["open"])
        code, out = self.register("bind", "--exact")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.entry("r5")["binding"], {"state": "existing", "iri": association, "by": "rule"})
        code, report = self.json_of("register", "check", self.model, self.path)
        self.assertEqual(self.problem_list(report), [])


class SpecKeys(Work):
    """la-model add's `key`: a relationship names a new element by it, and the report says what each key became."""

    def test_a_relationship_names_a_new_element_by_its_key(self):
        payments = {"key": "p1", "name": "Payments", "type": "Service"}  # the model has Payments, a component
        by_name = {"type": "Realization", "from": NS + "element/210984df-0ba5-5ed8-bb3e-b0b1f2aa2ddf", "to": "Payments"}
        code, out = self.run_add(self.spec({"source": IRI, "elements": [payments], "relationships": [by_name]}))
        self.assertEqual(code, 1)
        self.assertIn("matches 2 elements", out)
        code, out = self.run_add(self.spec({"source": IRI, "elements": [payments], "relationships": [
            {**by_name, "to": "p1", "key": "r1"}]}), as_json=True)
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["elements"][0]["key"], "p1")
        self.assertEqual((report["relationships"][0]["key"], report["relationships"][0]["to"]),
                         ("r1", report["elements"][0]["iri"]))

    def test_keys_are_one_each(self):
        code, out = self.run_add(self.spec({"source": IRI, "elements": [
            {"key": "a", "name": "Order events", "type": "ApplicationComponent"},
            {"key": "a", "name": "Stock service", "type": "ApplicationComponent"},
            {"key": "c", "name": "Fraud check", "type": "Nonsense"}],
            "relationships": [{"type": "Flow", "from": "Web shop", "to": "c"}]}))
        self.assertEqual(code, 1)
        self.assertIn("element 2: key 'a' is element 1's too", out)
        self.assertIn("to: c is the key of element 3, which has a problem", out)


class ResolveARegister(RegisterWork):
    def test_looks_up_the_names_of_a_registers_elements(self):
        self.start()
        self.register("bind", "e6", "--left-out", "an element of another model")
        code, report = self.json_of("resolve", self.model, "--from", self.path)
        self.assertEqual(code, 0, report)
        names = {n["name"]: n for n in report["names"]}
        self.assertEqual((names["Web shop"]["from"], names["Web shop"]["status"]), (["e1"], "one"))
        self.assertEqual(names["the order events feed"]["from"], ["e2 (another name)"])
        self.assertNotIn("Stock service", names)


@unittest.skipUnless(la_gram_git_installed(), "la-gram-git is not installed and $LA_GRAM_GIT is not set")
class WithLaGramGit(RegisterWork):
    def test_what_a_register_adds_and_draws_passes_la_gram_git_check(self):
        from linked_archi_model.add import add_content
        self.start()
        self.decide_all()
        code, out = self.register("spec")
        self.assertEqual(code, 0, out)
        outdir = os.path.join(self.run_dir, "model")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = add_content(self.model, os.path.join(self.run_dir, "model-spec.yaml"), outdir)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("la-gram-git check: passed", out.getvalue())
        code, out = self.register("spec", "--added", os.path.join(outdir, "add-model-report.json"))
        self.assertEqual(code, 0, out)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = add_view(os.path.join(outdir, "acme-shop.new.trig"), os.path.join(self.run_dir, "view-order-events.yaml"),
                            os.path.join(self.run_dir, "view-order-events"), out=self.model, png=False)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("la-gram-git check: passed", out.getvalue())
        self.assertEqual(rows(read(self.model), 'SELECT ?v WHERE { ?v skos:prefLabel "Order events"@en ; a arch:View }')
                         [0].keys(), {"v"})


if __name__ == "__main__":
    unittest.main()

