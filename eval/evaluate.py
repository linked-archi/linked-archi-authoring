#!/usr/bin/env python3
"""The evaluation of `la-model register`: invented texts, what a careful reader makes of each, and
how the register of a run compares.

    python3 eval/evaluate.py prepare CASE RUN   a new folder for a run: RUN/work, the agents' folder,
                                                with the case's model and texts and a register
                                                started on them; beside it, what is expected
    python3 eval/evaluate.py oracle CASE RUN    the register the case describes, made with the
                                                commands and answered: a check of the case
    python3 eval/evaluate.py answer CASE RUN    the answers the case gives, written with
                                                `register bind` as a person writes them
    python3 eval/evaluate.py score CASE RUN     the register against the case; also RUN/score.json

CASE is a folder of eval/cases; RUN a folder of its own, outside the repository. The agents are
given RUN/work only: the files beside it say what is expected. eval/README.md says how a run goes.
"""
import argparse
import contextlib
import copy
import io
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True  # nothing written into the skill's folder
sys.path.insert(0, os.path.join(ROOT, "skills", "linked-archi-model", "scripts"))

import yaml  # noqa: E402

from linked_archi_model import cli  # noqa: E402
from linked_archi_model.names import Contents  # noqa: E402
from linked_archi_model.rdf import ModelFile  # noqa: E402
from linked_archi_model.register import Register, coverage, inferred  # noqa: E402
from linked_archi_model.sources import Document  # noqa: E402

MODEL = os.path.join(ROOT, "skills", "linked-archi-view", "assets", "examples", "acme-shop.trig")
WORK = "work"  # the agents' folder, in RUN: what is expected stays beside it, out of their reach
PREPARED, REGISTER, EXTRACTED, ANSWERS, SCORE = (
    "prepared.json", "register.json", "register.extracted.json", "answers.json", "score.json")
NOT_EXPECTED = "the case does not expect it"
RUN_OF_WORDS = 4  # words in a row a left-out entry's quotes share with the case's to match ("the web shop" is 3)


class CaseError(Exception):
    """A case, or a run, that cannot be read as the evaluation needs."""


# -- comparing names, types and quotes

def norm(name):
    """A name as the evaluation compares it: as a person reads it, without an article before it."""
    s = " ".join(str(name).replace("’", "'").split()).strip(" .,:;!?\"'`*_()")
    s = re.sub(r"^(the|a|an)\s+", "", s, flags=re.I)
    return re.sub(r"[\s_-]+", "", s).casefold()


def keys_of(item):
    """Every name an entry, or an element of the case, goes by."""
    return {norm(n) for n in [item.get("name"), *(item.get("names") or [])] if isinstance(n, str) and n.strip()}


def type_key(t):
    """A type as compared: `am4:ApplicationComponent`, `Application Component` and its IRI are one."""
    return re.sub(r"\s+", "", re.split(r"[#/:]", str(t or "").rstrip("/#"))[-1]).casefold()


def words(text):
    return re.findall(r"[\w']+", str(text).replace("’", "'").casefold())


def common_run(a, b):
    """The most words in a row two quotes share."""
    wa, wb = words(a), words(b)
    best, before = 0, [0] * (len(wb) + 1)
    for x in wa:
        now = [0] * (len(wb) + 1)
        for j, y in enumerate(wb, 1):
            if x == y:
                now[j] = before[j - 1] + 1
                best = max(best, now[j])
        before = now
    return best


def meet(entry, item):
    """How many words in a row an entry's quotes share with an item of the case's, in one source; 0 below RUN_OF_WORDS."""
    best = 0
    for ev in entry.get("evidence") or []:
        if isinstance(ev, dict):
            for sid, text in item["quotes"]:
                if ev.get("source") == sid:
                    best = max(best, common_run(ev.get("quote", ""), text))
    return best if best >= RUN_OF_WORDS else 0


def label(r):
    return f"{r['type']} {r['from']} → {r['to']}"


def ratio(a, b):
    return round(a / b, 3) if b else None


# -- a case

class Case:
    """A case: its texts, and what a register made from them is expected to hold."""

    def __init__(self, folder):
        self.folder = os.path.abspath(folder)
        self.name = os.path.basename(self.folder.rstrip(os.sep))
        path = os.path.join(self.folder, "case.yaml")
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f)
        except (OSError, yaml.YAMLError) as e:
            raise CaseError(f"{path}: {e}") from None
        if not isinstance(data, dict):
            raise CaseError(f"{path}: a mapping with title, sources and expected")
        self.title = data.get("title") or self.name
        self.sources = data.get("sources") or []
        self.model_spec = data.get("model_spec")
        expected = data.get("expected") or {}
        self.elements = expected.get("elements") or []
        self.relationships = expected.get("relationships") or []
        self.left_out = expected.get("left_out") or []
        self.views = expected.get("views") or []
        for item in self.elements + self.relationships + self.left_out + self.views:
            # A quote is the text alone, of the first source, or {source, quote}.
            item["quotes"] = [(q.get("source"), q.get("quote")) if isinstance(q, dict) else ("s1", q)
                              for q in item.get("quotes") or []]

    def element_named(self, name):
        """The index of the element of the case that goes by this name, or None."""
        return next((i for i, el in enumerate(self.elements) if norm(name) in keys_of(el)), None)

    def ends(self, r):
        return self.element_named(r["from"]), self.element_named(r["to"])


def case_problems(case):
    """What makes a case unfit to score with: each quote must be in its text once, as `register locate` finds it."""
    problems, docs = [], {}
    for i, s in enumerate(case.sources, 1):
        path = os.path.join(case.folder, str(s.get("file")))
        if not (s.get("iri") and os.path.isfile(path)):
            problems.append(f"source s{i}: a file of the case and an IRI")
            continue
        docs[f"s{i}"] = Document(s["iri"], path)
    seen = {}
    for el in case.elements:
        for k in keys_of(el):
            if k in seen:
                problems.append(f"element {el['name']!r}: {k!r} is a name of {seen[k]!r} too")
            seen[k] = el["name"]
    for what, items in (("element", case.elements), ("relationship", case.relationships),
                        ("left out", case.left_out), ("view", case.views)):
        for item in items:
            name = item.get("name") or label(item)
            if not item["quotes"] and what != "view":  # a view's quotes are where the text asks for it, if it does
                problems.append(f"{what} {name!r}: no quote")
            for sid, text in item["quotes"]:
                if sid not in docs:
                    problems.append(f"{what} {name!r}: source {sid!r} is none of the case's")
                    continue
                places = docs[sid].find(text)
                if len(places) != 1:
                    problems.append(f"{what} {name!r}: {text!r} is in {case.sources[int(sid[1:]) - 1]['file']} "
                                    f"{len(places)} times")
    for what, items in (("element", case.elements), ("relationship", case.relationships)):
        for item in items:
            b = item.get("binding", "new")
            if item.get("removed") and not (b == "existing" or isinstance(b, dict) and "existing" in b):
                problems.append(f"{what} {item.get('name') or label(item)!r}: removed, so the model's: binding: existing")
    labels = set()
    for r in case.relationships:
        for side in ("from", "to"):
            if case.element_named(r.get(side, "")) is None:
                problems.append(f"relationship {label(r)!r}: {side} {r.get(side)!r} is no element of the case")
        if label(r) in labels:
            problems.append(f"relationship {label(r)!r}: twice")
        labels.add(label(r))
    for v in case.views:
        for n in v.get("shows") or []:
            if case.element_named(n) is None:
                problems.append(f"view {v.get('name')!r}: {n!r} is no element of the case")
    return problems


# -- running la-model

def la_model(*argv):
    """la-model as a person runs it, with --json: (exit code, its report)."""
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
        code = cli.main([str(a) for a in argv] + ["--json"])
    try:
        return code, json.loads(out.getvalue())
    except ValueError:
        said = (out.getvalue() + err.getvalue()).strip()
        raise CaseError(f"la-model {' '.join(str(a) for a in argv[:2])}: {said[:500]}") from None


def messages(report):
    """What a la-model report found: its problems, and what locate sent back."""
    return [p.get("message", str(p)) if isinstance(p, dict) else str(p) for p in report.get("problems") or []] + \
           [f"{b['entry'] if 'entry' in b else 'view ' + str(b.get('view'))}: {b.get('why')}"
            for b in report.get("back") or []]


def done(result, what):
    code, report = result
    if code != 0:
        raise CaseError(f"{what}: " + "; ".join(messages(report) or [f"exit {code}"]))
    return report


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return path


def prepared(run):
    path = os.path.join(run, PREPARED)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        raise CaseError(f"{path} not found: prepare the run first (evaluate.py prepare CASE RUN)") from None


# -- prepare

def prepare(case, run, quiet=False):
    """The agents' folder, RUN/work: the example model (with the case's additions), the texts, and a register
    started on them; and RUN/prepared.json, the IRIs expected, beside it."""
    problems = case_problems(case)
    if problems:
        raise CaseError("the case has problems:\n  " + "\n  ".join(problems))
    if os.path.exists(run) and os.listdir(run):
        raise CaseError(f"{run} is not empty: give a new folder for the run")
    work = os.path.join(run, WORK)
    os.makedirs(os.path.join(work, "texts"), exist_ok=True)
    model = os.path.join(work, os.path.basename(MODEL))
    shutil.copyfile(MODEL, model)
    keys = {}
    if case.model_spec:
        report = done(la_model("add", model, os.path.join(case.folder, case.model_spec),
                               "--outdir", os.path.join(run, "prepare"), "--write", "--no-fix"), "the case's model_spec")
        keys = {x["key"]: x["iri"] for x in report.get("elements", []) + report.get("relationships", []) if x.get("key")}
    iris, problems = expected_iris(case, model, keys)
    if problems:
        raise CaseError("the case does not agree with its model:\n  " + "\n  ".join(problems))
    argv = ["register", "init", model, os.path.join(work, REGISTER)]
    for s in case.sources:
        text = os.path.join(work, "texts", os.path.basename(s["file"]))
        shutil.copyfile(os.path.join(case.folder, s["file"]), text)
        argv += ["--source", text, s["iri"]]
    done(la_model(*argv), "register init")
    write_json(os.path.join(run, PREPARED), {"case": case.name, "model": os.path.relpath(model, run),
                                             "register": os.path.join(WORK, REGISTER), "keys": keys, "iris": iris})
    if not quiet:
        print(f"prepared: {run}, for the case {case.name} ({case.title})")
        print(f"  the agents' folder: {work}; give them nothing else of {run}")
        print(f"  model:    {model}")
        for i, s in enumerate(case.sources, 1):
            print(f"  s{i}:       {os.path.join(work, 'texts', os.path.basename(s['file']))}")
        print(f"  register: {os.path.join(work, REGISTER)}, started")
        print("next: the run from its step 2, segment (references/pipeline.md); after the review,")
        print(f"  python3 eval/evaluate.py answer {case.folder} {run}, or a person's answers;")
        print(f"  python3 eval/evaluate.py score {case.folder} {run}")
    return iris


def expected_iris(case, model_path, keys):
    """The IRI of each element and relationship of the case the model has: ({"elements": {name: IRI},
    "relationships": {label: IRI}}, problems)."""
    contents = Contents(ModelFile(model_path))
    out, problems = {"elements": {}, "relationships": {}}, []
    for el in case.elements:
        b = el.get("binding", "new")
        if isinstance(b, dict):
            if b.get("existing") not in keys:
                problems.append(f"element {el['name']!r}: no element of the model_spec has the key {b.get('existing')!r}")
            else:
                out["elements"][el["name"]] = keys[b["existing"]]
        elif b == "existing":
            found = [e["iri"] for e in contents.elements
                     if norm(e["label"] or "") == norm(el["name"]) and type_key(e["type"]) == type_key(el.get("type"))]
            if len(found) != 1:
                problems.append(f"element {el['name']!r}: the model has {len(found)} {el.get('type')} of the name; "
                                "binding: {existing: KEY} says which, by a key of the model_spec")
            else:
                out["elements"][el["name"]] = found[0]
        elif b != "new":
            problems.append(f"element {el['name']!r}: binding is new, existing or {{existing: KEY}}")
    for r in case.relationships:
        ends = tuple(out["elements"].get(case.elements[i]["name"]) if i is not None else None for i in case.ends(r))
        same = [x["iri"] for x in contents.relationships
                if None not in ends and type_key(x["type"]) == type_key(r["type"]) and (x["source"], x["target"]) == ends]
        if r.get("binding", "new") == "existing":
            if len(same) != 1:
                problems.append(f"relationship {label(r)!r}: the model has {len(same)} of them")
            else:
                out["relationships"][label(r)] = same[0]
        elif same:
            problems.append(f"relationship {label(r)!r}: the model has it: binding: existing")
    return out, problems


# -- which entry is which of the case's things

class Match:
    """Which of the case's things each entry of a register is, and what the case says it is.

    An element entry is the case's element that goes by its name, else by another of its names; an
    element entry that the case leaves out is matched by name too. A relationship entry is the
    case's of its type between the elements its ends are. A left-out entry is the case's of its
    name; else the case's element of its name, written as left out; else the case's left-out whose
    quotes share the most words in a row with its own.

    Given the model's contents, an entry the case does not have may be the model's: an element of its
    name and type, the only one, or a relationship of its type between elements the model has.
    """

    def __init__(self, case, entries, iris=None, contents=None):
        self.case, self.iris = case, iris or {"elements": {}, "relationships": {}}
        self.entries = [e for e in entries if isinstance(e, dict)]
        self.by_id = {e.get("id"): e for e in self.entries}
        self.element, self.element_left_out = {}, {}  # entry id -> index of the case's element, or left-out
        self.relationship, self.other_type = {}, {}  # entry id -> index of the case's relationship
        self.left_out = {}  # left-out entry id -> index of the case's left-out
        self.written_left_out = {}  # left-out entry id -> index of the case's element it names
        self.in_model = {}  # entry id -> IRI: an entry the case does not have, of the model's element or relationship
        for e in self.of("element"):
            own, mine = norm(e.get("name", "")), keys_of(e)
            hits = ([i for i, el in enumerate(case.elements) if own in keys_of(el)]
                    or [i for i, el in enumerate(case.elements) if mine & keys_of(el)])
            if hits:
                self.element[e["id"]] = hits[0]
                continue
            hits = [i for i, x in enumerate(case.left_out) if norm(x["name"]) in mine]
            if hits:
                self.element_left_out[e["id"]] = hits[0]
        for e in self.of("relationship"):
            ends = (self.element.get(e.get("from")), self.element.get(e.get("to")))
            if None in ends:
                continue
            for i, r in enumerate(case.relationships):
                if case.ends(r) == ends:
                    if type_key(r["type"]) == type_key(e.get("type")):
                        self.relationship[e["id"]] = i
                        self.other_type.pop(e["id"], None)
                        break
                    self.other_type.setdefault(e["id"], i)
        for e in self.of("left-out"):
            own = norm(e.get("name", ""))
            hits = [i for i, x in enumerate(case.left_out) if norm(x["name"]) == own]
            if not hits and case.element_named(e.get("name", "")) is not None:
                self.written_left_out[e["id"]] = case.element_named(e["name"])
                continue
            if not hits:
                best = max(((meet(e, x), i) for i, x in enumerate(case.left_out)), default=(0, None))
                hits = [best[1]] if best[0] else []
            if hits:
                self.left_out[e["id"]] = hits[0]
        if contents is not None:
            self._the_models(contents)

    def _the_models(self, contents):
        """The entries the case does not have that are the model's, as the list of the same name and type finds
        them: an element of the entry's name and type, the only one; a relationship of its type between its ends."""
        iri = {}  # element entry id -> the model's element it is
        for e in self.of("element"):
            eid = e["id"]
            if eid in self.element:
                iri[eid] = self.iris["elements"].get(self.case.elements[self.element[eid]]["name"])
            elif eid not in self.element_left_out:
                same = [x["iri"] for x in contents.elements if norm(x["label"] or "") == norm(e.get("name", ""))
                        and type_key(x["type"]) == type_key(e.get("type"))]
                if len(same) == 1:
                    iri[eid] = self.in_model[eid] = same[0]
        for e in self.of("relationship"):
            ends = (iri.get(e.get("from")), iri.get(e.get("to")))
            if e["id"] in self.relationship or e["id"] in self.other_type or None in ends:
                continue
            same = [x["iri"] for x in contents.relationships
                    if type_key(x["type"]) == type_key(e.get("type")) and (x["source"], x["target"]) == ends]
            if len(same) == 1:
                self.in_model[e["id"]] = same[0]

    def adds_nothing(self, e):
        """An entry the case does not have whose element or relationship the model has, and not marked removed."""
        return e.get("id") in self.in_model and not e.get("removed")

    def goes_with_a_removal(self, e):
        """A relationship the model has, marked removed, with an end the case removes: it goes with that element,
        so the case need not have it, and the mark is right."""
        return (e.get("kind") == "relationship" and bool(e.get("removed")) and e.get("id") in self.in_model
                and any(self.case.elements[self.element[x]].get("removed")
                        for x in (e.get("from"), e.get("to")) if x in self.element))

    def of(self, kind):
        return [e for e in self.entries if e.get("kind") == kind]

    def found(self, kind):
        """{index of the case's thing: [the entries that are it]}."""
        matched = {"element": self.element, "relationship": self.relationship, "left-out": self.left_out}[kind]
        out = {}
        for e in self.of(kind):
            if e.get("id") in matched:
                out.setdefault(matched[e["id"]], []).append(e["id"])
        return out

    def wanted(self, e):
        """What the case says an element or relationship entry is: ("existing", IRI), ("new", None) or
        ("left-out", why). An entry it does not have is left out, unless it is the model's and adds nothing,
        or goes with what the case removes: then it is the model's."""
        eid = e.get("id")
        if eid in self.element:
            iri = self.iris["elements"].get(self.case.elements[self.element[eid]]["name"])
            return ("existing", iri) if iri else ("new", None)
        if eid in self.relationship:
            iri = self.iris["relationships"].get(label(self.case.relationships[self.relationship[eid]]))
            return ("existing", iri) if iri else ("new", None)
        if eid in self.element_left_out:
            return "left-out", self.case.left_out[self.element_left_out[eid]].get("reason") or NOT_EXPECTED
        if self.adds_nothing(e) or self.goes_with_a_removal(e):
            return "existing", self.in_model[eid]
        return "left-out", NOT_EXPECTED

    def agrees(self, e):
        """Whether an entry is bound as the case says. One that is the model's, which the case does not have,
        may be left out as well: the model is the same either way."""
        want = self.wanted(e)
        return agrees(e, want) or (want[0] == "existing" and e.get("id") in self.in_model
                                   and state_of(e) == "left-out")

    def unmerged(self, skip=()):
        """Two entries of one kind that are one of the case's things, the first in the register first: (keep,
        gone), or None. Elements come first: making them one makes the relationships between them one too."""
        for kind in ("element", "relationship"):
            for ids in self.found(kind).values():
                for gone in ids[1:]:
                    keep = self.by_id[ids[0]]
                    if kind == "relationship" and (keep.get("from"), keep.get("to")) != \
                            (self.by_id[gone].get("from"), self.by_id[gone].get("to")):
                        continue
                    if (ids[0], gone) not in skip:
                        return ids[0], gone
        return None


def binding_of(e):
    return e.get("binding") if isinstance(e.get("binding"), dict) else {}


def state_of(e):
    """An entry's state as `register spec` reads it: a relationship no one answered for is added as new, unless
    the text removes it or only implies it."""
    state = binding_of(e).get("state", "unresolved")
    return "new" if (e.get("kind") == "relationship" and state == "unresolved" and not e.get("removed")
                     and not inferred(e)) else state


def agrees(e, want):
    state = state_of(e)
    return state == want[0] and (state != "existing" or binding_of(e).get("iri") == want[1])


# -- the answers

def answer(case, run, quiet=False):
    """The person's answers as the case gives them, written with `register bind`: one entry for each thing,
    an element of the case's written as left out modelled, the list of the same name and type accepted,
    every other entry decided, and a rule's binding the case disagrees with corrected. The register as it
    was before is kept, for the score of the extraction."""
    prep = prepared(run)
    model, path = os.path.join(run, prep["model"]), os.path.join(run, prep["register"])
    contents = Contents(ModelFile(model))
    if not os.path.exists(os.path.join(run, EXTRACTED)):
        shutil.copyfile(path, os.path.join(run, EXTRACTED))
    log, corrected, failed = [], [], []

    def bind(*argv):
        code, out = la_model("register", "bind", model, path, *argv)
        log.append({"answer": " ".join(str(a) for a in argv), "done": out.get("done") or [],
                    "problems": messages(out)})
        if code:
            failed.append(log[-1])
        return code == 0

    tried = set()
    while True:  # one entry for each thing
        pair = Match(case, Register(path).entries).unmerged(tried)
        if pair is None:
            break
        tried.add(pair)
        if not bind(pair[0], "--same", pair[1]):
            bind(pair[1], "--unresolved") and bind(pair[0], "--same", pair[1])
    reg = Register(path)
    pairs = {tuple(sorted((e["id"], o))) for e in reg.entries for o in e.get("possibly_same_as") or []
             if reg.entry(o) is not None}
    for a, b in sorted(pairs):  # what is still marked is two things to the case
        bind(a, "--not-same", b)
    m = Match(case, Register(path).entries)
    found = set(m.found("element"))
    for eid, i in m.written_left_out.items():  # an element the case has, and no element entry is: modelled
        if i not in found:
            found.add(i)
            iri = prep["iris"]["elements"].get(case.elements[i]["name"])
            bind(eid, *(["--existing", iri] if iri else ["--new", "--type", case.elements[i]["type"]]))
    report = done(la_model("register", "review", model, path), "register review")
    if report.get("exact") or report.get("exact_relationships"):
        bind("--exact")  # the list accepted; what the case disagrees with is corrected below
    m = Match(case, Register(path).entries, prep["iris"], contents)
    for kind in ("element", "relationship"):
        for e in m.of(kind):
            have, want = binding_of(e), m.wanted(e)
            if m.agrees(e):
                continue
            if have.get("state", "unresolved") != "unresolved":
                corrected.append({"entry": e["id"], "by": have.get("by"), "was": have.get("state"),
                                  "iri": have.get("iri"), "now": want[0],
                                  "the_case_has_it": e["id"] in m.element or e["id"] in m.relationship})
            if want[0] == "new" and e.get("removed"):  # bind refuses: the person takes the mark out of the register
                reg = Register(path)
                reg.entry(e["id"]).pop("removed")
                reg.save()
                log.append({"answer": f"{e['id']}: \"removed\" taken out", "done": [], "problems": []})
            bind(e["id"], *(["--existing", want[1]] if want[0] == "existing" else
                             ["--new"] if want[0] == "new" else ["--left-out", want[1]]))
    old = {}
    if os.path.exists(os.path.join(run, ANSWERS)):
        with open(os.path.join(run, ANSWERS), encoding="utf-8") as f:
            old = json.load(f)
    write_json(os.path.join(run, ANSWERS), {"case": case.name, "answers": (old.get("answers") or []) + log,
                                            "corrected": (old.get("corrected") or []) + corrected})
    _, checked = la_model("register", "check", model, path)
    if not quiet:
        mine = sum(c["the_case_has_it"] for c in corrected)
        print(f"answers: {len(log)}; {mine} corrected a binding of the case's, {len(corrected) - mine} undid a binding of "
              f"an entry the case does not have; written: {os.path.join(run, ANSWERS)}")
        for f in failed:
            print(f"  refused: {f['answer']}: {'; '.join(f['problems'])}")
        print("the register is ready for register spec" if checked.get("ready") else
              f"the register is not ready: {len(checked.get('problems') or [])} problems, "
              f"{len(checked.get('open') or [])} open (register check lists them)")
    return {"answers": log, "corrected": corrected, "failed": failed, "ready": bool(checked.get("ready"))}


# -- the oracle

def oracle(case, run, quiet=False):
    """The register the case describes, made as a run makes one: its entries and views imported, located, every
    other line said to hold nothing to record, then answered. It must be ready, and score in full."""
    prep = prepared(run)
    model, path = os.path.join(run, prep["model"]), os.path.join(run, prep["register"])
    if Register(path).entries:
        raise CaseError(f"{path} has entries: the oracle starts on the register prepare started")

    def evidence(item, origin="source-explicit"):
        return [{"source": sid, "quote": text, "origin": origin} for sid, text in item["quotes"]]

    entries = []
    for i, el in enumerate(case.elements, 1):
        e = {"id": f"e{i}", "kind": "element", "name": el["name"]}
        e.update({k: copy.deepcopy(el[k]) for k in ("names", "type", "types_considered", "removed") if el.get(k)})
        entries.append({**e, "evidence": evidence(el)})
    for i, r in enumerate(case.relationships, 1):
        a, b = case.ends(r)
        entries.append({"id": f"r{i}", "kind": "relationship", "type": r["type"], "from": f"e{a + 1}",
                        "to": f"e{b + 1}", **({"removed": True} if r.get("removed") else {}),
                        "evidence": evidence(r, r.get("origin", "source-explicit"))})
    for i, x in enumerate(case.left_out, 1):
        entries.append({"id": f"x{i}", "kind": "left-out", "name": x["name"], "reason": x["reason"],
                        "evidence": evidence(x)})
    views = []
    for v in case.views:
        shown = [f"e{case.element_named(n) + 1}" for n in v["shows"]]
        views.append({"name": v["name"], "entries": shown + [e["id"] for e in entries if e["kind"] == "relationship"
                                                             and e["from"] in shown and e["to"] in shown
                                                             and not e.get("removed")]})
        if v["quotes"]:
            views[-1]["evidence"] = evidence(v)
    folder = os.path.join(os.path.dirname(path), "candidates")  # where the agents write theirs
    os.makedirs(folder, exist_ok=True)
    done(la_model("register", "import", path, write_json(os.path.join(folder, "oracle.json"),
                                                         {"entries": entries, "views": views})), "register import")
    done(la_model("register", "locate", path), "register locate")
    rest = [{"source": r["source"], "lines": [a, b], "status": "no-record"}
            for r in coverage(Register(path)) for a, b in r["not_covered"]]
    if rest:
        done(la_model("register", "import", path,
                      write_json(os.path.join(folder, "oracle-lines.json"), {"coverage": rest})), "register import")
    answered = answer(case, run, quiet=True)
    _, checked = la_model("register", "check", model, path)
    if not checked.get("ready") or answered["failed"]:
        raise CaseError("the oracle's register is not ready: " + "; ".join(
            messages(checked) + [m.get("message", "") for m in checked.get("open") or []] +
            [f"{f['answer']}: {'; '.join(f['problems'])}" for f in answered["failed"]]))
    if not quiet:
        print(f"the oracle's register: {path}, ready; answers: {len(answered['answers'])}")
        print(f"next: python3 eval/evaluate.py score {case.folder} {run}")
    return answered


# -- the score

def score(case, run, quiet=False):
    """The register against the case. What was extracted is read from the register as it was before the
    answers, when `answer` kept it; the rest from the register as it is."""
    prep = prepared(run)
    model, path = os.path.join(run, prep["model"]), os.path.join(run, prep["register"])
    reg, contents = Register(path), Contents(ModelFile(model))
    first = Register(os.path.join(run, EXTRACTED)) if os.path.exists(os.path.join(run, EXTRACTED)) else reg
    m0, m = Match(case, first.entries, prep["iris"], contents), Match(case, reg.entries, prep["iris"], contents)
    out = {"case": case.name, "title": case.title, "register": path, "extraction": first.path,
           "elements": _elements(case, m0), "types": _types(case, m0), "relationships": _relationships(case, m0),
           "left_out": _left_out(case, m0), "removals": _removals(case, m0), "quotes": _quotes(reg),
           "coverage": _coverage(reg),
           "views": _views(case, reg, m), "candidates": _candidates(case, m, prep),
           "bindings": _bindings(m, m0 if first is not reg else None)}
    if os.path.exists(os.path.join(run, ANSWERS)):
        with open(os.path.join(run, ANSWERS), encoding="utf-8") as f:
            answers = json.load(f)
        undone = answers.get("corrected") or []
        out["answers"] = {"given": len(answers.get("answers") or []),
                          "entries": len(m.of("element")) + len(m.of("relationship")),
                          "corrected": sum(bool(c.get("the_case_has_it")) for c in undone),
                          "undone": sum(not c.get("the_case_has_it") for c in undone)}
    _, checked = la_model("register", "check", model, path)
    out["check"] = {"ready": bool(checked.get("ready")), "problems": len(checked.get("problems") or []),
                    "open": len(checked.get("open") or [])}
    write_json(os.path.join(run, SCORE), out)
    if not quiet:
        print(report(out))
        print(f"written: {os.path.join(run, SCORE)}")
    return out


def _elements(case, m):
    entries, found = m.of("element"), m.found("element")
    others = [e for e in entries if e["id"] not in m.element and e["id"] not in m.element_left_out]
    return {"expected": len(case.elements), "entries": len(entries), "found": len(found),
            "right": len(m.element), "recall": ratio(len(found), len(case.elements)),
            "precision": ratio(len(m.element), len(entries)),
            "missed": [el["name"] for i, el in enumerate(case.elements) if i not in found],
            "extra": [f"{e.get('name')} ({e['id']})" for e in others if not m.adds_nothing(e)],
            "extra_in_the_model": [f"{e.get('name')} ({e['id']})" for e in others if m.adds_nothing(e)],
            "left_out_by_the_case": [f"{e.get('name')} ({e['id']}): {case.left_out[i].get('reason')}"
                                     for e in entries for i in [m.element_left_out.get(e["id"])] if i is not None],
            "written_left_out": [f"{e.get('name')} ({e['id']})" for e in m.of("left-out") if e["id"] in m.written_left_out],
            "several_entries": [ids for ids in found.values() if len(ids) > 1]}


def _types(case, m):
    pairs = [(e, case.elements[m.element[e["id"]]]) for e in m.of("element") if e["id"] in m.element]
    wrong = [{"entry": e["id"], "name": e.get("name"), "type": e.get("type"), "expected": x["type"]}
             for e, x in pairs if type_key(e.get("type")) != type_key(x["type"])]
    doubt = [(e, x) for e, x in pairs if x.get("types_considered")]
    seen = [1 for e, x in doubt  # the same types weighed: the case's, and those it considered
            if {type_key(t) for t in [x["type"], *x["types_considered"]]}
            <= {type_key(t) for t in [e.get("type"), *(e.get("types_considered") or [])]}]
    return {"compared": len(pairs), "right": len(pairs) - len(wrong), "accuracy": ratio(len(pairs) - len(wrong), len(pairs)),
            "wrong": wrong, "in_doubt": len(doubt), "doubt_recorded": len(seen)}


def _relationships(case, m):
    entries, found = m.of("relationship"), m.found("relationship")

    def said(e):
        names = {x: m.by_id.get(e.get(x), {}).get("name", e.get(x)) for x in ("from", "to")}
        return f"{e.get('type')} {names['from']} → {names['to']} ({e.get('id')})"

    inferred = [i for i, r in enumerate(case.relationships) if r.get("origin") == "inference"]
    marked = [i for i in inferred if any(any(ev.get("origin") == "inference" for ev in m.by_id[eid].get("evidence") or [])
                                         for eid in found.get(i, []))]
    others = [e for e in entries if e["id"] not in m.relationship and e["id"] not in m.other_type]
    gone = {e["id"] for e in others if m.goes_with_a_removal(e)}  # neither expected nor wrong: out of the precision
    return {"expected": len(case.relationships), "entries": len(entries), "found": len(found),
            "right": len(m.relationship), "recall": ratio(len(found), len(case.relationships)),
            "precision": ratio(len(m.relationship), len(entries) - len(gone)),
            "missed": [label(r) for i, r in enumerate(case.relationships) if i not in found],
            "extra": [said(e) for e in others if not m.adds_nothing(e) and e["id"] not in gone],
            "extra_in_the_model": [said(e) for e in others if m.adds_nothing(e)],
            "with_a_removed_end": [said(e) for e in others if e["id"] in gone],
            "other_type": [f"{said(e)}: the case's is {case.relationships[m.other_type[e['id']]]['type']}"
                           for e in entries if e["id"] in m.other_type],
            "inferred": len(inferred), "inference_marked": len(marked)}


def _left_out(case, m):
    found = m.found("left-out")
    return {"expected": len(case.left_out), "entries": len(m.of("left-out")), "found": len(found),
            "recall": ratio(len(found), len(case.left_out)),
            "missed": [x["name"] for i, x in enumerate(case.left_out) if i not in found],
            "as_elements": sorted({case.left_out[i]["name"] for i in m.element_left_out.values()})}


def _removals(case, m):
    """What the case says goes, and the entries marked removed: those of it, the model's relationships that go
    with an element of it, and the others."""
    wanted, marked, missed = 0, 0, []
    for kind, items in (("element", case.elements), ("relationship", case.relationships)):
        found = m.found(kind)
        for i, x in enumerate(items):
            if x.get("removed"):
                wanted += 1
                if any(m.by_id[eid].get("removed") for eid in found.get(i, [])):
                    marked += 1
                else:
                    missed.append(x.get("name") or label(x))

    def removes(e):
        if e["id"] in m.element:
            return bool(case.elements[m.element[e["id"]]].get("removed"))
        return (e["id"] in m.relationship and bool(case.relationships[m.relationship[e["id"]]].get("removed"))
                or m.goes_with_a_removal(e))
    wrong = [f"{e.get('name') or e.get('type')} ({e['id']})" for e in m.of("element") + m.of("relationship")
             if e.get("removed") and not removes(e)]
    return {"expected": wanted, "marked": marked, "missed": missed, "not_removed_by_the_case": wrong}


def _quotes(reg):
    evidence = [ev for e in reg.entries for ev in e.get("evidence") or [] if isinstance(ev, dict)]
    return {"quotes": len(evidence), "located": sum(isinstance(ev.get("selector"), dict) for ev in evidence),
            "inference": sum(ev.get("origin") == "inference" for ev in evidence)}


def _coverage(reg):
    rows = coverage(reg)

    def count(key):
        return sum(b - a + 1 for r in rows for a, b in r[key])
    return {"lines": sum(r["counted"] for r in rows), "used": count("used"), "no_record": count("no-record"),
            "omitted": count("omitted"), "unresolved": count("unresolved"), "not_covered": count("not_covered")}


def _views(case, reg, m):
    found, shows, shown, missed, asked, quoted = 0, 0, 0, [], 0, 0
    for v in case.views:
        wanted = {case.element_named(n) for n in v["shows"]}
        shows += len(wanted)
        asked += bool(v["quotes"])
        has = [({m.element[x] for x in w.get("entries") or [] if x in m.element}, norm(w.get("name", "")) == norm(v["name"]),
                bool(w.get("evidence"))) for w in reg.views]
        # The view of the name, else the one that shows the most of it, if at least half.
        best = max(((len(wanted & h), named, q) for h, named, q in has), key=lambda x: (x[1], x[0]),
                   default=(0, False, False))
        if best[1] or 2 * best[0] >= len(wanted) > 0:
            found += 1
            shown += best[0]
            quoted += bool(v["quotes"]) and best[2]
        else:
            missed.append(v["name"])
    return {"expected": len(case.views), "proposed": len(reg.views), "found": found, "shows": shows, "shown": shown,
            "asked": asked, "quoted": quoted, "missed": missed}


def _candidates(case, m, prep):
    listed_first, listed, not_listed, not_reviewed = 0, 0, [], []
    for i, el in enumerate(case.elements):
        iri, ids = prep["iris"]["elements"].get(el["name"]), m.found("element").get(i)
        if not iri or not ids:
            continue
        candidates = binding_of(m.by_id[ids[0]]).get("candidates")
        if candidates is None:
            not_reviewed.append(el["name"])
        elif iri not in candidates[:5]:
            not_listed.append(el["name"])
        else:
            listed += 1
            listed_first += candidates[0] == iri
    reviewed = listed + len(not_listed)
    return {"existing": reviewed, "first": listed_first, "within_5": listed,
            "recall_at_1": ratio(listed_first, reviewed), "recall_at_5": ratio(listed, reviewed),
            "not_listed": not_listed, "not_reviewed": not_reviewed}


def _bindings(m, before=None):
    right, wrong, undecided, by_rule, wrong_by_rule = 0, [], [], 0, 0
    for e in m.of("element") + m.of("relationship"):
        have, state = binding_of(e), state_of(e)
        # A relationship no one answered for follows its ends: it is not known before they are decided.
        if state == "unresolved" or e.get("kind") == "relationship" and have.get("state", "unresolved") == "unresolved" \
                and any(state_of(m.by_id.get(e.get(side), {})) == "unresolved" for side in ("from", "to")):
            undecided.append(e["id"])
            continue
        want = m.wanted(e)
        ok = m.agrees(e)
        right += ok
        if not ok:
            wrong.append(f"{e['id']}: {state}{' ' + have['iri'] if have.get('iri') else ''}; the case: "
                         f"{want[0]}{' ' + want[1] if want[1] else ''}")
        if have.get("by") == "rule":
            by_rule += 1
            wrong_by_rule += not ok
    out = {"right": right, "wrong": wrong, "undecided": undecided, "by_rule": by_rule, "wrong_by_rule": wrong_by_rule}
    if before is not None:  # what was bound before the person answered: by rule, or by someone else than the person
        bound = [binding_of(e) for e in before.of("element") + before.of("relationship")
                 if binding_of(e).get("state", "unresolved") != "unresolved"]
        out["before_the_answers"] = {"by_rule": sum(b.get("by") == "rule" for b in bound),
                                     "otherwise": sum(b.get("by") != "rule" for b in bound)}
    return out


def report(s):
    """A score as a person reads it."""
    def pct(x):
        return "–" if x is None else f"{x:.2f}"

    el, rel, lo, ty, rm = s["elements"], s["relationships"], s["left_out"], s["types"], s["removals"]
    q, cov, v, c, b = s["quotes"], s["coverage"], s["views"], s["candidates"], s["bindings"]
    lines = [f"case: {s['case']}, {s['title']}", f"register: {s['register']}"]
    if s["extraction"] != s["register"]:
        lines.append(f"extraction read from: {s['extraction']}, the register before the answers")
    lines += ["",
              f"{'':16}{'found':>7}{'expected':>10}{'entries':>9}{'recall':>8}{'precision':>11}",
              f"{'elements':16}{el['found']:>7}{el['expected']:>10}{el['entries']:>9}{pct(el['recall']):>8}"
              f"{pct(el['precision']):>11}",
              f"{'relationships':16}{rel['found']:>7}{rel['expected']:>10}{rel['entries']:>9}{pct(rel['recall']):>8}"
              f"{pct(rel['precision']):>11}",
              f"{'left out':16}{lo['found']:>7}{lo['expected']:>10}{lo['entries']:>9}{pct(lo['recall']):>8}",
              ""]
    if rm["expected"] or rm["not_removed_by_the_case"]:
        lines.append(f"removals marked: {rm['marked']} of {rm['expected']}; marked removed, and the case does not "
                     f"remove them: {len(rm['not_removed_by_the_case'])}")
    lines += [f"types right: {ty['right']} of {ty['compared']}; types in doubt recorded: {ty['doubt_recorded']} of "
              f"{ty['in_doubt']}; inferences marked: {rel['inference_marked']} of {rel['inferred']}",
              f"quotes located: {q['located']} of {q['quotes']}; lines not accounted for: {cov['not_covered']} of "
              f"{cov['lines']} (used {cov['used']}, nothing to record {cov['no_record']}, omitted {cov['omitted']}, "
              f"unresolved {cov['unresolved']})",
              (f"views: {v['found']} of {v['expected']} found ({v['proposed']} proposed), showing {v['shown']} of "
               f"{v['shows']} of their elements; {v['quoted']} of the {v['asked']} the text asks for with its quote"
               if v["expected"] else
               f"views: none expected, {v['proposed']} proposed"),
              f"candidates: the model's element listed first for {c['first']} of {c['existing']}, among the first "
              f"five for {c['within_5']}",
              f"bindings: {b['right']} as the case says, {len(b['wrong'])} not, {len(b['undecided'])} to decide; "
              f"by rule {b['by_rule']}, {b['wrong_by_rule']} of them not as the case says"]
    if "before_the_answers" in b:
        lines.append(f"bound before the answers: {b['before_the_answers']['by_rule']} by rule, "
                     f"{b['before_the_answers']['otherwise']} otherwise")
    if "answers" in s:
        a = s["answers"]
        lines.append(f"answers: {a['given']} for {a['entries']} entries; {a['corrected']} corrected a binding of the "
                     f"case's, {a['undone']} undid a binding of an entry the case does not have")
    ch = s["check"]
    lines.append("check: ready for register spec" if ch["ready"] else
                 f"check: not ready, {ch['problems']} problems, {ch['open']} open")
    details = [("elements missed", el["missed"]), ("elements extra", el["extra"]),
               ("elements extra the model has: they add nothing", el["extra_in_the_model"]),
               ("elements the case leaves out", el["left_out_by_the_case"]),
               ("elements written as left out", el["written_left_out"]),
               ("one element, several entries", [", ".join(ids) for ids in el["several_entries"]]),
               ("types", [f"{w['name']} ({w['entry']}): {w['type']}, the case's {w['expected']}" for w in ty["wrong"]]),
               ("relationships missed", rel["missed"]), ("relationships extra", rel["extra"]),
               ("relationships extra the model has: they add nothing", rel["extra_in_the_model"]),
               ("the model's relationships marked removed with an element the case removes", rel["with_a_removed_end"]),
               ("relationships of another type", rel["other_type"]), ("left out, missed", lo["missed"]),
               ("removals not marked", rm["missed"]), ("marked removed, not by the case", rm["not_removed_by_the_case"]),
               ("left out, written as elements", lo["as_elements"]), ("views missed", v["missed"]),
               ("candidates: the model's element not listed", c["not_listed"]),
               ("candidates: not reviewed", c["not_reviewed"]), ("bindings not as the case says", b["wrong"]),
               ("to decide", b["undecided"])]
    for title, items in details:
        if items:
            lines += ["", f"{title}:"] + [f"  - {x}" for x in items]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(prog="evaluate.py", description="The evaluation of la-model register.")
    sub = p.add_subparsers(dest="command", required=True)
    for name, what in (("prepare", "a new folder for a run: the case's model and texts, and a register started"),
                       ("oracle", "the register the case describes, made with the commands and answered"),
                       ("answer", "the answers the case gives, written with register bind"),
                       ("score", "the register against the case")):
        s = sub.add_parser(name, help=what)
        s.add_argument("case", help="a folder of eval/cases")
        s.add_argument("run", help="the run's folder")
    a = p.parse_args(argv)
    try:
        case = Case(a.case)
        result = {"prepare": prepare, "oracle": oracle, "answer": answer, "score": score}[a.command](case, a.run)
    except CaseError as e:
        print(f"evaluate.py {a.command}: {e}", file=sys.stderr)
        return 2
    return 1 if a.command == "answer" and result["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
