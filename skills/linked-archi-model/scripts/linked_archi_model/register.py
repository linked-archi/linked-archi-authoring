"""A register of what long texts name, for a person to confirm before a model changes: `la-model register`.

A long text (a meeting's transcript, its minutes, a set of decision records) is read by agents in
parts. What they find goes into one register, `register.json`, in the folder of the run:

  model    the IRI of the model the register is for
  sources  the texts read: an id, an IRI, the file (relative to the register), its SHA-256 and
           media type, and how its lines are accounted for (`coverage`)
  entries  what the texts name, each with the quotes that say it (`evidence`):
             element       a name, the other names the text uses, a type, the types considered,
                           a definition, a folder, a binding, and the entries it is possibly the same as
             relationship  a type, the types considered, `from` and `to` as entries, a definition, a
                           binding
             left-out      a reason: a person, a team, an action, a decision for the meeting's record
           An element or relationship the text says goes is `removed`: the model's, which a person
           removes in la-gram; the commands add to a model and never remove from it.
  views    the views a person may want: a name, the entries shown, a viewpoint, a folder, and the
           quotes where the text asks for it

A binding says what an element or relationship entry is: `unresolved`; `existing`, with the IRI of
the model's; `new`; or `left-out`, with a reason. It records who decided, `person`, or `rule` when a
person accepted a list of matches of the same name and type, and the candidates `resolve` listed.

Evidence is a quote of an entry or a view, as the source writes it, where it is (its `selector`:
`lines` counted from 1, both ends included; `characters` from 0, the end after the last; or `time`,
in seconds) and its origin: `source-explicit` when the text says it, `inference` when the reader
concluded it. Agents give the quotes; `register locate` finds their lines, so that no agent counts.

Every line of a source with text on it is accounted for: `used` by a quote, or marked `no-record`
(nothing for the model), `omitted` (with a reason) or `unresolved` (not understood). The commands
here read the sources and the register only; `register_check` reads the model too.
"""
import copy
import hashlib
import json
import os
import re

from . import COMMAND, __version__
from .findings import Finding, as_json, at
from .names import key
from .rdf import ModelError, check_iri
from .sources import Document, _squeeze

BIND = f"{COMMAND} register bind MODEL REGISTER"  # the answer a message suggests, as the review sheet writes it
SEGMENTS = "segments.json"
KINDS = ("element", "relationship", "left-out")
STATES = ("unresolved", "existing", "new", "left-out")
DECIDERS = ("person", "rule")
SELECTOR_KINDS = ("lines", "characters", "time")
ORIGINS = ("source-explicit", "inference")
COVERAGE = ("used", "no-record", "omitted", "unresolved")

TOP_KEYS = ("model", "sources", "entries", "views")
SOURCE_KEYS = ("id", "iri", "file", "sha256", "media_type", "coverage")
ENTRY_KEYS = {
    "element": ("id", "kind", "name", "names", "type", "types_considered", "definition", "folder", "removed",
                "evidence", "binding", "possibly_same_as", "merged"),
    "relationship": ("id", "kind", "type", "types_considered", "from", "to", "definition", "removed", "evidence",
                     "binding", "merged"),
    "left-out": ("id", "kind", "name", "evidence", "reason", "merged"),
}
ENTRY_ORDER = ("id", "kind", "name", "names", "type", "types_considered", "from", "to", "definition", "folder",
               "removed", "reason", "evidence", "binding", "possibly_same_as", "merged")
EVIDENCE_KEYS = ("source", "quote", "selector", "origin", "segment")
SELECTOR_KEYS = ("kind", "start", "end")
BINDING_KEYS = ("state", "iri", "by", "candidates", "reason")
VIEW_KEYS = ("name", "entries", "viewpoint", "folder", "evidence")
COVER_KEYS = ("lines", "status", "reason")
CANDIDATES_KEYS = ("segment", "entries", "views", "coverage")
MEDIA_TYPES = {".txt": "text/plain", ".text": "text/plain", ".log": "text/plain", ".md": "text/markdown",
               ".markdown": "text/markdown", ".vtt": "text/vtt", ".srt": "application/x-subrip"}
TIMED = ("text/vtt", "application/x-subrip")  # their cue numbers and timings are no text to account for

ID = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
WIDTH = 100  # a part of the file that fits in so many columns is written on one line


class Register:
    """A register file, read whole; `save` writes it back with its keys in their order."""

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.folder = os.path.dirname(self.path)
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except ValueError as e:
            raise ModelError(f"{path}: not JSON: {e}") from None
        if not isinstance(self.data, dict):
            raise ModelError(f"{path}: a register is a JSON object with model, sources, entries and views")
        self._docs, self._changed = {}, {}

    def _list(self, name):
        value = self.data.get(name)
        return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []

    @property
    def sources(self):
        return self._list("sources")

    @property
    def entries(self):
        return self._list("entries")

    @property
    def views(self):
        return self._list("views")

    def entry(self, eid):
        return next((e for e in self.entries if e.get("id") == eid), None)

    def source(self, sid):
        return next((s for s in self.sources if s.get("id") == sid), None)

    def file_of(self, source):
        return os.path.join(self.folder, str(source.get("file")))

    def document(self, source):
        """The source's file as text, read once (a sources.Document); ModelError when it cannot be read."""
        sid = source.get("id")
        if sid not in self._docs:
            path = self.file_of(source)
            if not os.path.isfile(path):
                raise ModelError(f"its file {source.get('file')} is not there (looked for {path})")
            self._docs[sid] = Document(str(source.get("iri") or ""), path)
        return self._docs[sid]

    def changed(self, source):
        """Whether the source's file differs from the one the register was started on."""
        sid = source.get("id")
        if sid not in self._changed:
            path = self.file_of(source)
            self._changed[sid] = os.path.isfile(path) and sha256(path) != source.get("sha256")
        return self._changed[sid]

    def readable(self, source):
        """The source's Document, or None when its file is missing, not text, or changed."""
        try:
            return None if self.changed(source) else self.document(source)
        except ModelError:
            return None

    def trial(self, data):
        """The register with other data, to check what a change would do: its sources read once for both, and
        never written."""
        other = copy.copy(self)
        other.data = data

        def never():
            raise ModelError("a trial of the register is never written")
        other.save = never
        return other

    def save(self):
        text = dump(normal(self.data)) + "\n"
        temporary = self.path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(temporary, self.path)


def dump(value, indent=0, column=None):
    """JSON as a person reads it: what fits in WIDTH columns on one line, the rest indented by 2."""
    column = indent if column is None else column
    flat = json.dumps(value, ensure_ascii=False)
    if not isinstance(value, (dict, list)) or not value or column + len(flat) < WIDTH:
        return flat
    pad, inner = " " * indent, " " * (indent + 2)
    if isinstance(value, dict):
        items = []
        for k, v in value.items():
            head = f"{inner}{json.dumps(k, ensure_ascii=False)}: "
            items.append(head + dump(v, indent + 2, len(head)))
        return "{\n" + ",\n".join(items) + f"\n{pad}}}"
    return "[\n" + ",\n".join(f"{inner}{dump(v, indent + 2)}" for v in value) + f"\n{pad}]"


def _ordered(d, keys):
    return {**{k: d[k] for k in keys if k in d}, **{k: v for k, v in d.items() if k not in keys}}


def normal(data):
    """The register with its keys in one order, whatever wrote them: an entry's id and kind first, its binding
    last. What it orders is copied; the register's own objects stay as they are."""
    def each(items, keys, inner=lambda x: x):
        if not isinstance(items, list):
            return items
        return [inner(_ordered(x, keys)) if isinstance(x, dict) else x for x in items]

    def source(s):
        if "coverage" in s:
            s["coverage"] = each(s["coverage"], COVER_KEYS)
        return s

    def evidence(ev):
        if isinstance(ev.get("selector"), dict):
            ev["selector"] = _ordered(ev["selector"], SELECTOR_KEYS)
        return ev

    def entry(e):  # an entry, or a view
        if "evidence" in e:
            e["evidence"] = each(e["evidence"], EVIDENCE_KEYS, evidence)
        if isinstance(e.get("binding"), dict):
            e["binding"] = _ordered(e["binding"], BINDING_KEYS)
        return e

    out = _ordered(data, TOP_KEYS)
    for name, keys, inner in (("sources", SOURCE_KEYS, source), ("entries", ENTRY_ORDER, entry),
                              ("views", VIEW_KEYS, entry)):
        if name in out:
            out[name] = each(out[name], keys, inner)
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def media_type(path):
    return MEDIA_TYPES.get(os.path.splitext(path)[1].lower(), "text/plain")


def where(e):
    """How a finding names an entry: its id, and what it is about, `e3 (Order events)`."""
    eid = e.get("id") or "an entry without id"
    if e.get("kind") == "relationship":
        return f"{eid} ({e.get('from') or '?'} → {e.get('to') or '?'})"
    return f"{eid} ({e['name']})" if isinstance(e.get("name"), str) and e["name"].strip() else str(eid)


def view_where(v, n):
    """How a finding names a view: `view 1 (Order events)`."""
    return f"view {n}" + (f" ({v['name']})" if one_line(v.get("name")) else "")


def quoted(reg):
    """What holds quotes, entries then views: (how a finding names it, it, how locate's report names it)."""
    for e in reg.entries:
        yield where(e), e, {"entry": e.get("id")}
    for n, v in enumerate(reg.views, 1):
        yield view_where(v, n), v, {"view": v.get("name")}


def one_line(value):
    return isinstance(value, str) and bool(value.strip()) and "\n" not in value.strip()


def decided(e):
    """The state of an entry's binding: `unresolved` when it has none."""
    b = e.get("binding")
    return b.get("state", "unresolved") if isinstance(b, dict) else "unresolved"


def inferred(e):
    """Whether no quote states the entry: each is the reader's inference."""
    ev = e.get("evidence")
    return isinstance(ev, list) and bool(ev) and all(isinstance(x, dict) and x.get("origin") == "inference" for x in ev)


# -- starting a register: stage 1


def init(model, path, files, as_json=False):
    """`register init`: a register for the model and the sources, given as (file, IRI) pairs."""
    if os.path.exists(path):
        raise ModelError(f"{path} exists: a register is started once, in the folder of its run")
    folder = os.path.dirname(os.path.abspath(path))
    sources, docs = [], []
    for n, (file, iri) in enumerate(files, 1):
        iri = check_iri(str(iri).strip())
        if "#" in iri:
            raise ModelError(f"{iri}: a source's IRI is the document's, without a fragment; the register gives its parts")
        if not os.path.isfile(file):
            raise ModelError(f"{file} is not there")
        if any(s["iri"] == iri for s in sources) or any(os.path.abspath(d.path) == os.path.abspath(file) for d in docs):
            raise ModelError(f"{file} ({iri}) is given twice")
        docs.append(Document(iri, file))  # UTF-8 text, or ModelError
        sources.append({"id": f"s{n}", "iri": iri, "file": os.path.relpath(os.path.abspath(file), folder),
                        "sha256": sha256(file), "media_type": media_type(file), "coverage": []})
    if not sources:
        raise ModelError("a register reads one source at least: --source FILE IRI")
    os.makedirs(folder, exist_ok=True)
    data = {"model": model.model_iri, "sources": sources, "entries": [], "views": []}
    with open(path, "w", encoding="utf-8") as f:
        f.write(dump(data) + "\n")
    result = {"command": f"{COMMAND} register init", "version": __version__, "register": os.path.abspath(path),
              "model": model.model_iri, "exit": 0,
              "sources": [{"id": s["id"], "iri": s["iri"], "file": s["file"], "media_type": s["media_type"],
                           "lines": len(d.lines), "words": len(d.text.split())} for s, d in zip(sources, docs)]}
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    print(f"started {path} for {model.label(model.model_iri)} ({os.path.basename(model.path)})")
    for s in result["sources"]:
        print(f"  {s['id']} {s['file']} ({s['media_type']}, {s['lines']} lines, {s['words']:,} words): {s['iri']}")
    print(f"next: {COMMAND} register segment {path}")
    return 0


# -- the register's form


def validate(reg):
    """The register's form and references: ([Finding], the ids of entries too broken to check further)."""
    problems, broken = [], set()
    data = reg.data

    def problem(place, text, eid=None):
        problems.append(at(place, text))
        if eid:
            broken.add(eid)

    for k in sorted(set(data) - set(TOP_KEYS)):
        problems.append(Finding(f"unknown key {k!r}: a register has {', '.join(TOP_KEYS)}"))
    if not one_line(data.get("model")):
        problems.append(Finding("model: the IRI of the model the register is for"))
    for name in ("sources", "entries", "views"):
        if name in data and not isinstance(data[name], list):
            problems.append(Finding(f"{name} is a list"))
        elif isinstance(data.get(name), list) and any(not isinstance(x, dict) for x in data[name]):
            problems.append(Finding(f"{name}: each is a JSON object"))
    if not reg.sources:
        problems.append(Finding("sources: a register reads one source at least"))

    source_ids = set()
    for n, s in enumerate(reg.sources, 1):
        place = f"source {s.get('id') or n}"
        for k in sorted(set(s) - set(SOURCE_KEYS)):
            problem(place, f"unknown key {k!r}: a source has {', '.join(SOURCE_KEYS)}")
        if not isinstance(s.get("id"), str) or not ID.match(s["id"]):
            problem(place, "id: a letter, then letters, digits, '.', '_' or '-'")
        elif s["id"] in source_ids:
            problem(place, "another source has this id")
        else:
            source_ids.add(s["id"])
        try:
            iri = check_iri(str(s.get("iri") or "").strip())
            if "#" in iri:
                problem(place, "iri: the document's, without a fragment")
        except ModelError as e:
            problem(place, f"iri: {e}")
        if not one_line(s.get("file")):
            problem(place, "file: the document's file, relative to the register")
        elif not os.path.isfile(reg.file_of(s)):
            problem(place, f"its file {s['file']} is not there (looked for {reg.file_of(s)})")
        elif not isinstance(s.get("sha256"), str) or not SHA256.match(s["sha256"]):
            problem(place, "sha256: the SHA-256 of the file's bytes, as register init records it")
        elif reg.changed(s):
            problem(place, f"{s['file']} changed since the register was started (its SHA-256 differs): its quotes "
                           "and coverage no longer say where they are. Put the file back, or start a new run")
        else:
            try:
                reg.document(s)
            except ModelError as e:
                problem(place, str(e))
        if s.get("media_type") is not None and not one_line(s["media_type"]):
            problem(place, "media_type: such as text/plain or text/markdown")
        cover = s.get("coverage", [])
        if not isinstance(cover, list):
            problem(place, "coverage is a list of {lines: [first, last], status, reason}")
            cover = []
        for i, c in enumerate(cover, 1):
            why = _cover_problem(c)
            if why:
                problem(place, f"coverage {i}: {why}")

    entries, ids = reg.entries, {}
    for n, e in enumerate(entries, 1):
        eid = e.get("id")
        if not isinstance(eid, str) or not ID.match(eid):
            problem(f"entry {n}", "id: a letter, then letters, digits, '.', '_' or '-'", eid)
            continue
        if eid in ids:
            problem(where(e), f"entries {ids[eid]} and {n} have this id", eid)
            continue
        ids[eid] = n
    kinds = {e.get("id"): e.get("kind") for e in entries}

    for e in entries:
        eid, place, kind = e.get("id"), where(e), e.get("kind")
        if not isinstance(eid, str) or not ID.match(eid):
            continue
        if kind not in KINDS:
            problem(place, f"kind: one of {', '.join(KINDS)}", eid)
            continue
        for k in sorted(set(e) - set(ENTRY_KEYS[kind])):
            problem(place, f"unknown key {k!r}: {_a(kind)} entry has {', '.join(ENTRY_KEYS[kind])}", eid)
        if kind == "element":
            if not one_line(e.get("name")):
                problem(place, "name: one line of text", eid)
            if not one_line(e.get("type")):
                problem(place, "type: the element type the text means, such as ApplicationComponent", eid)
            for k in ("names", "types_considered"):
                if k in e and (not isinstance(e[k], list) or not all(one_line(x) for x in e[k])):
                    problem(place, f"{k}: a list of names, each one line", eid)
            if "definition" in e and not (isinstance(e["definition"], str) and e["definition"].strip()):
                problem(place, "definition: text", eid)
            if "folder" in e and not one_line(e["folder"]):
                problem(place, "folder: a folder of the model, by its name or IRI", eid)
            same = e.get("possibly_same_as", [])
            if not isinstance(same, list):
                problem(place, "possibly_same_as: a list of the ids of entries", eid)
            else:
                for other in same:
                    if other == eid:
                        problem(place, "possibly_same_as: it names the entry itself", eid)
                    elif kinds.get(other) != "element":
                        problem(place, f"possibly_same_as: {other} is no element entry of the register", eid)
        elif kind == "relationship":
            if not one_line(e.get("type")):
                problem(place, "type: the relationship type the text means, such as Serving", eid)
            if "types_considered" in e and (not isinstance(e["types_considered"], list)
                                            or not all(one_line(x) for x in e["types_considered"])):
                problem(place, "types_considered: a list of names, each one line", eid)
            for side in ("from", "to"):
                ref = e.get(side)
                if not isinstance(ref, str) or not ref:
                    problem(place, f"{side}: the id of an element entry", eid)
                elif kinds.get(ref) != "element":
                    problem(place, f"{side}: {ref} is no element entry of the register", eid)
            if "definition" in e and not (isinstance(e["definition"], str) and e["definition"].strip()):
                problem(place, "definition: text", eid)
        else:
            if "name" in e and not one_line(e["name"]):
                problem(place, "name: one line of text", eid)
            if not (isinstance(e.get("reason"), str) and e["reason"].strip()):
                problem(place, "reason: why it is left out (a person, a team, an action, …)", eid)
        if "merged" in e and (not isinstance(e["merged"], list) or not all(isinstance(x, str) for x in e["merged"])):
            problem(place, "merged: the ids of the entries made one with it", eid)
        if "removed" in e and not isinstance(e["removed"], bool):
            problem(place, "removed: true when the text says it goes", eid)
        if kind != "left-out" and "binding" in e:
            why = _binding_problem(e["binding"], kind)
            if why:
                problem(place, f"binding: {why}", eid)
        evidence = e.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            problem(place, "evidence: the quotes that say it; an entry no source states is not generated", eid)
            continue
        for i, ev in enumerate(evidence, 1):
            why = _evidence_problem(ev, source_ids)
            if why:
                problem(place, f"quote {i}: {why}", eid)

    names, slugs = {}, {}
    for n, v in enumerate(reg.views, 1):
        place = view_where(v, n)
        for k in sorted(set(v) - set(VIEW_KEYS)):
            problem(place, f"unknown key {k!r}: a view has {', '.join(VIEW_KEYS)}")
        if not one_line(v.get("name")):
            problem(place, "name: the view's name, one line")
        else:
            if v["name"] in names:
                problem(place, f"view {names[v['name']]} has this name")
            names.setdefault(v["name"], n)
            s = slug(v["name"], n)
            if s in slugs and slugs[s] != n:
                problem(place, f"its file would be view-{s}.yaml, as view {slugs[s]}'s: give another name")
            slugs.setdefault(s, n)
        shown = v.get("entries")
        if not isinstance(shown, list) or not shown:
            problem(place, "entries: the ids of the element and relationship entries it shows")
            continue
        for ref in shown:
            if kinds.get(ref) not in ("element", "relationship"):
                problem(place, f"entries: {ref} is no element or relationship entry of the register")
        for k in ("viewpoint", "folder"):
            if k in v and not one_line(v[k]):
                problem(place, f"{k}: a name or IRI, one line")
        if "evidence" in v:
            if not isinstance(v["evidence"], list):
                problem(place, "evidence: the quotes where the text asks for it")
                continue
            for i, ev in enumerate(v["evidence"], 1):
                why = _evidence_problem(ev, source_ids)
                if why:
                    problem(place, f"quote {i}: {why}")
    return problems, broken


def _a(word):
    return f"{'an' if word[:1] in 'aeiou' else 'a'} {word}"


def _ints(value, low):
    return (isinstance(value, list) and len(value) == 2 and all(isinstance(x, int) and not isinstance(x, bool)
                                                              for x in value) and low <= value[0] <= value[1])


def _cover_problem(c):
    if not isinstance(c, dict):
        return "a JSON object with lines, status and reason"
    unknown = sorted(set(c) - set(COVER_KEYS))
    if unknown:
        return f"unknown key {unknown[0]!r}: coverage has {', '.join(COVER_KEYS)}"
    if not _ints(c.get("lines"), 1):
        return "lines: [first, last], counted from 1"
    if c.get("status") not in COVERAGE:
        return f"status: one of {', '.join(COVERAGE)}"
    if c["status"] == "omitted" and not (isinstance(c.get("reason"), str) and c["reason"].strip()):
        return "omitted lines say why: reason"
    if "reason" in c and not isinstance(c["reason"], str):
        return "reason: text"
    return None


def _binding_problem(b, kind):
    if not isinstance(b, dict):
        return "a JSON object with state, and iri, by, candidates or reason"
    unknown = sorted(set(b) - set(BINDING_KEYS))
    if unknown:
        return f"unknown key {unknown[0]!r}: a binding has {', '.join(BINDING_KEYS)}"
    state = b.get("state")
    if state not in STATES:
        return f"state: one of {', '.join(STATES)}"
    if state == "existing" and not one_line(b.get("iri")):
        return f"an existing binding gives the IRI of the model's {'element' if kind == 'element' else 'relationship'}"
    if state != "existing" and "iri" in b:
        return f"only an existing binding has an iri; this one is {state}"
    if state == "left-out" and not (isinstance(b.get("reason"), str) and b["reason"].strip()):
        return "left out says why: reason"
    if state != "unresolved" and b.get("by") not in DECIDERS:
        return f"by: who decided, {' or '.join(DECIDERS)}"
    if "candidates" in b and (not isinstance(b["candidates"], list) or not all(one_line(x) for x in b["candidates"])):
        return "candidates: the IRIs resolve listed"
    return None


def _evidence_problem(ev, source_ids):
    if not isinstance(ev, dict):
        return "a JSON object with source, quote, origin and, once located, selector"
    unknown = sorted(set(ev) - set(EVIDENCE_KEYS))
    if unknown:
        return f"unknown key {unknown[0]!r}: a quote has {', '.join(EVIDENCE_KEYS)}"
    if ev.get("source") not in source_ids:
        return f"source: {ev.get('source')!r} is no source of the register"
    if not (isinstance(ev.get("quote"), str) and ev["quote"].strip()):
        return "quote: the words of the source, as it writes them"
    if ev.get("origin") not in ORIGINS:
        return f"origin: {' or '.join(ORIGINS)}"
    if "segment" in ev and not one_line(ev["segment"]):
        return "segment: the id of the segment it was read in"
    sel = ev.get("selector")
    if sel is None:
        return None
    if not isinstance(sel, dict) or set(sel) != set(SELECTOR_KEYS) or sel["kind"] not in SELECTOR_KINDS:
        return f"selector: {{kind, start, end}}, kind one of {', '.join(SELECTOR_KINDS)}"
    pair = [sel["start"], sel["end"]]
    if sel["kind"] == "lines" and not _ints(pair, 1):
        return "selector: lines start and end, counted from 1, the end included"
    if sel["kind"] == "characters" and not (_ints(pair, 0) and pair[0] < pair[1]):
        return "selector: characters start and end, counted from 0, the end after the last"
    if sel["kind"] == "time" and not (all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in pair)
                                      and 0 <= pair[0] < pair[1]):
        return "selector: time start and end, in seconds, the end after the start"
    return None


def slug(name, n=0):
    """A view's name as part of a file name: `view-order-events.yaml`."""
    s = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")
    return s or f"{n}"


# -- where quotes are


def lines_of(doc, ev):
    """The lines a located quote is on, (first, last), or None: a quote not located, or one in time."""
    sel = ev.get("selector")
    if not isinstance(sel, dict):
        return None
    if sel.get("kind") == "lines":
        return sel["start"], sel["end"]
    if sel.get("kind") == "characters":
        return doc.line_of(sel["start"]), doc.line_of(max(sel["start"], sel["end"] - 1))
    return None


def at_selector(doc, ev):
    """None when the quote is where its selector says, else why not."""
    sel, quote = ev["selector"], ev["quote"]
    if sel["kind"] == "lines":
        if sel["end"] > len(doc.lines):
            return f"lines {sel['start']}-{sel['end']}: {_name(doc)} has {len(doc.lines)} lines"
        if not doc.find(quote, (sel["start"], sel["end"])):
            return f"not in lines {sel['start']}-{sel['end']} of {_name(doc)}"
    elif sel["kind"] == "characters":
        if sel["end"] > len(doc.text):
            return f"characters {sel['start']}-{sel['end']}: {_name(doc)} has {len(doc.text)}"
        if _squeeze(quote, "", True)[0] not in _squeeze(doc.text[sel["start"]:sel["end"]], "", True)[0]:
            return f"not in characters {sel['start']}-{sel['end']} of {_name(doc)}"
    return None


def _name(doc):
    return os.path.basename(doc.path) if doc.path else doc.iri


def _ranges(numbers):
    """Line numbers as ranges: [1, 2, 3, 7] -> [(1, 3), (7, 7)]."""
    out = []
    for n in sorted(numbers):
        if out and n == out[-1][1] + 1:
            out[-1] = (out[-1][0], n)
        else:
            out.append((n, n))
    return out


def show_ranges(ranges, limit=6):
    shown = ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in ranges[:limit])
    return shown + (f", … ({len(ranges) - limit} more)" if len(ranges) > limit else "")


def _counted(doc, source):
    """The lines that hold text to account for: not blank, and not a timed transcript's cue numbers and timings."""
    timed = source.get("media_type") in TIMED
    out = set()
    for n, line in enumerate(doc.lines, 1):
        text = line.strip()
        if not text:
            continue
        if timed and (text == "WEBVTT" or text.startswith("WEBVTT ") or "-->" in text or text.isdigit()):
            continue
        out.add(n)
    return out


def coverage(reg):
    """How each readable source's lines are accounted for: [{source, file, lines, counted, used, no-record,
    omitted, unresolved, not_covered, omitted_reasons}], with the line numbers of each status as ranges."""
    used, source_ids = {}, {s.get("id") for s in reg.sources}
    for _, e, _ in quoted(reg):
        for ev in e.get("evidence") or [] if isinstance(e.get("evidence"), list) else []:
            if not isinstance(ev, dict) or _evidence_problem(ev, source_ids):
                continue
            src = reg.source(ev["source"])
            doc = reg.readable(src) if src else None
            span = lines_of(doc, ev) if doc else None
            if span:
                used.setdefault(ev["source"], set()).update(range(span[0], span[1] + 1))
    out = []
    for s in reg.sources:
        doc = reg.readable(s)
        if doc is None:
            continue
        counted = _counted(doc, s)
        marks = {status: set() for status in COVERAGE}
        marks["used"] |= used.get(s.get("id"), set())
        reasons = []
        for c in s.get("coverage") or []:
            if _cover_problem(c):
                continue
            marks[c["status"]] |= set(range(c["lines"][0], c["lines"][1] + 1))
            if c["status"] in ("omitted", "unresolved") and c.get("reason"):
                reasons.append({"lines": c["lines"], "status": c["status"], "reason": c["reason"]})
        status_of = {}
        for n in counted:  # what a line counts as, when several are said of it
            status_of[n] = next((status for status in COVERAGE if n in marks[status]), None)
        row = {"source": s.get("id"), "file": s.get("file"), "lines": len(doc.lines), "counted": len(counted),
               "reasons": reasons}
        for status in COVERAGE:
            row[status] = _ranges(n for n, st in status_of.items() if st == status)
        row["not_covered"] = _ranges(n for n, st in status_of.items() if st is None)
        out.append(row)
    return out


def _count(ranges):
    return sum(b - a + 1 for a, b in ranges)


def coverage_lines(rows):
    """Coverage as lines of a report."""
    out = []
    for r in rows:
        parts = [f"{_count(r[status])} {status}" for status in COVERAGE if r[status]]
        if r["not_covered"]:
            parts.append(f"{_count(r['not_covered'])} not covered ({show_ranges(r['not_covered'])})")
        out.append(f"  {r['source']} {r['file']}: {r['counted']} lines with text, " + (", ".join(parts) or "none read"))
        for x in r["reasons"]:
            a, b = x["lines"]
            out.append(f"      {f'line {a}' if a == b else f'lines {a}-{b}'} {x['status']}: {x['reason']}")
    return out


# -- segments: stage 2

_TIME = r"(?:\[[ \t]*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?[ \t]*\]|\([ \t]*\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?[ \t]*\)" \
        r"|\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?)"
_NAME = r"[^\W\d_][\w.'’-]*(?:[ \t]+[^\W\d_][\w.'’-]*){0,3}"
_TURN = re.compile(rf"^[ \t]*(?:{_TIME}[ \t]*[-–—]?[ \t]*)?(?:[-*+][ \t]+)?(?:\*\*|__)?(?P<name>{_NAME})"
                   rf"(?:[ \t]*\([^()\n]{{1,40}}\))?(?:\*\*|__)?[ \t]*:(?:\*\*|__)?(?:[ \t]|$)")
_VOICE = re.compile(r"^[ \t]*<v(?:\.[^\s>]+)?[ \t]+[^>]+>")
_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]")
TURNS_AT_LEAST = 3  # fewer lines that look like a speaker's turn, and a text is cut at its paragraphs


def is_turn(line):
    """Whether a line starts a speaker's turn: `Dana: …`, `[00:12:34] Dana (PM): …`, `**Dana:** …`, `<v Dana>…`."""
    if _VOICE.match(line):
        return True
    m = _TURN.match(line)
    # A name, capitalised: "The plan is: one feed" is no turn.
    return bool(m and all(word[0].isupper() for word in m.group("name").split()))


def _units(doc, timed):
    """The text cut where a cut may fall: at speaker turns, else at paragraphs. [(first, last)], tiling the lines,
    and how it was cut."""
    n = len(doc.lines)
    if not n:
        return [], "lines"
    starts = [] if timed else [i for i, line in enumerate(doc.lines, 1) if is_turn(line)]
    how = "speaker turns"
    if len(starts) < TURNS_AT_LEAST:
        how, starts, blank = "paragraphs", [], True
        for i, line in enumerate(doc.lines, 1):
            text = line.strip()
            if text and (blank or _HEADING.match(line) or _VOICE.match(line)):
                starts.append(i)
            blank = not text
    if not starts or starts[0] != 1:
        starts.insert(0, 1)
    return [(a, b - 1) for a, b in zip(starts, starts[1:] + [n + 1])], how


def _words(doc, first, last):
    return sum(len(line.split()) for line in doc.lines[first - 1:last])


def cut(doc, target=2000, overlap=1, timed=False):
    """Segments of about `target` words: [(first line, last line, words)], each starting `overlap` units before
    the previous one ends; and how the text was cut."""
    units, how = _units(doc, timed)
    pieces = []
    for a, b in units:  # a unit longer than a segment is cut at its lines
        if _words(doc, a, b) <= target:
            pieces.append((a, b))
            continue
        start, words = a, 0
        for i in range(a, b + 1):
            w = len(doc.lines[i - 1].split())
            if words and words + w > target:
                pieces.append((start, i - 1))
                start, words = i, 0
            words += w
        pieces.append((start, b))
    sizes = [_words(doc, a, b) for a, b in pieces]
    segments, i = [], 0
    while i < len(pieces):
        j, total = i, 0
        while j < len(pieces) and (j == i or total + sizes[j] <= target):
            total += sizes[j]
            j += 1
        segments.append([i, j])
        if j >= len(pieces):
            break
        i = max(j - overlap, i + 1)
    if len(segments) > 1:  # a last segment of little more than the overlap is read with the one before it
        i, j = segments[-1]
        own = sum(sizes[max(i, segments[-2][1]):j])
        if own < target // 4:
            segments.pop()
            segments[-1][1] = j
    return [(pieces[i][0], pieces[j - 1][1], sum(sizes[i:j])) for i, j in segments], how


def segment(reg, target=2000, overlap=1, as_json=False):
    """`register segment`: segments.json, the parts of each source an agent reads, beside the register."""
    rows, problems = [], []
    for s in reg.sources:
        try:
            if reg.changed(s):
                raise ModelError(f"{s.get('file')} changed since the register was started")
            doc = reg.document(s)
        except ModelError as e:
            problems.append(at(f"source {s.get('id')}", str(e)))
            continue
        parts, how = cut(doc, target, overlap, timed=s.get("media_type") in TIMED)
        for n, (a, b, words) in enumerate(parts, 1):
            rows.append({"id": f"{s['id']}-{n}", "source": s["id"], "file": s.get("file"), "lines": [a, b],
                         "words": words, "cut_at": how})
    path = os.path.join(reg.folder, SEGMENTS)
    result = {"command": f"{COMMAND} register segment", "version": __version__, "register": reg.path,
              "segments_file": None, "words": target, "overlap": overlap, "segments": rows,
              "problems": as_json_list(problems), "exit": 1 if problems else 0}
    if not problems:
        with open(path, "w", encoding="utf-8") as f:
            f.write(dump({"register": os.path.basename(reg.path), "words": target, "overlap": overlap,
                          "segments": rows}) + "\n")
        result["segments_file"] = path
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return result["exit"]
    for s in reg.sources:
        own = [r for r in rows if r["source"] == s.get("id")]
        if own:
            print(f"{s['id']} {s.get('file')}: cut at {own[0]['cut_at']} into {len(own)} "
                  f"segment{'s' if len(own) != 1 else ''} of about {target:,} words, overlapping by {overlap}")
            for r in own:
                print(f"  {r['id']}  lines {r['lines'][0]}-{r['lines'][1]}  {r['words']:,} words")
    _problems(problems)
    if not problems:
        print(f"written: {path}")
    return result["exit"]


def as_json_list(problems):
    return as_json(problems, f"{COMMAND} register")


def _problems(problems, title="problems"):
    if problems:
        print(f"{title}:")
        for p in problems:
            print(f"  - {p}")


def segments_of(reg):
    """The segments of segments.json beside the register, by id: {id: {source, lines: (first, last)}}; {} when
    there is none."""
    path = os.path.join(reg.folder, SEGMENTS)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {s["id"]: {"source": s.get("source"), "lines": (s["lines"][0], s["lines"][1])}
                for s in data.get("segments", [])}
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise ModelError(f"{path}: not as register segment writes it") from None


def read_segments(reg):
    """The segments' lines, by id: {id: (first, last)}; {} when there is no segments.json."""
    return {k: v["lines"] for k, v in segments_of(reg).items()}


# -- locating quotes: stage 4


def locate(reg, as_json=False):
    """`register locate`: each quote's lines, from its source's file, written into the register.

    A quote found once is placed. Found several times, the lines its selector gave and then its
    segment's lines narrow it. Found nowhere, or still in several places, it goes back to the agent
    that read its segment, with the closest line, or the places.
    """
    problems, back, counts = place(reg)
    changed = counts["placed"] or counts["moved"]
    if changed:
        reg.save()
    code = 1 if problems or back else 0
    result = {"command": f"{COMMAND} register locate", "version": __version__, "register": reg.path, **counts,
              "back": back, "problems": as_json_list(problems), "exit": code}
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return code
    print(f"register: {reg.path}")
    print(f"quotes placed: {counts['placed']}, moved: {counts['moved']}, already in place: {counts['kept']}, "
          f"to send back: {len(back)}")
    if back:
        print("to send back to the agent that read the segment:")
        for seg in dict.fromkeys(b["segment"] for b in back):
            print(f"  {seg or 'no segment given'}:")
            for b in (x for x in back if x["segment"] == seg):
                print(f"    - {b['entry'] if 'entry' in b else 'view ' + str(b['view'])}, quote {b['quote']}: {b['why']}")
    _problems(problems)
    if changed:
        print(f"written: {reg.path}")
    return code


def place(reg):
    """Each quote's lines, written into the register's data, not saved: (problems, what goes back to an agent,
    {placed, moved, kept})."""
    problems, back, counts = [], [], {"placed": 0, "moved": 0, "kept": 0}
    source_ids = {s.get("id") for s in reg.sources}
    docs = {}
    for s in reg.sources:
        try:
            if reg.changed(s):
                raise ModelError(f"{s.get('file')} changed since the register was started (its SHA-256 differs): "
                                 "put the file back, or start a new run")
            docs[s.get("id")] = reg.document(s)
        except ModelError as e:
            problems.append(at(f"source {s.get('id')}", str(e)))
    segments = read_segments(reg)
    for place, e, ref in quoted(reg):
        for i, ev in enumerate(e.get("evidence") or [] if isinstance(e.get("evidence"), list) else [], 1):
            if not isinstance(ev, dict) or ev.get("source") not in docs:
                if isinstance(ev, dict) and ev.get("source") not in source_ids:
                    problems.append(at(place, f"quote {i}: source {ev.get('source')!r} is no source of the register"))
                continue
            if not (isinstance(ev.get("quote"), str) and ev["quote"].strip()):
                problems.append(at(place, f"quote {i}: no quote to look for"))
                continue
            doc, sel = docs[ev["source"]], ev.get("selector")
            item = {**ref, "quote": i, "segment": ev.get("segment"), "source": ev["source"], "text": ev["quote"]}
            if isinstance(sel, dict) and sel.get("kind") in ("characters", "time"):
                why = _evidence_problem(ev, source_ids)
                if why:
                    problems.append(at(place, f"quote {i}: {why}"))
                    continue
                why = at_selector(doc, ev)
                if why:
                    back.append({**item, "why": why})
                else:
                    counts["kept"] += 1
                continue
            places = doc.find(ev["quote"])
            if len(places) > 1:
                hints = []
                if isinstance(sel, dict) and sel.get("kind") == "lines" and _ints([sel.get("start"), sel.get("end")], 1):
                    hints.append((sel["start"], sel["end"]))
                if ev.get("segment") in segments:
                    hints.append(segments[ev["segment"]])
                for hint in hints:
                    narrowed = doc.find(ev["quote"], hint)
                    if len(narrowed) == 1:
                        places = narrowed
                        break
            if len(places) == 1:
                a, b = places[0]
                new = {"kind": "lines", "start": a, "end": b}
                if sel == new:
                    counts["kept"] += 1
                else:
                    counts["moved" if isinstance(sel, dict) else "placed"] += 1
                    ev["selector"] = new
            elif places:
                back.append({**item, "why": f"in {_name(doc)} {len(places)} times ({show_ranges(places, 5)}): quote more",
                             "places": [list(p) for p in places]})
            else:
                near = doc.closest_line(ev["quote"])
                back.append({**item, "why": f"not in {_name(doc)}" + (f"; the closest line is {near[0]}: {near[1][:80]!r}"
                                                                     if near else ""),
                             "closest": list(near) if near else None})
    return problems, back, counts


# -- the agents' candidates: stage 5


def _add_view(views, v):
    """A view added to the register's: into the one its file would be named as (`view-<slug>.yaml`), if any."""
    same = next((w for w in views if isinstance(w, dict) and one_line(w.get("name")) and one_line(v.get("name"))
                 and slug(w["name"]) == slug(v["name"])), None)
    if same is None:
        views.append(v)
        return
    if isinstance(same.get("entries"), list) and isinstance(v.get("entries"), list):
        same["entries"] = list(dict.fromkeys(same["entries"] + v["entries"]))
    for k in ("viewpoint", "folder"):
        if k in v and k not in same:
            same[k] = v[k]
    if isinstance(v.get("evidence"), list) and isinstance(same.get("evidence", []), list):
        quotes = same.setdefault("evidence", [])
        quotes += [ev for ev in v["evidence"] if ev not in quotes]


def import_candidates(reg, paths, as_json=False):
    """`register import`: the candidates files extracting agents wrote, added to the register as they are.

    A file holds what one agent found in its segment: `segment`, `entries` (as the register's, their
    ids its own, such as `s1-2.e1`), `views` (a view the text asks for, the entries it shows, and the
    quotes that ask) and `coverage` (lines of a source, with their status). Its quotes without a
    segment take the file's. Views named as one file would be are one: what they show and their
    quotes together. Every file or none is added: a file with a problem goes back to its agent.
    Entries of one kind, name and type are named, for the coordinator to make one
    (`register bind ID --same OTHER`) or to name apart.
    """
    problems, entries, cover, views, _ = read_candidates(reg, paths)
    trial, brought = with_candidates(reg, entries, cover, views)
    problems += brought
    if not problems:
        reg.data = trial
        reg.save()
    same = {}
    for e in reg.entries:
        if e.get("kind") in KINDS and one_line(e.get("name")):
            same.setdefault((e["kind"], key(e["name"]), key(str(e.get("type") or ""))), []).append(e["id"])
    new_ids = {e.get("id") for e in entries}
    to_join = [ids_ for ids_ in same.values() if len(ids_) > 1 and new_ids & set(ids_)] if not problems else []
    code = 1 if problems else 0
    result = {"command": f"{COMMAND} register import", "version": __version__, "register": reg.path,
              "entries": 0 if problems else len(entries), "views": 0 if problems else len(views),
              "coverage": 0 if problems else len(cover),
              "same_name_and_type": to_join, "problems": as_json_list(problems), "exit": code}
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return code
    if not problems:
        print(f"imported {len(entries)} entries, {len(views)} view{'s' if len(views) != 1 else ''} and {len(cover)} "
              f"coverage ranges from {len(paths)} file{'s' if len(paths) != 1 else ''}")
    if to_join:
        print(f"of one kind, name and type: make them one ({BIND} ID --same OTHER), or name them apart:")
        for group in to_join:
            print(f"  - {', '.join(group)}: {reg.entry(group[0]).get('name')!r}")
    _problems(problems)
    if problems:
        print("nothing imported: send each file with a problem back to its agent")
    else:
        print(f"written: {reg.path}")
    return code


def read_candidates(reg, paths):
    """Candidates files as `import` reads them: (problems, entries, coverage, views, {file: its segment}), the
    entries and views copied, their quotes given the file's segment; the register as it was."""
    problems, entries, cover, views, segments = [], [], [], [], {}
    ids = {e.get("id") for e in reg.entries}
    source_ids = {s.get("id") for s in reg.sources}
    for path in paths:
        name = os.path.basename(path)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            problems.append(Finding(f"{name}: not read as JSON: {e}"))
            continue
        if not isinstance(data, dict):
            problems.append(Finding(f"{name}: a JSON object with segment, entries and coverage"))
            continue
        for k in sorted(set(data) - set(CANDIDATES_KEYS)):
            problems.append(Finding(f"{name}: unknown key {k!r}: a candidates file has {', '.join(CANDIDATES_KEYS)}"))
        segment = data.get("segment")
        segments[path] = segment
        for e in data.get("entries") or []:
            if not isinstance(e, dict):
                problems.append(Finding(f"{name}: an entry is a JSON object"))
                continue
            e = copy.deepcopy(e)
            if e.get("id") in ids:
                problems.append(at(f"{name}: {e.get('id')}", "the id of another entry, of the register or of another "
                                                            "file: give each entry an id of its own, such as s1-2.e1"))
                continue
            ids.add(e.get("id"))
            for ev in e.get("evidence") or []:
                if isinstance(ev, dict) and segment and "segment" not in ev:
                    ev["segment"] = segment
            entries.append(e)
        for i, v in enumerate(data.get("views") or [], 1):
            if not isinstance(v, dict):
                problems.append(Finding(f"{name}: view {i}: a JSON object with name, entries and evidence"))
                continue
            v = copy.deepcopy(v)
            for ev in v.get("evidence") or [] if isinstance(v.get("evidence"), list) else []:
                if isinstance(ev, dict) and segment and "segment" not in ev:
                    ev["segment"] = segment
            views.append(v)
        for i, c in enumerate(data.get("coverage") or [], 1):
            if not isinstance(c, dict) or c.get("source") not in source_ids:
                problems.append(Finding(f"{name}: coverage {i}: source, one of {', '.join(sorted(source_ids))}"))
                continue
            why = _cover_problem({k: v for k, v in c.items() if k != "source"})
            if why:
                problems.append(Finding(f"{name}: coverage {i}: {why}"))
                continue
            cover.append(c)
    return problems, entries, cover, views, segments


def with_candidates(reg, entries, cover, views):
    """The register's data with what candidates files hold added, as `import` adds it: (a copy, the problems
    of form they bring). The register as it was."""
    before, _ = validate(reg)
    trial = copy.deepcopy(reg.data)
    trial.setdefault("entries", []).extend(copy.deepcopy(entries))
    for c in cover:
        source = next(s for s in trial["sources"] if s.get("id") == c["source"])
        source.setdefault("coverage", []).append({k: v for k, v in c.items() if k != "source"})
    for v in copy.deepcopy(views):
        _add_view(trial.setdefault("views", []), v)
    after, _ = validate(reg.trial(trial))
    return trial, [p for p in after if p not in before]
