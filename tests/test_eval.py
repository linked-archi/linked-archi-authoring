"""Tests of the evaluation, eval/evaluate.py: every case reads as it says, the register each case
describes scores in full, and a register with an agent's usual mistakes scores as it should and
is answered as the case says.
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, "eval", "cases")


def _load():
    spec = importlib.util.spec_from_file_location("evaluate", os.path.join(ROOT, "eval", "evaluate.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


evaluate = _load()


def q(text, origin="source-explicit"):
    return {"source": "s1", "quote": text, "origin": origin}


# What an agent might make of 01-several-names: two entries for one element, one of them of another
# type; an element the text does not have; a relationship of another type; a quote found twice.
SLOPPY = [
    {"id": "e1", "kind": "element", "name": "order events feed", "type": "ApplicationComponent",
     "evidence": [q("The order events feed went live on Monday.")]},
    {"id": "e2", "kind": "element", "name": "order topic", "type": "DataObject",
     "evidence": [q("Payments reads the order topic, nothing else")], "possibly_same_as": ["e1"]},
    {"id": "e3", "kind": "element", "name": "Web shop", "type": "ApplicationComponent",
     "evidence": [q("the web shop publishes every change")]},
    {"id": "e4", "kind": "element", "name": "Payments", "type": "ApplicationComponent",
     "evidence": [q("Payments reads the order topic")]},
    {"id": "e5", "kind": "element", "name": "Order change", "type": "DataObject",
     "evidence": [q("every change of an order")]},
    {"id": "r1", "kind": "relationship", "type": "Flow", "from": "e3", "to": "e1",
     "evidence": [q("publishes every change of an order to the event feed")]},
    {"id": "r2", "kind": "relationship", "type": "Serving", "from": "e2", "to": "e4",
     "evidence": [q("Payments reads the order topic, nothing else")]},
]


class Evaluation(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="la-model-eval-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def quiet(self, f, *args):
        with contextlib.redirect_stdout(io.StringIO()):
            return f(*args, quiet=True)

    def case_copy(self, name, change=None):
        """A copy of a case, its expectations changed by `change`."""
        folder = os.path.join(self.dir, "cases", name)
        shutil.copytree(os.path.join(CASES, name), folder)
        if change:
            path = os.path.join(folder, "case.yaml")
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f)
            change(data)
            with open(path, "w", encoding="utf-8") as f:
                yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)
        return evaluate.Case(folder)

    def prepared(self, case):
        run = os.path.join(self.dir, "run-" + case.name)
        self.quiet(evaluate.prepare, case, run)
        return run

    def agent_wrote(self, run, entries):
        """Entries as `register import` adds an agent's, and their quotes located."""
        path = os.path.join(run, "work", "candidates.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"segment": "s1-1", "entries": entries}, f)
        code, report = evaluate.la_model("register", "import", os.path.join(run, "work", "register.json"), path)
        self.assertEqual(code, 0, report)
        evaluate.la_model("register", "locate", os.path.join(run, "work", "register.json"))


class Cases(Evaluation):
    def test_every_quote_is_in_its_text_once(self):
        for name in sorted(os.listdir(CASES)):
            with self.subTest(case=name):
                self.assertEqual(evaluate.case_problems(evaluate.Case(os.path.join(CASES, name))), [])

    def test_names_a_quote_found_twice_or_not_at_all(self):
        def change(data):
            data["expected"]["elements"][2]["quotes"] = ["Payments reads the order topic", "the Payments team"]
        problems = evaluate.case_problems(self.case_copy("01-several-names", change))
        self.assertEqual(problems, ["element 'Payments': 'Payments reads the order topic' is in text.txt 2 times",
                                    "element 'Payments': 'the Payments team' is in text.txt 0 times"])

    def test_refuses_a_case_its_model_disagrees_with(self):
        def change(data):
            data["expected"]["elements"][0]["binding"] = "existing"
        case = self.case_copy("01-several-names", change)
        with self.assertRaises(evaluate.CaseError) as caught:
            self.prepared(case)
        self.assertIn("element 'Order events': the model has 0 ApplicationComponent of the name", str(caught.exception))

    def test_the_agents_folder_holds_nothing_of_the_case(self):
        case = evaluate.Case(os.path.join(CASES, "02-one-name-two-elements"))  # with a model_spec
        run = self.prepared(case)
        self.assertEqual(sorted(os.listdir(os.path.join(run, "work"))), ["acme-shop.trig", "register.json", "texts"])
        self.assertEqual(sorted(os.listdir(run)), ["prepare", "prepared.json", "work"])

    def test_a_run_gets_a_new_folder(self):
        case = evaluate.Case(os.path.join(CASES, "06-a-hypothetical"))
        run = self.prepared(case)
        with self.assertRaises(evaluate.CaseError) as caught:
            self.quiet(evaluate.prepare, case, run)
        self.assertIn("is not empty", str(caught.exception))


class Oracle(Evaluation):
    def test_the_register_each_case_describes_scores_in_full(self):
        for name in sorted(os.listdir(CASES)):
            with self.subTest(case=name):
                case = evaluate.Case(os.path.join(CASES, name))
                run = self.prepared(case)
                self.quiet(evaluate.oracle, case, run)
                s = self.quiet(evaluate.score, case, run)
                for part in ("elements", "relationships"):
                    self.assertEqual({s[part][k] for k in ("expected", "entries", "found", "right")},
                                     {s[part]["expected"]}, part)
                self.assertEqual(s["left_out"]["found"], s["left_out"]["expected"])
                self.assertEqual((s["removals"]["marked"], s["removals"]["not_removed_by_the_case"]),
                                 (s["removals"]["expected"], []))
                self.assertEqual(s["types"]["right"], s["types"]["compared"])
                self.assertEqual(s["types"]["doubt_recorded"], s["types"]["in_doubt"])
                self.assertEqual(s["relationships"]["inference_marked"], s["relationships"]["inferred"])
                self.assertEqual(s["quotes"]["located"], s["quotes"]["quotes"])
                self.assertEqual(s["coverage"]["not_covered"], 0)
                self.assertEqual((s["views"]["found"], s["views"]["shown"], s["views"]["quoted"]),
                                 (s["views"]["expected"], s["views"]["shows"], s["views"]["asked"]))
                self.assertEqual(s["candidates"]["within_5"], s["candidates"]["existing"])
                self.assertEqual((s["bindings"]["wrong"], s["bindings"]["undecided"]), ([], []))
                self.assertTrue(s["check"]["ready"])

    def test_two_elements_of_one_name_are_left_to_the_person(self):
        case = evaluate.Case(os.path.join(CASES, "02-one-name-two-elements"))
        run = self.prepared(case)
        self.quiet(evaluate.oracle, case, run)
        with open(os.path.join(run, "prepared.json"), encoding="utf-8") as f:
            orbit = json.load(f)["keys"]["invoicing"]
        with open(os.path.join(run, "work", "register.json"), encoding="utf-8") as f:
            entry = json.load(f)["entries"][0]
        self.assertEqual(entry["name"], "Orbit")
        self.assertEqual((entry["binding"]["iri"], entry["binding"]["by"]), (orbit, "person"))
        self.assertEqual(len(entry["binding"]["candidates"]), 2)


class AnAgentsRegister(Evaluation):
    def setUp(self):
        super().setUp()
        self.case = evaluate.Case(os.path.join(CASES, "01-several-names"))
        self.run_dir = self.prepared(self.case)
        self.agent_wrote(self.run_dir, SLOPPY)

    def test_scores_what_the_agent_extracted(self):
        s = self.quiet(evaluate.score, self.case, self.run_dir)
        el, rel, ty = s["elements"], s["relationships"], s["types"]
        self.assertEqual((el["found"], el["expected"], el["entries"], el["recall"], el["precision"]), (3, 3, 5, 1.0, 0.8))
        self.assertEqual((el["extra"], el["several_entries"]), (["Order change (e5)"], [["e1", "e2"]]))
        self.assertEqual((ty["right"], ty["compared"]), (3, 4))
        self.assertEqual((rel["found"], rel["entries"], rel["recall"], rel["precision"]), (1, 2, 0.5, 0.5))
        self.assertEqual(rel["missed"], ["Flow Order events → Payments"])
        self.assertEqual(rel["other_type"], ["Serving order topic → Payments (r2): the case's is Flow"])
        self.assertEqual((s["quotes"]["located"], s["quotes"]["quotes"]), (6, 7))
        self.assertEqual(s["coverage"]["not_covered"], 1)
        self.assertEqual(s["bindings"]["undecided"], ["e1", "e2", "e3", "e4", "e5", "r1", "r2"])  # r1, r2 follow their ends
        self.assertFalse(s["check"]["ready"])
        self.assertNotIn("answers", s)

    def test_answers_as_the_case_says_and_scores_the_extraction_as_it_was(self):
        answered = self.quiet(evaluate.answer, self.case, self.run_dir)
        # r1 is not answered: a relationship between decided elements that the model does not have is new.
        self.assertEqual([a["answer"] for a in answered["answers"]],
                         ["e1 --same e2", "--exact", "e1 --new", "e5 --left-out the case does not expect it",
                          "r2 --left-out the case does not expect it"])
        self.assertEqual((answered["failed"], answered["corrected"]), ([], []))
        s = self.quiet(evaluate.score, self.case, self.run_dir)
        self.assertEqual(s["elements"]["several_entries"], [["e1", "e2"]])  # as extracted, before e2 was made one with e1
        self.assertEqual((s["bindings"]["right"], s["bindings"]["wrong"], s["bindings"]["by_rule"]), (6, [], 2))
        self.assertEqual(s["answers"], {"given": 5, "entries": 6, "corrected": 0, "undone": 0})
        self.assertEqual((s["candidates"]["first"], s["candidates"]["existing"]), (2, 2))
        self.assertEqual(s["check"], {"ready": False, "problems": 0, "open": 2})  # a quote not placed, a line not read

    def test_corrects_a_rule_the_case_disagrees_with(self):
        def change(data):
            data["expected"]["elements"][1]["binding"] = "new"  # the text's web shop is another one
        case = self.case_copy("01-several-names", change)
        run = os.path.join(self.dir, "run-new-web-shop")
        self.quiet(evaluate.prepare, case, run)
        self.agent_wrote(run, SLOPPY)
        answered = self.quiet(evaluate.answer, case, run)
        self.assertEqual([c["entry"] for c in answered["corrected"]], ["e3"])
        self.assertIn("e3 --new", [a["answer"] for a in answered["answers"]])
        s = self.quiet(evaluate.score, case, run)
        self.assertEqual((s["bindings"]["wrong"], s["bindings"]["by_rule"]), ([], 1))
        self.assertEqual(s["answers"]["corrected"], 1)


class WhatTheModelHas(Evaluation):
    def test_an_extra_the_model_has_adds_nothing_and_keeps_the_lists_binding(self):
        case = evaluate.Case(os.path.join(CASES, "01-several-names"))
        run = self.prepared(case)
        self.agent_wrote(run, SLOPPY + [
            {"id": "e6", "kind": "element", "name": "Order", "type": "DataObject",
             "evidence": [q("every change of an order")]},
            {"id": "r3", "kind": "relationship", "type": "WriteAccess", "from": "e3", "to": "e6",
             "evidence": [q("the web shop publishes every change of an order")]}])
        s = self.quiet(evaluate.score, case, run)
        el, rel = s["elements"], s["relationships"]
        self.assertEqual((el["extra"], el["extra_in_the_model"]), (["Order change (e5)"], ["Order (e6)"]))
        self.assertEqual((el["entries"], el["precision"]), (6, 0.667))  # not the case's, all the same
        self.assertEqual((rel["extra"], rel["extra_in_the_model"]), ([], ["WriteAccess Web shop → Order (r3)"]))
        answered = self.quiet(evaluate.answer, case, run)
        self.assertEqual([a["answer"] for a in answered["answers"]],
                         ["e1 --same e2", "--exact", "e1 --new", "e5 --left-out the case does not expect it",
                          "r2 --left-out the case does not expect it"])  # e6 and r3 as the list bound them
        s = self.quiet(evaluate.score, case, run)
        self.assertEqual((s["bindings"]["right"], s["bindings"]["wrong"], s["bindings"]["by_rule"]), (8, [], 4))
        self.assertEqual(s["answers"], {"given": 5, "entries": 8, "corrected": 0, "undone": 0})

    def test_an_extra_the_model_has_may_be_left_out_as_well(self):
        case = evaluate.Case(os.path.join(CASES, "01-several-names"))
        run = self.prepared(case)
        self.agent_wrote(run, SLOPPY + [{"id": "e6", "kind": "element", "name": "Order", "type": "DataObject",
                                         "evidence": [q("every change of an order")]}])
        work = os.path.join(run, "work")
        code, out = evaluate.la_model("register", "bind", os.path.join(work, "acme-shop.trig"),
                                      os.path.join(work, "register.json"), "e6", "--left-out", "not what changes")
        self.assertEqual(code, 0, out)
        answered = self.quiet(evaluate.answer, case, run)
        self.assertNotIn("e6", [a["answer"].split()[0] for a in answered["answers"]])
        s = self.quiet(evaluate.score, case, run)
        self.assertEqual((s["bindings"]["wrong"], s["answers"]["undone"]), ([], 0))

    def test_an_element_written_as_left_out_is_modelled_as_the_case_says(self):
        case = evaluate.Case(os.path.join(CASES, "01-several-names"))
        run = self.prepared(case)
        self.agent_wrote(run, [
            {"id": "x1", "kind": "left-out", "name": "order events feed", "reason": "a stream, not an application",
             "evidence": [q("The order events feed went live on Monday.")]},
            {"id": "e1", "kind": "element", "name": "Web shop", "type": "ApplicationComponent",
             "evidence": [q("the web shop publishes every change")]},
            {"id": "x2", "kind": "left-out", "name": "Payments", "reason": "it only reads",
             "evidence": [q("Payments reads the order topic, nothing else")]}])
        s = self.quiet(evaluate.score, case, run)
        self.assertEqual((s["elements"]["missed"], s["elements"]["written_left_out"]),
                         (["Order events", "Payments"], ["order events feed (x1)", "Payments (x2)"]))
        answered = self.quiet(evaluate.answer, case, run)
        payments = evaluate.prepared(run)["iris"]["elements"]["Payments"]
        self.assertEqual([a["answer"] for a in answered["answers"]],
                         ["x1 --new --type ApplicationComponent", f"x2 --existing {payments}", "--exact"])
        self.assertEqual(answered["failed"], [])
        s = self.quiet(evaluate.score, case, run)
        self.assertEqual(s["elements"]["missed"], ["Order events", "Payments"])  # the extraction, as it was
        self.assertEqual((s["bindings"]["right"], s["bindings"]["wrong"], s["bindings"]["undecided"]), (3, [], []))


class Removals(Evaluation):
    def test_the_models_relationships_of_an_element_removed_may_go_with_it(self):
        case = evaluate.Case(os.path.join(CASES, "long-meeting"))
        run = self.prepared(case)
        self.agent_wrote(run, [
            {"id": "e1", "kind": "element", "name": "Legacy ERP", "type": "ApplicationComponent", "removed": True,
             "evidence": [q("the Legacy ERP has been with us since 2009"), q("On the first of July it is gone.")]},
            {"id": "e2", "kind": "element", "name": "Finance ledger", "type": "ApplicationComponent",
             "evidence": [q("The Finance ledger already exists")]},
            {"id": "e3", "kind": "element", "name": "Warehouse", "type": "ApplicationComponent",
             "evidence": [q("it tells the Warehouse what to expect")]},
            {"id": "e4", "kind": "element", "name": "Payments", "type": "ApplicationComponent",
             "evidence": [q("Payments stops sending to the ERP the day the invoicing service is live.")]},
            {"id": "r1", "kind": "relationship", "type": "Flow", "from": "e4", "to": "e1", "removed": True,
             "evidence": [q("Payments stops sending to the ERP the day the invoicing service is live.")]},
            {"id": "r2", "kind": "relationship", "type": "Flow", "from": "e1", "to": "e2", "removed": True,
             "evidence": [q("After June, the ledger has to get its figures from somewhere else", "inference")]},
            {"id": "r3", "kind": "relationship", "type": "Flow", "from": "e1", "to": "e3",
             "evidence": [q("the ERP raises a purchase order")]},
            {"id": "r4", "kind": "relationship", "type": "Flow", "from": "e3", "to": "e2", "removed": True,
             "evidence": [q("the ERP raises a purchase order")]}])  # not the model's: nothing to remove
        s = self.quiet(evaluate.score, case, run)
        rel, rm = s["relationships"], s["removals"]
        self.assertEqual(rel["with_a_removed_end"], ["Flow Legacy ERP → Finance ledger (r2)"])
        self.assertEqual(rel["extra_in_the_model"], ["Flow Legacy ERP → Warehouse (r3)"])
        self.assertEqual(rel["extra"], ["Flow Warehouse → Finance ledger (r4)"])
        self.assertEqual((rel["right"], rel["entries"], rel["precision"]), (1, 4, 0.333))  # r2 counts neither way
        self.assertEqual((rm["marked"], rm["not_removed_by_the_case"]), (2, ["Flow (r4)"]))
        answered = self.quiet(evaluate.answer, case, run)
        self.assertEqual([a["answer"] for a in answered["answers"]],
                         ["--exact", "r4 --left-out the case does not expect it"])
        self.assertEqual((answered["failed"], answered["corrected"]), ([], []))
        s = self.quiet(evaluate.score, case, run)
        self.assertEqual(s["bindings"]["wrong"], [])

    def test_a_removal_not_marked_is_missed(self):
        case = evaluate.Case(os.path.join(CASES, "05-a-negation"))
        run = self.prepared(case)
        self.agent_wrote(run, [
            {"id": "e1", "kind": "element", "name": "Web shop", "type": "ApplicationComponent",
             "evidence": [q("the web shop does not call")]},
            {"id": "e2", "kind": "element", "name": "Warehouse", "type": "ApplicationComponent",
             "evidence": [q("call the warehouse any more")]},
            {"id": "r1", "kind": "relationship", "type": "Flow", "from": "e1", "to": "e2",
             "evidence": [q("does not call the warehouse any more")]}])  # the model's, and not marked removed
        answered = self.quiet(evaluate.answer, case, run)
        self.assertEqual([a["answer"] for a in answered["answers"]], ["--exact"])
        s = self.quiet(evaluate.score, case, run)
        self.assertEqual(s["removals"], {"expected": 1, "marked": 0, "missed": ["Flow Web shop → Warehouse"],
                                         "not_removed_by_the_case": []})
        self.assertTrue(s["check"]["ready"])

    def test_what_the_case_adds_loses_its_mark(self):
        case = evaluate.Case(os.path.join(CASES, "01-several-names"))
        run = self.prepared(case)
        sloppy = copy.deepcopy(SLOPPY)
        sloppy[5]["removed"] = True  # r1, a Flow the case adds
        self.agent_wrote(run, sloppy)
        answered = self.quiet(evaluate.answer, case, run)
        answers = [a["answer"] for a in answered["answers"]]
        self.assertLess(answers.index('r1: "removed" taken out'), answers.index("r1 --new"))
        self.assertEqual(answered["failed"], [])
        s = self.quiet(evaluate.score, case, run)
        self.assertEqual(s["removals"], {"expected": 0, "marked": 0, "missed": [],
                                         "not_removed_by_the_case": ["Flow (r1)"]})


if __name__ == "__main__":
    unittest.main()
