"""The specs a confirmed register gives: `register spec`.

From a register with no problem and nothing open, `model-spec.yaml`: each new element, by name and
type, and each new relationship, its ends a new element's key or an existing element's IRI; every
source a part of its document, `{document: s1, lines: [41, 42]}`. Each entry is the spec's `key`, so
that `la-model add`'s report says which IRI it minted for which entry.

A view shows elements by IRI. An existing element's is in the register; a new one's is minted by
the dry run of `la-model add`. So the views' specs, `view-<name>.yaml`, are written once the IRIs
of what they show are known: at once when they show only what the model has, else from the dry
run's report, `--added OUTDIR/add-model-report.json`. Then `la-view add` draws each on the result
of the one before, the first on the dry run's.

What the texts say goes is the model's: the specs add nothing for it and draw it in no view, and
the report lists it, for the person to remove in la-gram once the model is written.
"""
import json
import os

from . import COMMAND, __version__
from .findings import Finding
from .rdf import local
from .register import _problems, as_json_list, decided, slug
from .register_check import check, report

MODEL_SPEC = "model-spec.yaml"
MODEL_SPEC_JSON = "model-spec.json"  # without PyYAML
HEAD = "# Written by la-model register spec from {register}: change the register, not this file.\n"


def _yaml():
    try:
        import yaml
        return yaml
    except ImportError:
        return None


def _text(path, data, register):
    """A spec as it is written: YAML with a line that says where it comes from, or JSON without PyYAML."""
    yaml = _yaml()
    if yaml and path.endswith(".yaml"):
        return HEAD.format(register=register) + yaml.safe_dump(data, sort_keys=False, allow_unicode=True,
                                                               default_flow_style=None, width=110)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _read(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return f.read()


def _write(path, data, register):
    with open(path, "w", encoding="utf-8") as f:
        f.write(_text(path, data, register))


def _source_refs(e, used):
    """An entry's quotes as the parts of documents a spec's `source` takes."""
    refs = []
    for ev in e.get("evidence") or []:
        sel = ev.get("selector")
        if not isinstance(sel, dict):
            continue
        ref = {"document": ev["source"]}
        ref[{"lines": "lines", "characters": "chars", "time": "time"}[sel["kind"]]] = [sel["start"], sel["end"]]
        if ref not in refs:
            refs.append(ref)
            used.add(ev["source"])
    return sorted(refs, key=_in_order)


def _in_order(ref):
    """A part of a document, as a person reads them: by document, then where it is."""
    kind = next(k for k in ref if k != "document")
    return ref["document"], kind, ref[kind]


def model_spec(model, reg, checked):
    """The spec of what the register adds to the model, as a dict; None when it adds nothing."""
    c, used = model.compact, set()
    entries = {e.get("id"): e for e in reg.entries}
    elements, relationships = [], []

    def type_ref(iri):
        short = c(iri)
        return short if ":" in short else f"<{iri}>"
    for e in reg.entries:
        if e.get("kind") != "element" or decided(e) != "new" or e.get("removed"):
            continue
        item = {"key": e["id"], "name": e["name"], "type": type_ref(checked.types[e["id"]])}
        if e.get("definition"):
            item["definition"] = e["definition"]
        if e.get("folder"):
            item["folder"] = e["folder"]
        item["source"] = _source_refs(e, used)
        if e["id"] in checked.duplicates:
            item["duplicate"] = True  # decided new, though the model has one of its type and name
        elements.append(item)
    for e in reg.entries:
        if e.get("kind") != "relationship" or decided(e) not in ("new", "unresolved") or e.get("removed"):
            continue
        ends = []
        for side in ("from", "to"):
            end = entries[e[side]]
            ends.append(end["id"] if decided(end) == "new" else checked.iris[end["id"]])
        item = {"key": e["id"], "type": type_ref(checked.types[e["id"]]), "from": ends[0], "to": ends[1]}
        if e.get("definition"):
            item["definition"] = e["definition"]
        item["source"] = _source_refs(e, used)
        if e["id"] in checked.duplicates:
            item["duplicate"] = True
        relationships.append(item)
    if not elements and not relationships:
        return None
    sources = {s["id"]: {"iri": s["iri"], "file": s["file"]} for s in reg.sources if s.get("id") in used}
    spec = {"sources": sources} if sources else {}
    if elements:
        spec["elements"] = elements
    if relationships:
        spec["relationships"] = relationships
    return spec


def view_spec(reg, checked, view, iris):
    """A view's spec, its boxes and lines by IRI; (spec, what it waits for): None and the ids whose IRIs are
    not known yet, when some are not."""
    entries = {e.get("id"): e for e in reg.entries}

    def drawn(e):  # neither left out nor removed: a line, only between boxes drawn
        return decided(e) != "left-out" and not e.get("removed") and (
            e["kind"] != "relationship" or all(drawn(entries[x]) for x in (e["from"], e["to"])))
    shown = [entries[x] for x in view["entries"] if drawn(entries[x])]
    elements = [e["id"] for e in shown if e["kind"] == "element"]
    for e in shown:  # a line is drawn between boxes: the ends of a relationship shown are shown too
        if e["kind"] == "relationship":
            elements += [x for x in (e["from"], e["to"]) if x not in elements]
    lines = [e["id"] for e in shown if e["kind"] == "relationship"]

    def iri_of(eid):
        return checked.iris.get(eid) or iris.get(eid)
    waits = [x for x in elements + lines if not iri_of(x)]
    if waits:
        return None, waits
    spec = {"view": {"label": view["name"]}}
    for k in ("folder", "viewpoint"):
        if view.get(k):
            spec["view"][k] = view[k]
    spec["nodes"] = {eid: {"element": iri_of(eid)} for eid in elements}
    if lines:
        spec["links"] = [{"from": entries[r]["from"], "to": entries[r]["to"], "relationship": iri_of(r)} for r in lines]
    return spec, []


def _added(path, spec_path):
    """The IRIs a dry run of la-model add minted, by key, from its JSON report."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"--added {path}: not la-model add's JSON report ({e})") from None
    if not isinstance(data, dict) or data.get("command") != f"{COMMAND} add":
        raise ValueError(f"--added {path}: not la-model add's JSON report")
    if os.path.abspath(str(data.get("spec"))) != os.path.abspath(spec_path):
        raise ValueError(f"--added {path}: its spec is {data.get('spec')}, not {spec_path}")
    if data.get("outcome") not in ("dry_run", "written") or data.get("exit") != 0:
        raise ValueError(f"--added {path}: la-model add did not pass (outcome {data.get('outcome')}); "
                         "its report says why")
    iris = {x["key"]: x["iri"] for x in data.get("elements", []) + data.get("relationships", []) if x.get("key")}
    return iris, data.get("checked_file") or data.get("written_to")


def removals(model, reg, checked):
    """What the texts say goes, bound to the model's: [{entry, kind, iri, name}]."""
    entries = {e.get("id"): e for e in reg.entries}
    out = []
    for e in reg.entries:
        if e.get("removed") and decided(e) == "existing" and e["id"] in checked.iris:
            name = (e.get("name") if e["kind"] == "element" else
                    f"{local(checked.types[e['id']])} {entries[e['from']].get('name')} → {entries[e['to']].get('name')}")
            out.append({"entry": e["id"], "kind": e["kind"], "iri": checked.iris[e["id"]], "name": name})
    return out


def run(model, reg, added=None, as_json=False):
    """`register spec`: writes the specs beside the register; returns the exit code."""
    checked = check(model, reg)
    result = {"command": f"{COMMAND} register spec", "version": __version__, "register": reg.path,
              "model_spec": None, "views": [], "removals": [], "next": [], "problems": as_json_list(checked.problems),
              "open": as_json_list(checked.open), "exit": 1}
    if not checked.ready:
        if as_json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            report(model, reg, checked)
            print("nothing written: the specs are written from a register with no problem and nothing open")
        return 1
    folder, name, rel = reg.folder, os.path.basename(reg.path), os.path.relpath
    ext = ".yaml" if _yaml() else ".json"
    spec_path = os.path.join(folder, (MODEL_SPEC if _yaml() else MODEL_SPEC_JSON))
    outdir = os.path.join(folder, "model")
    spec = model_spec(model, reg, checked)
    problems, out, iris, chain_from = [], [], {}, None
    if added:
        if spec is None:
            problems.append(Finding("--added: the register adds nothing to the model, so there is no dry run to read"))
        elif _read(spec_path) != _text(spec_path, spec, name):
            problems.append(Finding(f"{rel(spec_path)} is not what the register gives now: run register spec "
                                    "without --added, then la-model add again"))
        else:
            try:
                iris, chain_from = _added(added, spec_path)
            except ValueError as e:
                problems.append(Finding(str(e)))
    elif spec is not None:
        _write(spec_path, spec, name)
        result["model_spec"] = spec_path
        out.append(f"written: {rel(spec_path)} ({len(spec.get('elements', []))} elements, "
                   f"{len(spec.get('relationships', []))} relationships to add)")
        # la-model add's dry run writes its checked file there, named as the model is.
        chain_from = os.path.join(outdir, f"{_stem(model.path)}.new{os.path.splitext(model.path)[1]}")
    else:
        out.append("the register adds nothing to the model: no element or relationship is new")
        chain_from = model.path
    views, waiting = [], []
    if not problems:
        for n, v in enumerate(reg.views, 1):
            vspec, waits = view_spec(reg, checked, v, iris)
            own = slug(v["name"], n)
            path = os.path.join(folder, f"view-{own}{ext}")
            if vspec is None:
                waiting.append(v["name"])
                result["views"].append({"name": v["name"], "file": None, "waits_for": waits})
                continue
            _write(path, vspec, name)
            views.append((own, path))
            result["views"].append({"name": v["name"], "file": path, "waits_for": []})
            out.append(f"written: {rel(path)} ({len(vspec['nodes'])} boxes, {len(vspec.get('links', []))} lines)")
        if spec is not None and not added:
            result["next"].append(f"la-model add {rel(model.path)} {rel(spec_path)} --outdir {rel(outdir)}")
            if waiting:
                result["next"].append(f"la-model register spec {rel(model.path)} {rel(reg.path)} --added "
                                      f"{rel(os.path.join(outdir, 'add-model-report.json'))}")
        if views and not waiting:
            current = chain_from
            for own, path in views:  # each view drawn on the result of the one before
                vdir = os.path.join(folder, f"view-{own}")
                result["next"].append(f"la-view add {rel(current)} {rel(path)} --outdir {rel(vdir)}")
                current = os.path.join(vdir, f"{_stem(current)}.new{os.path.splitext(current)[1]}")
            result["next"].append(f"to write the model: the last la-view add again, with --out {rel(model.path)}")
        elif spec is not None and not reg.views:
            result["next"].append("to write the model: la-model add again, with --write")
        result["removals"] = removals(model, reg, checked)
        if result["removals"]:
            result["next"].append("then, in la-gram, remove what the texts say goes, when they say it goes (the "
                                  "review sheet's section 5 quotes them): " + ", ".join(
                f"{x['name']} ({model.compact(x['iri'])})" for x in result["removals"]))
    code = 1 if problems else 0
    result.update(exit=code, problems=as_json_list(problems))
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return code
    for line in out:
        print(line)
    if waiting and not added:
        print(f"views that wait for the IRIs the dry run mints: {', '.join(waiting)}")
    if result["next"]:
        print("next:")
        for line in result["next"]:
            print(f"  {line}")
    _problems(problems)
    return code


def _stem(path):
    """A file's name without its extension: la-model add and la-view add name their checked file `<stem>.new<ext>`."""
    return os.path.splitext(os.path.basename(path))[0]
