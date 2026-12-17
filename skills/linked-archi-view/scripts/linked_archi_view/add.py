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

from . import COMMAND, __version__, checks, findings, geometry, place, provenance, render, routes, sources, writer
from .elements import ElementTypes, namespace
from .findings import Finding
from .forms import Forms, forms_of, model_relationship_types, resolve_type
from .names import Contents
from .rdf import (AM4, ARCH, DCT, PROV, RDF, SKOS, VIS, ModelError, ModelFile, double, literal, local,
                  mint, mint_shape, nn, part, sparql_string, triples)

REPORT = "add-view-report.txt"
REPORT_JSON = "add-view-report.json"
SPEC_KEYS = {"view", "nodes", "links", "source", "sources"}
CREATE_KEYS = {"derivedFrom", "definition", "predicate", "source"}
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


def _turn(lk):
    """A line given the other way round from its relationship, which has no direction: drawn as the relationship
    runs, from its source's box to its target's, so that la-gram reads the line's ends as the relationship's."""
    lk["from"], lk["to"] = lk["to"], lk["from"]
    for k in ("points", "bends"):  # the corners, from the box it now starts at
        if isinstance(lk.get(k), list):
            lk[k] = lk[k][::-1]


def add_view(model_path, spec_path, outdir, write=False, out=None, fix=True, png=True, agent=None, as_json=False):
    """Run the command; returns the exit code (0 written or would be, 1 problems found).

    `agent` is the IRI of the agent that runs the skill, named in the record of the edit. The
    report is saved as text and as JSON; `as_json` prints the JSON one.
    """
    os.makedirs(outdir, exist_ok=True)
    spec = load_spec(spec_path)
    model = ModelFile(model_path)
    agent = _agent(model, agent) if agent else None
    forms, table = Forms(), ElementTypes()
    problems, warnings, resolution = [], [], []
    faults = {"boxes": set(), "links": set()}  # what the preview of a refused spec draws in red
    c = model.compact
    planned = []  # (subject, predicate, object, graph kind)

    def add(s, p, o, kind="semantic"):
        planned.append((s if not isinstance(s, str) else nn(s), nn(p), o if not isinstance(o, str) else nn(o), kind))

    def problem(text, box=None, link=None):
        """A problem with the boxes (a key, or several) and the line (its number) it is about, drawn in red."""
        boxes = (box,) if isinstance(box, str) else tuple(box or ())
        problems.append(Finding(text, [f"box {b}" for b in boxes] + ([f"link {link}"] if link else [])))
        faults["boxes"].update(boxes)
        if link:
            faults["links"].add(link)

    def about_view(text):
        return Finding(text, ["view"])

    for k in sorted(set(spec) - SPEC_KEYS):
        problem(f"unknown key {k!r}: a spec has {', '.join(sorted(SPEC_KEYS))}")
    spec_dir = os.path.dirname(os.path.abspath(spec_path))  # a source's file is found from the spec
    docs, why = sources.documents(spec, spec_dir)
    problems += why

    # -- the view
    vspec = spec.get("view") or {}
    label = vspec.get("label")
    if not label or not isinstance(label, str):
        raise ModelError("view.label is required")
    svg_path = os.path.join(outdir, render.slug(label) + ".svg")
    writer.clear(model, outdir, svg_path, os.path.splitext(svg_path)[0] + ".png",
                 os.path.join(outdir, REPORT), os.path.join(outdir, REPORT_JSON))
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
                warnings.append(about_view(f"the view keeps its viewpoint {local(vp[0]['vp'])}: check that every box "
                                           "fits it"))
            if vspec.get("viewpoint") or vspec.get("folder"):
                warnings.append(about_view("view.viewpoint and view.folder are left as they are on an existing view"))
        else:
            problems.append(about_view(f"a view named {label!r} exists ({c(view_iri)}); choose another name, or set "
                                       "view.use_existing: true if it is an empty diagram"))
    else:
        if vspec.get("use_existing"):
            warnings.append(about_view(f"use_existing: there is no view named {label!r}, so a new one is made"))
        view_iri = mint(model.namespace, "view")
    folder_iri = None
    if vspec.get("folder") and not reuse:
        folder_iri, why = _folder(model, vspec["folder"])
        if why:
            problems.append(about_view(why))
    viewpoint = model.expand(vspec["viewpoint"]) if vspec.get("viewpoint") and not reuse else None

    # -- boxes
    nodes, contents = {}, Contents(model)
    for key, n in (spec.get("nodes") or {}).items():
        n = dict(n or {})
        for f in ("x", "y", "w", "h"):  # what is not given, place.py gives
            if n.get(f) is None:
                n[f] = None
            elif not isinstance(n[f], int) or isinstance(n[f], bool):
                problem(f"box {key}: {f} must be a whole number", box=key)
                n[f] = int(n[f]) if isinstance(n[f], (int, float)) else 0
        if (n["x"] is None) != (n["y"] is None):
            problem(f"box {key}: give both x and y, or neither for la-view to place the box", box=key)
            n["x"], n["y"] = n["x"] or 0, n["y"] or 0
        if any(n[f] is not None and n[f] <= 0 for f in ("w", "h")):
            problem(f"box {key}: w and h must be positive", box=key)
        e = None
        if n.get("element"):
            e = model.expand(n["element"])
            if not model.exists(e):
                problem(f"box {key}: element {n['element']} is not in the model", box=key)
                e = None
        elif n.get("label"):
            # Matched as la-model matches a name: as written, else case, spaces, hyphens and underscores aside.
            found, why = contents.find(str(n["label"]))
            if found:
                e = found["iri"]
            else:
                problem(f"box {key}: {why.replace('give its IRI', 'give element')}", box=key)
        else:
            problem(f"box {key}: give element or label", box=key)
        n["iri"] = e
        if e:
            t = _type_of(model, e)
            n["label_"], n["type_"], n["type_iri_"] = model.label(e), (local(t) if t else "?"), t
            resolution.append(f"  box {key:14} {n['label_']} [{n['type_']}] {c(e)}")
        nodes[key] = n
    shown = {}
    for key, n in nodes.items():
        if n["iri"] and n["iri"] in shown:
            problem(f"boxes {shown[n['iri']]} and {key} both show {n.get('label_')}: la-gram draws an element "
                    "once in a view", box=(shown[n["iri"]], key))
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
    # Boxes without x and y get their places, and boxes without w or h their sizes, before lines are routed.
    pairs = [(lk.get("from"), lk.get("to")) for lk in spec.get("links") or []
             if isinstance(lk, dict) and lk.get("from") in nodes and lk.get("to") in nodes]
    placing = place.place(model, nodes, pairs, lambda text, key: problem(text, box=key))
    for key, n in nodes.items():
        p = n.get("parent")
        if p and n["iri"] and nodes[p]["iri"] and not model.ask(f"""ASK {{
                {{ ?r arch:source <{nodes[p]['iri']}> ; arch:target <{n['iri']}> }} UNION
                {{ ?r arch:source <{n['iri']}> ; arch:target <{nodes[p]['iri']}> }} }}"""):
            warnings.append(Finding(f"box {key} is drawn inside {p}, and no relationship joins them", [f"box {key}"]))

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
            runs = (ends[0]["s"], ends[0]["t"]) if ends else None
            if not ends:
                problem(f"{name}: relationship {lk['relationship']} is not in the model", link=number)
            elif runs == (s["iri"], t["iri"]) or (runs == (t["iri"], s["iri"]) and forms.undirected(_type_of(model, r))):
                if runs != (s["iri"], t["iri"]):
                    _turn(lk)
                    s, t = t, s
                lk["rel"], rtype = r, _type_of(model, r)
            else:
                problem(f"{name}: {lk['relationship']} runs {c(ends[0]['s'])} → {c(ends[0]['t'])}, "
                        f"not {lk['from']} → {lk['to']}", link=number)
        elif s["iri"] and t["iri"] and not (lk.get("type") and not rtype):
            if rtype:
                rows = model.select(f"""SELECT ?r WHERE {{ ?r a <{rtype}> ; arch:source <{s['iri']}> ;
                    arch:target <{t['iri']}> }} ORDER BY ?r""")
                if not rows and forms.undirected(rtype):  # the one the other way round is the same relationship
                    rows = model.select(f"""SELECT ?r WHERE {{ ?r a <{rtype}> ; arch:source <{t['iri']}> ;
                        arch:target <{s['iri']}> }} ORDER BY ?r""")
                    if rows:
                        _turn(lk)
                        s, t = t, s
            else:
                rows = model.select(f"""SELECT ?r ?ty WHERE {{ ?r arch:source <{s['iri']}> ; arch:target <{t['iri']}> ;
                    a ?ty FILTER(!STRSTARTS(STR(?ty), STR(arch:))) }} ORDER BY ?r""")
                if not rows:
                    rows = [r for r in model.select(f"""SELECT ?r ?ty WHERE {{ ?r arch:source <{t['iri']}> ;
                        arch:target <{s['iri']}> ; a ?ty FILTER(!STRSTARTS(STR(?ty), STR(arch:))) }} ORDER BY ?r""")
                            if forms.undirected(r["ty"])]
                    if rows:
                        _turn(lk)
                        s, t = t, s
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
                warnings.append(Finding(f"{name}: {len(rows)} relationships alike; drew {c(rows[0]['r'])} (the others: "
                                        f"{', '.join(c(r['r']) for r in rows[1:])}); set pick to choose",
                                        [f"link {number}"]))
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
            lk["route"] = geometry.route(geometry.box(s), geometry.box(t), lk.get("points"), lk.get("bends"))
        except (ValueError, TypeError) as e:
            problem(f"{name}: {e}", link=number)
            lk["route"] = [(s["x"], s["y"]), (t["x"], t["y"])]
        links.append(lk)
    # The lines the spec gives no route, around the boxes and the lines it routes itself.
    for lk, why in routes.route_lines(nodes, links):
        problem(f"link {lk['n']} ({lk['from']} → {lk['to']}): {why}", link=lk["n"])

    # -- relationships to add, and what they come from: the change's sources, read once, or their own
    new_rels = []
    shared, whys = sources.resolve_sources(model, contents, spec.get("source"), spec_dir, docs)
    problems += [f"source: {w}" for w in whys]
    spaces, used_types = table.spaces(model), set(model_relationship_types(model))
    for idx, lk, rtype in creates:
        s, t = nodes[lk["from"]], nodes[lk["to"]]
        cr = lk["create"] if isinstance(lk["create"], dict) else {}
        for k in sorted(set(cr) - CREATE_KEYS):
            problem(f"link {idx + 1}: create: unknown key {k!r}: create has {', '.join(sorted(CREATE_KEYS))}",
                    link=idx + 1)
        own = shared
        if "source" in cr:
            own, whys = sources.resolve_sources(model, contents, cr["source"], spec_dir, docs)
            for w in whys:
                problem(f"link {idx + 1}: source: {w}", link=idx + 1)
        if namespace(rtype) in table.known and namespace(rtype) not in spaces and rtype not in used_types:
            # As la-model checks it: no shape of the model's metamodels names the class, so
            # la-gram-git check passes a relationship of it.
            problem(f"link {idx + 1}: {c(rtype)} is a relationship type of {', '.join(table.metamodels_of(rtype))}, "
                    f"which the model does not conform to (it conforms to {table.conforms_to(model)})", link=idx + 1)
            continue
        predicate, pointer, w = forms_of(model, forms, rtype)
        warnings += [Finding(f"link {idx + 1}: {x}", [f"link {idx + 1}"]) for x in w]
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
                         "pointer": pointer, "definition": definition, "where": f"link {idx + 1} ({lk['from']} → "
                         f"{lk['to']})", "sources": list(dict.fromkeys(list(derived or []) + own))})
    unsourced = [r["where"] for r in new_rels if not r["sources"]]
    if unsourced:
        warnings.append(Finding(f"{len(unsourced)} relationship{'s' if len(unsourced) > 1 else ''} added without a "
                                f"source (prov:wasDerivedFrom): {'; '.join(unsourced)}. Give source: for the view or "
                                "the link's create: the decision, document or recording it comes from",
                                [findings.entry(w) for w in unsourced]))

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
              f"boxes: {len(nodes)}  lines: {len(links)}  relationships to add: {len(new_rels)}  crossings: {crossings}"]
    report += (placing or []) + ["resolution:"] + resolution
    added = {r["iri"]: r for r in new_rels}
    result = {"command": f"{COMMAND} add", "version": __version__, "model": os.path.abspath(model_path),
              "spec": os.path.abspath(spec_path), "outcome": "refused", "written_to": None, "checked_file": None,
              "preview": None, "view": {"entry": "view", "iri": view_iri, "label": label, "state": state},
              "boxes": [{"entry": f"box {k}", "element": n["iri"], "name": n.get("label_"), "type": n.get("type_"),
                         "type_iri": n.get("type_iri_"), "x": n["x"], "y": n["y"], "w": n["w"], "h": n["h"],
                         "parent": n.get("parent"), "placed": n.get("placed_", False), "band": n.get("band_")}
                        for k, n in nodes.items()],
              "links": [{"entry": f"link {lk['n']}", "from": lk["from"], "to": lk["to"], "relationship": lk.get("rel"),
                         "type": local(lk["type_iri"]) if lk.get("type_iri") else None, "type_iri": lk.get("type_iri"),
                         "added": lk.get("rel") in added,
                         "sources": added[lk["rel"]]["sources"] if lk.get("rel") in added else [],
                         "route": [list(p) for p in lk["route"]]} for lk in links]}
    if problems:
        svg, png_path = _draw_spec(nodes, links, faults, svg_path, png, label, len(problems))
        report.append(f"preview of the spec, what is wrong in red: {png_path or svg}")
        result["preview"] = png_path or svg
        return _finish(outdir, report, problems, warnings, result, as_json)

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
        for d in r["sources"]:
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
        L = lk["shape"] = mint_shape(V, "link", model.namespace)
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
            problems.append(about_view(f"check failed: {name} ({n})"))
    if new_rels:
        report.append("relationships added, marked Proposed for a person to approve"
                      + (f", attributed to {c(agent)}:" if agent else ":"))
        derived, numbers = sources.derived_from(c, new_rels, everything="every relationship added")
        for r in new_rels:
            report.append(f"  {local(r['type'])} {c(r['iri'])}" + (f" ({numbers(r)})" if numbers(r) else "")
                          + (f": {r['definition']}" if r["definition"] else ""))
        report += derived
    svg, png_path = render.render_view(model, new_store, V, svg_path, png=png, title=label)
    report.append(f"preview: {png_path or svg}")
    result["preview"] = png_path or svg
    if problems:
        return _finish(outdir, report, problems, warnings, result, as_json)

    # What la-gram-git finds is named with the entry that drew or added it: the view, a box, a line.
    concepts = findings.Concepts(contents)
    concepts.add("view", iris=[V], names=[label])
    for k, n in nodes.items():
        concepts.add(f"box {k}", iris=[node_iri[k]], shows=[n["iri"]], shown_names=[n.get("label_")])
    for lk in links:
        r = added.get(lk["rel"])
        if r:
            concepts.add(f"link {lk['n']}", iris=[lk["shape"], r["iri"]], ends=[r["s"], r["t"]],
                         predicate=r["predicate"], type_=r["type"])
        else:
            concepts.add(f"link {lk['n']}", iris=[lk["shape"]], shows=[lk["rel"]])
    # Without fix the file is not in la-gram's form, which `check` fails by design: both or neither.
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
        print("\n".join(line for line in report if not line.startswith(("  box ", "  link "))))
        print(f"report: {path}")
    return code
