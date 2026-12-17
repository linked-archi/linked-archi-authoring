"""Add elements and relationships to a model file from a YAML or JSON spec: a dry run unless --write or --out.

The spec (references/spec-format.md) lists the elements and relationships to add and what they
come from. The command finds what each entry refers to — an element or relationship type of a
metamodel the model conforms to, an element by name, a folder, a source — and refuses a second
element of a type and name the model has, or a second relationship of a type between the same
two elements, unless the spec says it is meant. It plans the statements la-gram writes for each,
and then, as `la-view add`:

  1. writes the changed model into the work directory and has `la-gram-git fix` put it in
     la-gram's form;
  2. reads it back and proves that exactly the planned statements were added, and that nothing was
     removed but the record of an earlier edit that this one replaces;
  3. runs `la-gram-git check` on it and on the model, and lists what the change adds.

Only when all of that passes, and --write or --out is given, is the file put in place. What it
adds is marked `arch:approvalState arch:Proposed`, for a person to approve, and
`prov:wasDerivedFrom` its source. Nothing the model holds is changed or removed.
"""
import json
import os

import pyoxigraph as ox

from . import COMMAND, __version__, findings, provenance, sources, writer
from .elements import ElementTypes, iri_like, namespace, resolve
from .forms import Forms, forms_of, model_relationship_types, resolve_type
from .findings import Finding, at
from .names import Contents, key
from .rdf import ARCH, DCT, PROV, RDF, SKOS, ModelError, ModelFile, literal, local, mint, nn, sparql_string, triples

REPORT = "add-model-report.txt"
REPORT_JSON = "add-model-report.json"
SPEC_KEYS = {"source", "sources", "lang", "elements", "relationships"}
ELEMENT_KEYS = {"key", "name", "type", "definition", "folder", "source", "duplicate"}
RELATIONSHIP_KEYS = {"key", "type", "from", "to", "definition", "source", "duplicate"}


def load_spec(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.endswith((".yaml", ".yml")):
        try:
            import yaml
        except ImportError:
            raise ModelError("PyYAML is not installed: install it, or write the spec as JSON") from None
        spec = yaml.safe_load(text)
    else:
        spec = json.loads(text)
    if not isinstance(spec, dict):
        raise ModelError(f"{path}: a spec is a mapping with elements and relationships")
    return spec


def add_content(model_path, spec_path, outdir, write=False, out=None, fix=True, agent=None, as_json=False):
    """Run the command; returns the exit code (0 written or would be, 1 problems found).

    `agent` is the IRI of the agent that runs the skill, named in the record of the edit. The
    report is saved as text and as JSON; `as_json` prints the JSON one.
    """
    os.makedirs(outdir, exist_ok=True)
    spec = load_spec(spec_path)
    model = ModelFile(model_path)
    writer.clear(model, outdir, os.path.join(outdir, REPORT), os.path.join(outdir, REPORT_JSON))
    agent = _agent(model, agent) if agent else None
    spec_dir = os.path.dirname(os.path.abspath(spec_path))  # a source's file is found from the spec
    forms, table, contents = Forms(), ElementTypes(), Contents(model)
    c = model.compact
    problems, warnings = [], []
    planned = []  # (subject, predicate, object, graph kind)

    def add(s, p, o, kind="semantic"):
        planned.append((nn(s), nn(p), o if not isinstance(o, str) else nn(o), kind))

    def problem(where, text):
        problems.append(at(where, text))

    def warn(where, text):
        warnings.append(at(where, text))

    for k in sorted(set(spec) - SPEC_KEYS):
        problems.append(f"unknown key {k!r}: a spec has {', '.join(sorted(SPEC_KEYS))}")
    docs, why = sources.documents(spec, spec_dir)
    problems += why
    lang = spec.get("lang") or model.lang
    element_specs = _entries(spec, "elements", problems)
    relationship_specs = _entries(spec, "relationships", problems)
    if not element_specs and not relationship_specs and not problems:
        problems.append("the spec adds nothing: give elements or relationships")
    unknown = table.unknown_metamodels(model)
    if unknown:
        warnings.append(f"the model conforms to {', '.join(c(m) for m in unknown)}, which la-gram does not bundle: "
                        "a type of it is given by IRI, and is not checked")

    # -- keys: a name the spec gives an entry, for its relationships and for the report
    keys = {}
    for kind, items in (("element", element_specs), ("relationship", relationship_specs)):
        for i, x in enumerate(items, 1):
            if not isinstance(x, dict) or "key" not in x:
                continue
            k = x["key"]
            if not isinstance(k, str) or not k.strip() or "\n" in k:
                problems.append(at(f"{kind} {i}", "key is one line of text: the entry's name in the spec"))
            elif k in keys:
                problems.append(at(f"{kind} {i}", f"key {k!r} is {keys[k]}'s too"))
            else:
                keys[k] = f"{kind} {i}"

    # -- elements
    new_elements = []
    for i, e in enumerate(element_specs, 1):
        where = f"element {i}"
        if not isinstance(e, dict):
            problem(where, f"an element is a mapping with name and type")
            continue
        for k in sorted(set(e) - ELEMENT_KEYS):
            problem(where, f"unknown key {k!r}: an element has {', '.join(sorted(ELEMENT_KEYS))}")
        label = e.get("name")
        if not isinstance(label, str) or not label.strip() or "\n" in label.strip():
            problem(where, f"name is required, one line of text")
            continue
        label = label.strip()
        where = f"element {i} ({label})"
        type_iri, why, warning = resolve(model, table, contents, e.get("type"))
        if why:
            problem(where, f"{why}")
            continue
        if warning:
            warn(where, f"{warning}")
        meant = e.get("duplicate") is True
        same = [x for x in contents.elements if x["type"] == type_iri and key(x["label"]) == key(label)]
        if same and not meant:
            # Left out, so that a relationship naming it finds the model's element alone.
            problem(where, f"the model has {_a(table.label(type_iri))} named {same[0]['label']!r}, "
                            f"{c(same[0]['iri'])}: refer to it by name, or set duplicate: true if another is meant")
            continue
        earlier = [x for x in new_elements if x["type"] == type_iri and key(x["label"]) == key(label)]
        if earlier and not meant:
            problem(where, f"element {earlier[0]['n']} of the spec is {_a(table.label(type_iri))} of that "
                            "name too: set duplicate: true if two are meant")
            continue
        others = sorted({table.label(x["type"]) for x in contents.elements
                         if key(x["label"]) == key(label) and x["type"] and x["type"] != type_iri})
        if others:
            warn(where, f"the model has an element of that name already, "
                            f"{' and '.join(_a(o) for o in others)}: is the new one another thing?")
        definition = e.get("definition")
        if definition is not None and (not isinstance(definition, str) or not definition.strip()):
            problem(where, f"definition is text")
            definition = None
        folder = None
        if e.get("folder") is not None:
            folder, why = _folder(model, e["folder"])
            if why:
                problem(where, f"{why}")
        new_elements.append({"n": i, "key": e.get("key"), "label": label, "type": type_iri,
                             "iri": mint(model.namespace, "element"),
                             "definition": definition.strip() if definition else None, "folder": folder,
                             "own": "source" in e, "sources": e.get("source"), "where": where})

    # -- relationships
    new_rels = []
    spaces, used_types = table.spaces(model), set(model_relationship_types(model))
    for i, r in enumerate(relationship_specs, 1):
        where = f"relationship {i}"
        if not isinstance(r, dict):
            problem(where, f"a relationship is a mapping with type, from and to")
            continue
        for k in sorted(set(r) - RELATIONSHIP_KEYS):
            problem(where, f"unknown key {k!r}: a relationship has {', '.join(sorted(RELATIONSHIP_KEYS))}")
        where = f"relationship {i} ({r.get('from') or '?'} → {r.get('to') or '?'})"
        if not r.get("type"):
            problem(where, f"type is required")
            continue
        rtype, why = resolve_type(model, forms, r["type"])
        if why:
            problem(where, f"{why}")
            continue
        if namespace(rtype) in table.known and namespace(rtype) not in spaces and rtype not in used_types:
            # Checked here as an element's type is: no shape of the model's metamodels names the class,
            # so la-gram-git check passes a relationship of it.
            problem(where, f"{c(rtype)} is a relationship type of {', '.join(table.metamodels_of(rtype))}, "
                            f"which the model does not conform to (it conforms to {table.conforms_to(model)})")
            continue
        ends = []
        for side in ("from", "to"):
            iri, why = _end(model, contents, new_elements, r.get(side), keys)
            if why:
                problem(where, f"{side}: {why}")
            ends.append(iri)
        if None in ends:
            continue
        source, target = ends
        predicate, pointer, w = forms_of(model, forms, rtype)
        warnings += [at(where, x) for x in w]
        if not predicate:
            problem(where, f"which predicate a {local(rtype)} stands for is not known: it is in no "
                            "metamodel la-gram bundles, and no relationship of the model has it")
            continue
        meant = r.get("duplicate") is True
        same = [x for x in contents.relationships
                if x["type"] == rtype and forms.same_ends(rtype, (source, target), (x["source"], x["target"]))]
        if same and not meant:
            problem(where, f"the model has this {local(rtype)} already, {c(same[0]['iri'])}: "
                            "set duplicate: true if another is meant")
        earlier = [x for x in new_rels
                   if x["type"] == rtype and forms.same_ends(rtype, (source, target), (x["source"], x["target"]))]
        if earlier and not meant:
            problem(where, f"relationship {earlier[0]['n']} of the spec is the same: set duplicate: true "
                            "if two are meant")
        definition = r.get("definition")
        if definition is not None and (not isinstance(definition, str) or not definition.strip()):
            problem(where, f"definition is text")
            definition = None
        new_rels.append({"n": i, "key": r.get("key"), "type": rtype, "source": source, "target": target,
                         "predicate": predicate,
                         "pointer": pointer, "iri": mint(model.namespace, "relationship"),
                         "definition": definition.strip() if definition else None,
                         "own": "source" in r, "sources": r.get("source"), "where": where})

    # -- sources: the change's, read once, and each entry's own
    extra = [{"iri": x["iri"], "label": x["label"]} for x in new_elements]
    shared, whys = sources.resolve_sources(model, contents, spec.get("source"), spec_dir, docs, extra)
    problems += [f"source: {why}" for why in whys]
    unsourced = []
    for entry in new_elements + new_rels:
        whys = []
        if entry["own"]:
            entry["sources"], whys = sources.resolve_sources(model, contents, entry["sources"], spec_dir, docs, extra)
            problems += [at(entry["where"], f"source: {why}") for why in whys]
        else:
            entry["sources"] = shared
        if not entry["sources"] and not whys:
            unsourced.append(entry["where"])
    if unsourced:
        warnings.append(Finding(f"{len(unsourced)} added without a source (prov:wasDerivedFrom): "
                                f"{'; '.join(unsourced)}. Give source: for the change or the entry: the decision, "
                                "document or recording it comes from", [findings.entry(w) for w in unsourced]))

    report = [f"model: {model.label(model.model_iri)} ({os.path.basename(model.path)}), conforms to "
              + (", ".join(table.metamodels.get(m, {}).get("label", c(m)) for m in model.metamodels) or "no metamodel"),
              f"elements to add: {len(new_elements)}  relationships to add: {len(new_rels)}"]
    derived, numbers = sources.derived_from(c, new_elements + new_rels)

    def mark(x):
        return f"; {numbers(x)}" if numbers(x) else ""
    for x in new_elements:
        place = f", in {_folder_name(model, x['folder'])}" if x["folder"] else ""
        report.append(f"  + {table.label(x['type'])} {x['label']!r} {c(x['iri'])}{place}{mark(x)}")
    for x in new_rels:
        report.append(f"  + {local(x['type'])}: {contents.label(x['source'], extra)} → "
                      f"{contents.label(x['target'], extra)} {c(x['iri'])}{mark(x)}")
    report += derived
    result = {"command": f"{COMMAND} add", "version": __version__, "model": os.path.abspath(model_path),
              "spec": os.path.abspath(spec_path), "outcome": "refused", "written_to": None, "checked_file": None,
              "elements": [{"entry": findings.entry(x["where"]), "key": x["key"], "name": x["label"],
                            "type": table.label(x["type"]),
                            "type_iri": x["type"], "iri": x["iri"], "folder": x["folder"], "sources": x["sources"]}
                           for x in new_elements],
              "relationships": [{"entry": findings.entry(x["where"]), "key": x["key"], "type": local(x["type"]),
                                 "type_iri": x["type"],
                                 "iri": x["iri"], "from": x["source"], "to": x["target"],
                                 "from_name": contents.label(x["source"], extra),
                                 "to_name": contents.label(x["target"], extra), "sources": x["sources"]}
                                for x in new_rels]}
    if problems:
        return _finish(outdir, report, problems, warnings, result, as_json)

    # -- the statements la-gram would write for them
    for x in new_elements:
        E = x["iri"]
        add(E, RDF + "type", x["type"])
        add(E, SKOS + "prefLabel", literal(x["label"], lang=lang))
        add(E, ARCH + "inModel", model.model_iri)
        if x["definition"]:
            add(E, SKOS + "definition", literal(x["definition"], lang=lang))
        # What the skill adds is a proposal, for a person to approve or take out.
        add(E, ARCH + "approvalState", ARCH + "Proposed")
        if x["folder"]:
            add(E, DCT + "isPartOf", x["folder"], "model")
        for s in x["sources"]:
            add(E, PROV + "wasDerivedFrom", s, "provenance")
    for x in new_rels:
        R = x["iri"]
        add(R, RDF + "type", x["type"])
        add(R, ARCH + "source", x["source"])
        add(R, ARCH + "target", x["target"])
        add(R, ARCH + "inModel", model.model_iri)
        add(R, ARCH + "approvalState", ARCH + "Proposed")
        add(x["source"], x["pointer"], R)
        add(x["source"], x["predicate"], x["target"])
        add(R, RDF + "reifies", ox.Triple(nn(x["source"]), nn(x["predicate"]), nn(x["target"])))
        if x["definition"]:
            add(R, SKOS + "definition", literal(x["definition"], lang=lang))
        for s in x["sources"]:
            add(R, PROV + "wasDerivedFrom", s, "provenance")

    new_store = ox.Store()
    new_store.extend(model.store)
    new_store.extend(ox.Quad(s, p, o, model.graph(kind)) for s, p, o, kind in planned)
    # Recorded as la-gram records an edit: what changed, when, with what.
    activity, stamped, stamps, replaced = provenance.stamp(model, new_store, [(s, p, o) for s, p, o, _ in planned],
                                                           agent=agent)
    for t in replaced:
        for q in list(new_store.quads_for_pattern(t.subject, t.predicate, t.object)):
            new_store.remove(q)
    new_store.extend(ox.Quad(s, p, o, model.graph(kind)) for s, p, o, kind in stamps)
    expected = {ox.Triple(s, p, o) for s, p, o, _ in planned + stamps} - triples(model.store)
    expected_removed = set(replaced) & triples(model.store)
    report.append(f"statements planned: {len(expected)} new, {len(expected_removed)} replaced")
    by = f"by {c(agent)} " if agent else ""
    report.append(f"recorded as an edit {by}with {provenance.NAME} {provenance.__version__}: {c(activity)}, "
                  f"on {len(stamped)} concepts (the model, what it adds, and the elements a relationship starts at)")
    report.append("everything added is marked Proposed, for a person to approve"
                  + (f", and attributed to {c(agent)}" if agent else ""))
    if new_elements and not model.ask("ASK { ?n a av:ArchNode }"):
        warnings.append("the model has no drawing: la-gram, when it opens it, places every element in a grid on its "
                        "first diagram, with the relationships between them, and saves them so. Draw a view of what "
                        "matters with la-view first, or tell the user")

    # What la-gram-git finds is named with the entry that added the concept, or the relationship added to it.
    concepts = findings.Concepts(contents)
    for x in new_elements:
        concepts.add(findings.entry(x["where"]), iris=[x["iri"]], names=[x["label"]], type_label=table.label(x["type"]))
    for x in new_rels:
        concepts.add(findings.entry(x["where"]), iris=[x["iri"]], ends=[x["source"], x["target"]],
                     predicate=x["predicate"], type_=x["type"])
    written = writer.write_checked(model, new_store, expected, outdir, fix=fix, check=fix,
                                   expected_removed=expected_removed, entries_of=concepts.entries_of)
    report += written.report
    problems += written.problems
    warnings += written.warnings
    result["checked_file"] = written.path if written.store is not None else None
    if not problems:
        target = model_path if write else out
        if target:
            writer.install(written, target)
            report.append(f"WRITTEN: {target}")
            result.update(outcome="written", written_to=os.path.abspath(target))
        else:
            report.append(f"dry run: the model is unchanged; the checked result is {written.path} "
                          "(run again with --write, or --out FILE)")
            result["outcome"] = "dry_run"
    return _finish(outdir, report, problems, warnings, result, as_json)


def _a(name):
    """The name with its article: a Data Object, an Application Component."""
    return f"{'an' if name[:1].lower() in 'aeiou' else 'a'} {name}"


def _entries(spec, name, problems):
    value = spec.get(name)
    if value is None:
        return []
    if not isinstance(value, list):
        problems.append(f"{name} is a list")
        return []
    return value


def _end(model, contents, new_elements, ref, keys=None):
    """The element a relationship's end means: (IRI, None) or (None, why).

    The key of an element the spec adds is looked for first, as written. A name is looked for
    among the elements the spec adds and the model's, as written, then as a person reads it; an
    IRI or prefix:local must be one of them, or another concept of the model.
    """
    if ref is None or not str(ref).strip():
        return None, "an element's key, name or IRI is required"
    if isinstance(ref, str) and keys and ref in keys:
        found = [x for x in new_elements if x["key"] == ref]
        if found:
            return found[0]["iri"], None
        return None, f"{ref} is the key of {keys[ref]}, " + (
            "which has a problem" if keys[ref].startswith("element") else "not of an element")
    ref = str(ref).strip()
    extra = [{"iri": x["iri"], "label": x["label"]} for x in new_elements]
    if iri_like(model, ref):
        try:
            iri = model.expand(ref)
        except ModelError as e:
            return None, str(e)
        if iri in {x["iri"] for x in extra} or model.exists(iri):
            return iri, None
        return None, f"{ref} is not in the model"
    found, why = contents.find(ref, extra)
    return (found["iri"], None) if found else (None, why)


def _folder(model, ref):
    """A folder of the model, by name or IRI: (IRI, None) or (None, why)."""
    rows = model.select(f"""SELECT DISTINCT ?f WHERE {{ ?f a arch:Folder .
        {{ ?f schema:name ?n }} UNION {{ ?f <http://schema.org/name> ?n }} UNION {{ ?f skos:prefLabel ?n }}
        FILTER(STR(?n) = {sparql_string(str(ref))}) }}""")
    if len(rows) == 1:
        return rows[0]["f"], None
    if len(rows) > 1:
        return None, f"{len(rows)} folders are named {ref!r}: give the folder's IRI"
    if iri_like(model, ref):
        iri = model.expand(ref)
        if model.ask(f"ASK {{ <{iri}> a arch:Folder }}"):
            return iri, None
    names = sorted({r["n"] for r in model.select("""SELECT ?n WHERE { ?f a arch:Folder .
        { ?f schema:name ?n } UNION { ?f <http://schema.org/name> ?n } UNION { ?f skos:prefLabel ?n } }""")})
    return None, (f"folder {ref!r} is no folder of the model"
                  + (f" (it has: {', '.join(repr(n) for n in names)})" if names else " (it has none)"))


def _folder_name(model, iri):
    """A folder's name: la-gram writes it as schema:name, which model.label does not read."""
    rows = model.select(f"""SELECT ?n WHERE {{ {{ <{iri}> schema:name ?n }} UNION {{ <{iri}> <http://schema.org/name> ?n }}
        UNION {{ <{iri}> skos:prefLabel ?n }} }} ORDER BY ?n""")
    return rows[0]["n"] if rows else local(iri)


def _agent(model, ref):
    """The agent's IRI: a full IRI, <IRI>, or prefix:local. Not a bare name, which would be one of the model's."""
    if ":" not in str(ref):
        raise ModelError(f"the agent is named by an IRI, such as https://example.org/agents/drafter, not {ref!r}")
    return model.expand(ref)


def _finish(outdir, report, problems, warnings, result, as_json=False):
    """Save the report as text and as JSON, print one of them, and return the exit code."""
    report = report + ["warnings:"] + ([f"  - {w}" for w in warnings] or ["  none"])
    if problems:
        report += ["problems:"] + [f"  - {p}" for p in problems]
    path = os.path.join(outdir, REPORT)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")
    code = 1 if problems else 0
    result = {**result, "exit": code, "problems": findings.as_json(problems, f"{COMMAND} add"),
              "warnings": findings.as_json(warnings, f"{COMMAND} add"), "report": path,
              "report_json": os.path.join(outdir, REPORT_JSON)}
    text = json.dumps(result, indent=2, ensure_ascii=False)
    with open(result["report_json"], "w", encoding="utf-8") as f:
        f.write(text + "\n")
    if as_json:
        print(text)
    else:
        print("\n".join(report))
        print(f"report: {path}")
    return code
