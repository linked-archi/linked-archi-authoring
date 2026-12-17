"""What names could mean in a model, before a spec is written: `la-model resolve`.

For each name, the elements of the model it could be, best first, with what tells them apart:
their type, folder, relationships and views. Ranked:

  1. the same name (an element's `skos:prefLabel`, as written or as a person reads it);
  2. another name of the element (`skos:altLabel`, la-gram's "Other name");
  3. a close name; with a type, also an element of that type whose name has every word of the
     other, or the other has every word of its ("Stock figures" and "Stock"), or most of a name
     of several words, its last word counting half ("account service" and "Customer accounts");

a word's plural -s aside, a name's leading article aside, as a text gives it ("the ERP" is looked up
as "ERP" is), and, when
a type is given, an element of another type after every element of that type. Each
name gets a status: `one` (one element has that name, or another name, and the type), `several`,
`close` (only close names, or the name with another type) or `none`.

It decides nothing. Which element a name means, or that it means a new one, is the agent's and
the person's to say; the command only reads. It runs on names given on the command line, or on
those of a file: a list of names, a la-model spec (its elements, and the ends of its
relationships that are not elements of the spec), a la-view spec (its boxes) or a register (each
element entry's name and other names, with its type; not those left out).
"""
import difflib
import json
import os
import re

from . import COMMAND, __version__
from .elements import ElementTypes, resolve
from .names import CLOSE, Contents, key, names_of
from .rdf import ModelError, local

LIMIT = 5  # matches shown for a name; the rest are counted
LISTED = 6  # relationships shown for a match
RANKS = {("name", True): 1, ("other name", True): 2, ("close", True): 3,
         ("name", False): 4, ("other name", False): 5, ("close", False): 6}
# A text names a thing with an article ("the ERP"); a model, by its name alone.
ARTICLE = re.compile(r"^(?:the|an?)\s+", re.IGNORECASE)


def candidates(names=(), type_=None, path=None):
    """The names to look up: [{name, type, from: [where]}], each name and type once."""
    found = [{"name": n, "type": type_, "where": "the command line"} for n in names]
    if path:
        found += _from_file(path)
    merged = {}
    for c in found:
        name = str(c["name"]).strip() if c.get("name") is not None else ""
        if not name:
            raise ModelError(f"{c['where']}: a name is one line of text")
        k = (key(name), str(c.get("type") or ""))
        if k in merged:
            merged[k]["from"].append(c["where"])
        else:
            merged[k] = {"name": name, "type": c.get("type"), "from": [c["where"]]}
    if not merged:
        raise ModelError("nothing to look up: give names, or --from FILE")
    return list(merged.values())


def _from_file(path):
    data = _load(path)
    out = []
    if isinstance(data, list):
        for i, item in enumerate(data, 1):
            if isinstance(item, str):
                out.append({"name": item, "type": None, "where": f"name {i}"})
            elif isinstance(item, dict):
                out.append({"name": item.get("name"), "type": item.get("type"), "where": f"name {i}"})
            else:
                raise ModelError(f"{path}: name {i} is a name, or a mapping with name and type")
        return out
    if not isinstance(data, dict):
        raise ModelError(f"{path}: a list of names, a la-model spec, a la-view spec or a register")
    if "entries" in data:  # a register: its element entries, each with its type
        for e in data.get("entries") or []:
            if not isinstance(e, dict) or e.get("kind") != "element":
                continue
            binding = e.get("binding") if isinstance(e.get("binding"), dict) else {}
            if binding.get("state") == "left-out":
                continue
            eid = str(e.get("id") or "an entry")
            if isinstance(e.get("name"), str) and e["name"].strip():
                out.append({"name": e["name"], "type": e.get("type"), "where": eid})
            for n in e.get("names") or []:
                out.append({"name": n, "type": e.get("type"), "where": f"{eid} (another name)"})
        if not out:
            raise ModelError(f"{path}: the register has no element entry to look up")
        return out
    if "nodes" in data:  # a la-view spec
        for k, n in (data.get("nodes") or {}).items():
            if isinstance(n, dict) and n.get("label"):
                out.append({"name": n["label"], "type": None, "where": f"box {k}"})
        return out
    elements = data.get("elements") or []
    spec_names = set()
    for i, e in enumerate(elements, 1):
        if isinstance(e, dict) and e.get("name"):
            spec_names.add(key(e["name"]))
            out.append({"name": e["name"], "type": e.get("type"), "where": f"element {i}"})
    for i, r in enumerate(data.get("relationships") or [], 1):
        if not isinstance(r, dict):
            continue
        for side in ("from", "to"):
            ref = r.get(side)
            # An end the spec adds is no name of the model; an IRI is no name at all.
            if isinstance(ref, str) and ref.strip() and key(ref) not in spec_names and not _iri(ref):
                out.append({"name": ref, "type": None, "where": f"relationship {i} {side}"})
    if not out and not elements:
        raise ModelError(f"{path}: no names in it: a list of names, a la-model spec, a la-view spec or a register")
    return out


def _load(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.endswith((".yaml", ".yml")):
        try:
            import yaml
        except ImportError:
            raise ModelError("PyYAML is not installed: install it, or give the names as JSON") from None
        return yaml.safe_load(text)
    try:
        return json.loads(text)
    except ValueError as e:
        raise ModelError(f"{path}: not JSON: {e}") from None


def _iri(ref):
    ref = ref.strip()
    return ref.startswith("<") or "://" in ref or (":" in ref and " " not in ref)


def resolve_names(model, wanted, limit=LIMIT, table=None, contents=None):
    """Look each name up; returns (results, problems)."""
    table, contents = table or ElementTypes(), contents or Contents(model)
    results, problems = [], []
    context = _Context(model, table, contents)
    for c in wanted:
        result = {"name": c["name"], "type": c["type"], "type_iri": None, "from": c["from"],
                  "status": "none", "problem": None, "matches": [], "more": 0}
        if c["type"]:
            iri, why, _ = resolve(model, table, contents, c["type"])
            if why:
                result["problem"] = why
                problems.append(f"{c['name']!r}: {why}")
            result["type_iri"] = iri
        matches = _matches(contents, c["name"], result["type_iri"] if not result["problem"] else None)
        named = [m for m in matches if m["match"] in ("name", "other name") and m["type_agrees"]]
        result["status"] = ("one" if len(named) == 1 else "several" if named else "close" if matches else "none")
        result["matches"] = [context.describe(m) for m in matches[:limit]]
        result["more"] = max(0, len(matches) - limit)
        results.append(result)
    return results, problems


def _words(name):
    """A name's words, in order, as compared: case aside, and a plural's -s ("accounts" is "account")."""
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in re.findall(r"\w+", str(name).casefold())]


def _share(asked, words):
    """How much of a name of several words another name has, 0 to 1. Its last word counts half: it often says
    what kind of thing it is ("the account service"), as a type does, and many names end so."""
    if len(asked) < 2:
        return 0.0
    weight = {}
    for i, w in enumerate(asked):
        weight[w] = max(weight.get(w, 0.0), 0.5 if i == len(asked) - 1 else 1.0)
    return sum(v for w, v in weight.items() if w in words) / sum(weight.values())


def _matches(contents, name, type_iri):
    """The elements a name could mean, best first."""
    bare = ARTICLE.sub("", str(name).strip()) or str(name)
    asked = {key(name), key(bare)}  # "The Hub" is still the name of an element named so
    wanted, wanted_words = key(bare), _words(bare)
    sm = difflib.SequenceMatcher(None)
    sm.set_seq2(wanted)
    found = []
    for e in contents.elements:
        own, others = names_of(e), sorted(e.get("other_names", ()))
        if name in own or asked & {key(n) for n in own}:
            how, alike = "name", 1.0
        elif asked & {key(n) for n in others}:
            how, alike = "other name", 1.0
        else:
            alike, within = 0.0, False
            of_type = type_iri is not None and e["type"] == type_iri
            for n in own + others:
                sm.set_seq1(key(n))
                words = set(_words(n))
                # Of the type asked for, a name with a word more is close however long it is: "Stock figures"
                # for "Stock". Of any type, "Order service" would offer every element named "Order".
                if of_type and words and wanted_words and (words <= set(wanted_words) or set(wanted_words) <= words):
                    within, alike = True, max(alike, sm.ratio())
                elif sm.real_quick_ratio() >= CLOSE and sm.quick_ratio() >= CLOSE:
                    alike = max(alike, sm.ratio())
                # Of the type asked for too, a name that has most of the words: "Customer accounts" for "account
                # service", which letter by letter is nearer "Stock service".
                share = _share(wanted_words, words) if of_type else 0.0
                if share >= CLOSE:
                    within, alike = True, max(alike, share)
            if alike < CLOSE and not within:
                continue
            how = "close"
        agrees = type_iri is None or e["type"] == type_iri
        found.append({"element": e, "match": how, "type_agrees": agrees, "similarity": round(alike, 2)})
    found.sort(key=lambda m: (RANKS[(m["match"], m["type_agrees"])], -m["similarity"], m["element"]["label"],
                              m["element"]["iri"]))
    return found


class _Context:
    """What tells two elements apart: their folders, views and relationships."""

    def __init__(self, model, table, contents):
        self.model, self.table, self.contents = model, table, contents
        self.folders, self.views = {}, {}
        for r in model.select("""SELECT ?e ?n WHERE { ?e dcterms:isPartOf ?f . ?f a arch:Folder .
                { ?f schema:name ?n } UNION { ?f <http://schema.org/name> ?n } UNION { ?f skos:prefLabel ?n } }"""):
            self.folders.setdefault(r["e"], set()).add(r["n"])
        for r in model.select("""SELECT DISTINCT ?e ?v WHERE { { ?s av:archElement ?e ; av:view ?v }
                UNION { ?e arch:inView ?v } }"""):
            self.views.setdefault(r["e"], set()).add(r["v"])

    def describe(self, m):
        e, c = m["element"], self.model.compact
        rels = [r for r in self.contents.relationships if e["iri"] in (r["source"], r["target"])]
        listed = []
        for r in rels[:LISTED]:
            out = r["source"] == e["iri"]
            other = r["target"] if out else r["source"]
            listed.append({"type": local(r["type"]) if r["type"] else None, "direction": "out" if out else "in",
                           "other": self.contents.label(other), "other_iri": other})
        return {"iri": e["iri"], "id": c(e["iri"]), "name": e["label"], "names": names_of(e),
                "other_names": sorted(e.get("other_names", ())),
                "type": self.table.label(e["type"]) if e["type"] else None, "type_iri": e["type"],
                "match": m["match"], "type_agrees": m["type_agrees"], "similarity": m["similarity"],
                "folders": sorted(self.folders.get(e["iri"], ())),
                "views": sorted(self.model.label(v) for v in self.views.get(e["iri"], ())),
                "relationships": {"count": len(rels), "listed": listed}}


def run(model, names=(), type_=None, path=None, as_json=False, limit=LIMIT):
    """The command: prints the report; returns the exit code (0 looked up, 1 a type it cannot take)."""
    wanted = candidates(names, type_, path)
    table = ElementTypes()
    results, problems = resolve_names(model, wanted, limit=limit, table=table)
    head = {"iri": model.model_iri, "name": model.label(model.model_iri), "file": os.path.basename(model.path),
            "namespace": model.namespace,
            "conforms_to": [table.metamodels.get(m, {}).get("label", model.compact(m)) for m in model.metamodels]}
    if as_json:
        print(json.dumps({"command": f"{COMMAND} resolve", "version": __version__, "model": head,
                          "names": results, "problems": problems}, indent=2, ensure_ascii=False))
        return 1 if problems else 0
    print(f"model: {head['name']} ({model.compact(model.model_iri)}), conforms to "
          f"{', '.join(head['conforms_to']) or 'no metamodel'}")
    words = {"one": "one element", "several": "several elements: say which", "close": "only close names",
             "none": "nothing in the model"}
    for r in results:
        typed = f" ({r['type']})" if r["type"] else ""
        print(f"{r['name']!r}{typed}: {words[r['status']]}" + (f" — {r['problem']}" if r["problem"] else ""))
        for i, m in enumerate(r["matches"], 1):
            how = m["match"] + (f" {m['similarity']:.2f}" if m["match"] == "close" else "") + \
                ("" if m["type_agrees"] else ", another type")
            extra = []
            if m["other_names"]:
                extra.append("also " + ", ".join(repr(n) for n in m["other_names"]))
            if m["folders"]:
                extra.append("in " + ", ".join(m["folders"]))
            if m["views"]:
                extra.append("drawn in " + ", ".join(m["views"]))
            rels = m["relationships"]
            if rels["count"]:
                shown = ", ".join(f"{x['type'] or '?'} {'→' if x['direction'] == 'out' else '←'} {x['other']}"
                                  for x in rels["listed"])
                extra.append(f"{rels['count']} relationship{'s' if rels['count'] != 1 else ''}: {shown}"
                             + (", …" if rels["count"] > len(rels["listed"]) else ""))
            print(f"  {i}. {m['name']} [{m['type'] or '?'}] {m['id']} ({how})" + ("; " + "; ".join(extra) if extra else ""))
        if r["more"]:
            print(f"  … and {r['more']} more (--limit)")
    if problems:
        print("problems:")
        for p in problems:
            print(f"  - {p}")
    return 1 if problems else 0
