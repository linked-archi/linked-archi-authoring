"""Add a diagram to a model file from a YAML or JSON spec: a dry run unless --write or --out.

The spec names boxes and lines (references/spec-format.md). The command finds them in the
model, routes the lines, checks the drawing and the model, plans the statements la-gram
would write for the view, and then:

  1. writes the changed model into the work directory and has `la-gram-git fix` put it
     in la-gram's form;
  2. reads it back and proves that exactly the planned statements were added, none removed;
  3. runs `la-gram-git check` on it, and the view's own checks;
  4. draws a preview.

Only when all of that passes, and --write or --out is given, is the file put in place. A spec
with a problem is drawn as it stands, the boxes and lines at fault in red, and goes no further.
"""
import json
import os

import pyoxigraph as ox

from . import checks, geometry, provenance, render, writer
from .forms import Forms, forms_of, resolve_type
from .rdf import (AM4, ARCH, DCT, PROV, RDF, SKOS, VIS, ModelError, ModelFile, double, literal, local,
                  mint, mint_shape, nn, part, sparql_string, triples)

DEFAULT_W, DEFAULT_H = 120, 55
REPORT = "add-view-report.txt"
VERB = {"ReadAccess": "reads", "WriteAccess": "writes", "ReadWriteAccess": "reads and writes",
        "Access": "accesses", "Flow": "flows to", "Serving": "serves", "Triggering": "triggers"}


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
        raise ModelError(f"{path}: a spec is a mapping with view, nodes and links")
    return spec


def _element_by_label(model, label):
    return [r["e"] for r in model.select(f"""SELECT DISTINCT ?e WHERE {{ ?e skos:prefLabel ?l .
        FILTER(STR(?l) = {sparql_string(label)})
        FILTER NOT EXISTS {{ ?e a arch:View }} FILTER NOT EXISTS {{ ?e arch:source ?s }}
        FILTER NOT EXISTS {{ ?e a arch:Model }} FILTER NOT EXISTS {{ ?e a arch:Folder }} }} ORDER BY ?e""")]


def _folder(model, ref):
    rows = model.select(f"""SELECT DISTINCT ?f WHERE {{ ?f a arch:Folder .
        {{ ?f schema:name ?n }} UNION {{ ?f <http://schema.org/name> ?n }} UNION {{ ?f skos:prefLabel ?n }}
        FILTER(STR(?n) = {sparql_string(str(ref))}) }}""")
    if len(rows) == 1:
        return rows[0]["f"], None
    if len(rows) > 1:
        return None, f"{len(rows)} folders are named {ref!r}; give the folder's IRI"
    iri = model.expand(ref)
    if model.ask(f"ASK {{ <{iri}> a arch:Folder }}"):
        return iri, None
    return None, f"view.folder {ref!r} is no arch:Folder of the model, by name or IRI"


def _type_of(model, iri):
    rows = model.select(f"SELECT ?t WHERE {{ <{iri}> a ?t FILTER(!STRSTARTS(STR(?t), STR(arch:))) }} ORDER BY ?t")
    return rows[0]["t"] if rows else None


def add_view(model_path, spec_path, outdir, write=False, out=None, fix=True, png=True, agent=None):
    """Run the command; returns the exit code (0 written or would be, 1 problems found).

    `agent` is the IRI of the agent that runs the skill, named in the record of the edit.
    """
    os.makedirs(outdir, exist_ok=True)
    spec = load_spec(spec_path)
    model = ModelFile(model_path)
    agent = _agent(model, agent) if agent else None
    forms = Forms()
    problems, warnings, resolution = [], [], []
    faults = {"boxes": set(), "links": set()}  # what the preview of a refused spec draws in red
    c = model.compact
    planned = []  # (subject, predicate, object, graph kind)

    def add(s, p, o, kind="semantic"):
        planned.append((s if not isinstance(s, str) else nn(s), nn(p), o if not isinstance(o, str) else nn(o), kind))

    def problem(text, box=None, link=None):
        problems.append(text)
        if box:
            faults["boxes"].add(box)
        if link:
            faults["links"].add(link)

    # -- the view
    vspec = spec.get("view") or {}
    label = vspec.get("label")
    if not label or not isinstance(label, str):
        raise ModelError("view.label is required")
    svg_path = os.path.join(outdir, render.slug(label) + ".svg")
    writer.clear(model, outdir, svg_path, os.path.splitext(svg_path)[0] + ".png",
                 os.path.join(outdir, REPORT))
    lang = vspec.get("lang") or model.lang
    existing = [r["v"] for r in model.select(f"""SELECT DISTINCT ?v WHERE {{ ?v a arch:View ; skos:prefLabel ?l .
        FILTER(STR(?l) = {sparql_string(label)}) }} ORDER BY ?v""")]
    reuse = False
    if existing:
        view_iri = existing[0]
        drawn = int(model.select(f"SELECT (COUNT(?x) AS ?n) WHERE {{ ?x av:view <{view_iri}> }}")[0]["n"])
        if vspec.get("use_existing") and len(existing) == 1 and drawn == 0 \
                and model.ask(f"ASK {{ <{view_iri}> a arch:Diagram }}"):
            reuse = True
            vp = model.select(f"SELECT ?vp WHERE {{ <{view_iri}> arch:viewConformsToViewpoint ?vp }}")
            if vp:
                warnings.append(f"the view keeps its viewpoint {local(vp[0]['vp'])}: check that every box fits it")
            if vspec.get("viewpoint") or vspec.get("folder"):
                warnings.append("view.viewpoint and view.folder are left as they are on an existing view")
        else:
            problems.append(f"a view named {label!r} exists ({c(view_iri)}); choose another name, or set "
                            "view.use_existing: true if it is an empty diagram")
    else:
        if vspec.get("use_existing"):
            warnings.append(f"use_existing: there is no view named {label!r}, so a new one is made")
        view_iri = mint(model.namespace, "view")
    folder_iri = None
    if vspec.get("folder") and not reuse:
        folder_iri, why = _folder(model, vspec["folder"])
        if why:
            problems.append(why)
    viewpoint = model.expand(vspec["viewpoint"]) if vspec.get("viewpoint") and not reuse else None

    # -- boxes
    nodes = {}
    for key, n in (spec.get("nodes") or {}).items():
        n = dict(n or {})
        n.setdefault("w", DEFAULT_W)
        n.setdefault("h", DEFAULT_H)
        for f in ("x", "y", "w", "h"):
            if not isinstance(n.get(f), int) or isinstance(n.get(f), bool):
                problem(f"box {key}: {f} must be a whole number", box=key)
                n[f] = int(n.get(f) or 0) if isinstance(n.get(f), (int, float)) else 0
        if n["w"] <= 0 or n["h"] <= 0:
            problem(f"box {key}: w and h must be positive", box=key)
        e = None
        if n.get("element"):
            e = model.expand(n["element"])
            if not model.exists(e):
                problem(f"box {key}: element {n['element']} is not in the model", box=key)
                e = None
        elif n.get("label"):
            found = _element_by_label(model, n["label"])
            if len(found) == 1:
                e = found[0]
            else:
                problem(f"box {key}: the name {n['label']!r} matches {len(found)} elements"
                        + (": " + ", ".join(c(x) for x in found) if found else ""), box=key)
        else:
            problem(f"box {key}: give element or label", box=key)
        n["iri"] = e
        if e:
            t = _type_of(model, e)
            n["label_"], n["type_"] = model.label(e), (local(t) if t else "?")
            resolution.append(f"  box {key:14} {n['label_']} [{n['type_']}] {c(e)}")
        nodes[key] = n
    shown = {}
    for key, n in nodes.items():
        if n["iri"] and n["iri"] in shown:
            problem(f"boxes {shown[n['iri']]} and {key} both show {n.get('label_')}: la-gram draws an element "
                    "once in a view", box=key)
            faults["boxes"].add(shown[n["iri"]])
        elif n["iri"]:
            shown[n["iri"]] = key
        if n.get("parent") and n["parent"] not in nodes:
            problem(f"box {key}: parent {n['parent']} is not a box of the spec", box=key)
            n["parent"] = None
    for key in nodes:  # a cycle of parents would never end
        seen, p = {key}, nodes[key].get("parent")
        while p:
            if p in seen:
                problem(f"box {key}: its parents form a cycle", box=key)
                nodes[key]["parent"] = None
                break
            seen.add(p)
            p = nodes[p].get("parent")
    for key, n in nodes.items():
        p = n.get("parent")
        if p and n["iri"] and nodes[p]["iri"] and not model.ask(f"""ASK {{
                {{ ?r arch:source <{nodes[p]['iri']}> ; arch:target <{n['iri']}> }} UNION
                {{ ?r arch:source <{n['iri']}> ; arch:target <{nodes[p]['iri']}> }} }}"""):
            warnings.append(f"box {key} is drawn inside {p}, and no relationship joins them")

    # -- lines
    links, creates = [], []
    for idx, lk in enumerate(spec.get("links") or []):
        lk = dict(lk or {})
        lk["n"] = number = idx + 1
        name = f"link {number} ({lk.get('from')} → {lk.get('to')})"
        s, t = nodes.get(lk.get("from")), nodes.get(lk.get("to"))
        if not s or not t:
            problem(f"{name}: from and to must be boxes of the spec")
            continue
        lk["rel"], rtype = None, None
        if lk.get("type"):
            rtype, why = resolve_type(model, forms, lk["type"])
            if why:
                problem(f"{name}: {why}", link=number)
        if lk.get("relationship"):
            r = model.expand(lk["relationship"])
            ends = model.select(f"SELECT ?s ?t WHERE {{ <{r}> arch:source ?s ; arch:target ?t }}")
            if not ends:
                problem(f"{name}: relationship {lk['relationship']} is not in the model", link=number)
            elif (ends[0]["s"], ends[0]["t"]) != (s["iri"], t["iri"]):
                problem(f"{name}: {lk['relationship']} runs {c(ends[0]['s'])} → {c(ends[0]['t'])}, "
                        f"not {lk['from']} → {lk['to']}", link=number)
            else:
                lk["rel"], rtype = r, _type_of(model, r)
        elif s["iri"] and t["iri"] and not (lk.get("type") and not rtype):
            if rtype:
                rows = model.select(f"""SELECT ?r WHERE {{ ?r a <{rtype}> ; arch:source <{s['iri']}> ;
                    arch:target <{t['iri']}> }} ORDER BY ?r""")
            else:
                rows = model.select(f"""SELECT ?r ?ty WHERE {{ ?r arch:source <{s['iri']}> ; arch:target <{t['iri']}> ;
                    a ?ty FILTER(!STRSTARTS(STR(?ty), STR(arch:))) }} ORDER BY ?r""")
                kinds = sorted({r["ty"] for r in rows})
                if len(kinds) > 1:
                    problem(f"{name}: several kinds of relationship join them "
                            f"({', '.join(local(k) for k in kinds)}); give type", link=number)
                    rows = []
                elif rows:
                    rtype = kinds[0]
            if lk.get("pick"):
                pick = model.expand(lk["pick"])
                rows = [r for r in rows if r["r"] == pick]
            if len(rows) > 1:
                warnings.append(f"{name}: {len(rows)} relationships alike; drew {c(rows[0]['r'])} "
                                f"(the others: {', '.join(c(r['r']) for r in rows[1:])}); set pick to choose")
            if rows:
                lk["rel"] = rows[0]["r"]
            elif lk.get("create"):
                if not rtype:
                    problem(f"{name}: create needs a type", link=number)
                else:
                    creates.append((idx, lk, rtype))
            else:
                other = model.select(f"""SELECT DISTINCT ?ty WHERE {{ ?r arch:source <{s['iri']}> ;
                    arch:target <{t['iri']}> ; a ?ty FILTER(!STRSTARTS(STR(?ty), STR(arch:))) }}""")
                hint = f" (they have: {', '.join(sorted(local(r['ty']) for r in other))})" if other else ""
                problem(f"{name}: no {local(rtype) + ' ' if rtype else ''}relationship "
                        f"{s.get('label_')} → {t.get('label_')}{hint}; add create to add one", link=number)
        lk["type_iri"] = rtype
        try:
            if lk.get("points"):
                lk["route"] = [tuple(int(v) for v in p) for p in lk["points"]]
            elif lk.get("bends"):
                bends = [tuple(int(v) for v in p) for p in lk["bends"]]
                lk["route"] = [geometry.attach(geometry.box(s), bends[0])] + bends + \
                              [geometry.attach(geometry.box(t), bends[-1])]
            else:
                lk["route"] = geometry.auto_route(geometry.box(s), geometry.box(t))
        except (ValueError, TypeError) as e:
            problem(f"{name}: {e}", link=number)
            lk["route"] = [(s["x"], s["y"]), (t["x"], t["y"])]
        links.append(lk)

    # -- relationships to add
    new_rels = []
    for idx, lk, rtype in creates:
        s, t = nodes[lk["from"]], nodes[lk["to"]]
        cr = lk["create"] if isinstance(lk["create"], dict) else {}
        predicate, pointer, w = forms_of(model, forms, rtype)
        warnings += w
        if cr.get("predicate"):
            predicate = model.expand(cr["predicate"])
        if not predicate:
            problem(f"link {idx + 1}: which predicate a {local(rtype)} stands for is not known; set create.predicate",
                    link=idx + 1)
            continue
        derived, definition = cr.get("derivedFrom"), cr.get("definition")
        if derived == "auto":
            # ArchiMate's DR3 for one case: an Assignment, then the line's own kind of access. Its premises
            # are taken as the rules take them: relationships that hold, their triple asserted, not a
            # potential derivation nothing has confirmed, which is a proposition.
            assigned = forms_of(model, forms, AM4 + "Assignment")[0]
            rows = model.select(f"""SELECT ?asg ?fn ?orig WHERE {{
                <{s['iri']}> <{assigned}> ?fn .
                ?asg a am4:Assignment ; arch:source <{s['iri']}> ; arch:target ?fn .
                ?fn <{predicate}> <{t['iri']}> .
                ?orig a <{rtype}> ; arch:source ?fn ; arch:target <{t['iri']}> .
                {_unconfirmed('?asg', f"<{s['iri']}>", 1)}
                {_unconfirmed('?orig', '?fn', 2)} }} ORDER BY ?fn ?asg""")
            if not rows:
                problem(f"link {idx + 1}: derivedFrom auto found no Assignment from {s['label_']} to a "
                        f"behaviour with a {local(rtype)} to {t['label_']}, both stated in the model", link=idx + 1)
                continue
            derived = sorted({r["asg"] for r in rows} | {r["orig"] for r in rows})
            if not definition:
                behaviours = " and ".join(model.label(f) for f in sorted({r["fn"] for r in rows}))
                definition = (f"Derived by ArchiMate's DR3: {s['label_']} is assigned to {behaviours}, which "
                              f"{VERB.get(local(rtype), 'relates to')} {t['label_']}.")
        elif derived:
            derived = [model.expand(d) for d in (derived if isinstance(derived, list) else [derived])]
            for d in derived:
                if not model.exists(d):
                    problem(f"link {idx + 1}: derivedFrom {d} is not in the model", link=idx + 1)
        rel = mint(model.namespace, "relationship")
        lk["rel"] = rel
        new_rels.append({"iri": rel, "type": rtype, "s": s["iri"], "t": t["iri"], "predicate": predicate,
                         "pointer": pointer, "derived": derived or [], "definition": definition})

    drawn = {}
    for lk in links:
        if not lk.get("rel"):
            continue
        if lk["rel"] in drawn:
            problem(f"link {lk['n']}: {c(lk['rel'])} is drawn already by link {drawn[lk['rel']]}; "
                    "la-gram draws a relationship once in a view", link=lk["n"])
        drawn[lk["rel"]] = lk["n"]
        how = "added, Proposed" if any(r["iri"] == lk["rel"] for r in new_rels) else "existing"
        resolution.append(f"  link {lk['n']:<3} {lk['from']} → {lk['to']}: "
                          f"{local(lk['type_iri']) if lk.get('type_iri') else '?'} {c(lk['rel'])} ({how})")

    crossings = geometry.check_geometry(nodes, links, problems, warnings, faults)
    state = "existing, empty" if reuse else ("the name is taken" if existing else "new")
    report = [f"view: {label} ({c(view_iri)}), {state}",
              f"boxes: {len(nodes)}  lines: {len(links)}  relationships to add: {len(new_rels)}  crossings: {crossings}",
              "resolution:"] + resolution
    if problems:
        svg, png_path = _draw_spec(nodes, links, faults, svg_path, png, label, len(problems))
        report.append(f"preview of the spec, what is wrong in red: {png_path or svg}")
        return _finish(outdir, report, problems, warnings)

    # -- the statements la-gram would write for it
    V = view_iri
    if not reuse:
        add(V, RDF + "type", nn(ARCH + "View"))
        add(V, RDF + "type", nn(ARCH + "Diagram"))
        add(V, ARCH + "inModel", nn(model.model_iri))
        add(V, SKOS + "prefLabel", literal(label, lang=lang))
        if viewpoint:
            add(V, ARCH + "viewConformsToViewpoint", nn(viewpoint))
        if folder_iri:
            add(V, DCT + "isPartOf", nn(folder_iri), "model")
    for r in new_rels:
        R = r["iri"]
        add(R, RDF + "type", nn(r["type"]))
        add(R, ARCH + "source", nn(r["s"]))
        add(R, ARCH + "target", nn(r["t"]))
        add(R, ARCH + "inModel", nn(model.model_iri))
        # A relationship the skill adds is a proposal, for a person to approve or take out.
        add(R, ARCH + "approvalState", nn(ARCH + "Proposed"))
        add(r["s"], r["pointer"], nn(R))
        add(r["s"], r["predicate"], nn(r["t"]))
        add(R, RDF + "reifies", ox.Triple(nn(r["s"]), nn(r["predicate"]), nn(r["t"])))
        if r["definition"]:
            add(R, SKOS + "definition", literal(r["definition"], lang=lang))
        for d in r["derived"]:
            add(R, PROV + "wasDerivedFrom", nn(d), "provenance")
    for member in dict.fromkeys([n["iri"] for n in nodes.values()] + [lk["rel"] for lk in links]):
        add(member, ARCH + "inView", nn(V))
    node_iri = {k: mint_shape(V, "node", model.namespace) for k in nodes}
    for k, n in nodes.items():
        N = node_iri[k]
        add(N, RDF + "type", nn(VIS + "ArchNode"), "views")
        add(N, VIS + "view", nn(V), "views")
        add(N, VIS + "archElement", nn(n["iri"]), "views")
        for f, p in (("x", "bounds-x"), ("y", "bounds-y"), ("w", "bounds-w"), ("h", "bounds-h")):
            add(N, VIS + p, double(n[f]), "views")
        if n.get("parent"):
            add(N, VIS + "inNode", nn(node_iri[n["parent"]]), "views")
    for lk in links:
        L = mint_shape(V, "link", model.namespace)
        add(L, RDF + "type", nn(VIS + "Link"), "views")
        add(L, VIS + "view", nn(V), "views")
        add(L, VIS + "archRelationship", nn(lk["rel"]), "views")
        add(L, VIS + "source", nn(node_iri[lk["from"]]), "views")
        add(L, VIS + "target", nn(node_iri[lk["to"]]), "views")
        add(L, VIS + "points", nn(part(L, "points", "0")), "views")
        pts = lk["route"]
        for i, (x, y) in enumerate(pts):
            cell, point = part(L, "points", str(i)), part(L, "point", str(i))
            add(cell, RDF + "first", nn(point), "views")
            add(cell, RDF + "rest", nn(part(L, "points", str(i + 1)) if i + 1 < len(pts) else RDF + "nil"), "views")
            add(point, RDF + "type", nn(VIS + "Point"), "views")
            add(point, VIS + "point-x", double(x), "views")
            add(point, VIS + "point-y", double(y), "views")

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
                  f"on {len(stamped)} concepts (the model, the view, what it draws and adds)")

    before = dict(checks.view_checks(model, model.store, V))
    for name, n in checks.view_checks(model, new_store, V):
        report.append(f"check {name}: {n}")
        if n > before.get(name, 0):
            problems.append(f"check failed: {name} ({n})")
    if new_rels:
        report.append("relationships added, marked Proposed for a person to approve"
                      + (f", attributed to {c(agent)}:" if agent else ":"))
        for r in new_rels:
            report.append(f"  {local(r['type'])} {c(r['iri'])}: {r['definition'] or ''}")
    svg, png_path = render.render_view(model, new_store, V, svg_path, png=png, title=label)
    report.append(f"preview: {png_path or svg}")
    if problems:
        return _finish(outdir, report, problems, warnings)

    # Without fix the file is not in la-gram's form, which `check` fails by design: both or neither.
    written = writer.write_checked(model, new_store, expected, outdir, fix=fix, check=fix,
                                   expected_removed=expected_removed)
    report += written.report
    problems += written.problems
    warnings += written.warnings
    if not problems:
        target = model_path if write else out
        if target:
            writer.install(written, target)
            report.append(f"WRITTEN: {target}")
        else:
            report.append(f"dry run: the model is unchanged; the checked result is {written.path} "
                          "(run again with --write, or --out FILE)")
    return _finish(outdir, report, problems, warnings)


def _agent(model, ref):
    """The agent's IRI: a full IRI, <IRI>, or prefix:local. Not a bare name, which would be one of the model's."""
    if ":" not in str(ref):
        raise ModelError(f"the agent is named by an IRI, such as https://example.org/agents/drafter, not {ref!r}")
    return model.expand(ref)


def _unconfirmed(resource, source, n):
    """A filter leaving out a potential derivation that nothing leads to from its source: unconfirmed.

    Each notation's rules declare their own certainty, so it is known by its local name, as la-gram knows it.
    """
    return (f"FILTER NOT EXISTS {{ {resource} ?certainty{n} ?level{n} . "
            f"FILTER(REGEX(STR(?certainty{n}), '[#/]derivationCertainty$') && REGEX(STR(?level{n}), '[#/]Potential$')) "
            f"FILTER NOT EXISTS {{ {source} ?leads{n} {resource} }} }}")


def _draw_spec(nodes, links, faults, svg_path, png, label, problems):
    """The spec as it stands, for a run that stops at a problem: what resolved, what is wrong in red."""
    def depth(key):
        d, p = 0, nodes[key].get("parent")
        while p and p in nodes and d < 50:
            d, p = d + 1, nodes[p].get("parent")
        return d

    boxes = [{"x": n["x"], "y": n["y"], "w": n["w"], "h": n["h"], "depth": depth(key),
              "label": n.get("label_") or n.get("label") or n.get("element") or key,
              "kind": n.get("type_") or "?", "fault": key in faults["boxes"]}
             for key, n in nodes.items() if n["w"] > 0 and n["h"] > 0]
    lines = [{"points": lk["route"], "kind": local(lk["type_iri"]) if lk.get("type_iri") else "",
              "fault": lk["n"] in faults["links"]} for lk in links]
    note = f"{problems} problem{'' if problems == 1 else 's'}, listed in the report" + (
        "; what is at fault in red" if faults["boxes"] or faults["links"] else "")
    return render.draw(boxes, lines, svg_path, png=png, title=label, note=note)


def _finish(outdir, report, problems, warnings):
    report = report + ["warnings:"] + ([f"  - {w}" for w in warnings] or ["  none"])
    if problems:
        report += ["problems:"] + [f"  - {p}" for p in problems]
    path = os.path.join(outdir, REPORT)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")
    print("\n".join(line for line in report if not line.startswith(("  box ", "  link "))))
    print(f"report: {path}")
    return 1 if problems else 0
