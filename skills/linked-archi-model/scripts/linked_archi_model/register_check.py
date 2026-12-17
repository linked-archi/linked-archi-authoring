"""The register checked against the model: `la-model register check`.

Before a spec exists, what `la-model add` would refuse is found on the register: a type of no
metamodel the model conforms to, a binding to an element the model does not have or of another
type, two entries of one type and name, a quote that is not where its selector says, something
the text removes said to be new. What is still to decide is listed apart, as open: an entry not
bound, entries possibly the same, a quote not located, lines no one accounted for, a relationship
the model has already, a removal the model has nothing for. `register spec` writes nothing while
either list has an item.

What the text says goes (`removed`) is the model's, for a person to remove in la-gram, or left
out: it is never new, and a relationship to it is not added.
"""
import json
import os

from . import COMMAND, __version__
from .add import _a, _folder
from .elements import ElementTypes, namespace, resolve
from .findings import Finding, at
from .forms import Forms, model_relationship_types, resolve_type
from .names import Contents, key
from .rdf import ModelError, local
from .register import (BIND, KINDS, _evidence_problem, _problems, as_json_list, at_selector, coverage,
                       coverage_lines, decided, inferred, read_candidates, segments_of, show_ranges, validate,
                       view_where, where, with_candidates)
from .register import place as place_quotes  # check() has a `place` of its own: where an entry is

def relationship_type(model, table, forms, ref, spaces=None, used=None):
    """The relationship class a type means, (IRI, None), or (None, why): a type of a metamodel the model conforms
    to, or one the model uses. `spaces` and `used`, the model's metamodels' namespaces and the types it uses, are
    worked out when not given."""
    try:
        rtype, why = resolve_type(model, forms, ref)
    except ModelError as ex:
        return None, str(ex)
    if why:
        return None, why
    spaces = table.spaces(model) if spaces is None else spaces
    used = set(model_relationship_types(model)) if used is None else used
    if namespace(rtype) in table.known and namespace(rtype) not in spaces and rtype not in used:
        return None, (f"{model.compact(rtype)} is a relationship type of {', '.join(table.metamodels_of(rtype))}, which "
                      f"the model does not conform to (it conforms to {table.conforms_to(model)})")
    return rtype, None


GOES_NOT_NEW = ('new, and marked removed: what the text says goes is the model\'s or left out; take "removed" out '
                'of the entry if the text does not remove it')


class Checked:
    """What `check` found, and what it worked out on the way, for `review`, `bind` and `spec`."""

    def __init__(self):
        self.problems, self.open, self.warnings = [], [], []
        self.types = {}  # entry id -> the class its type means
        self.iris = {}  # entry id -> the IRI of the model's element or relationship it is bound to
        self.in_model = {}  # relationship entry id -> the model's relationships of its type between its ends
        self.duplicates = set()  # ids of new entries the model has one of that type and name or ends of
        self.coverage, self.counts = [], {}

    @property
    def ready(self):
        return not self.problems and not self.open


def check(model, reg, table=None, forms=None, contents=None):
    """Check the register against the model; returns a Checked."""
    table, forms, contents = table or ElementTypes(), forms or Forms(), contents or Contents(model)
    out, c = Checked(), model.compact
    problems, broken = validate(reg)
    out.problems += problems
    if isinstance(reg.data.get("model"), str) and reg.data["model"] != model.model_iri:
        out.problems.append(Finding(f"model: the register is for {reg.data['model']}, and "
                                    f"{os.path.basename(model.path)} is the model {model.model_iri}"))
        return out
    entries = {e["id"]: e for e in reg.entries if isinstance(e.get("id"), str)}
    ok = {eid: e for eid, e in entries.items() if eid not in broken and e.get("kind") in KINDS}
    spaces, used_types = table.spaces(model), set(model_relationship_types(model))

    def problem(e, text):
        out.problems.append(at(where(e), text))

    def to_open(e, text):
        out.open.append(at(where(e), text))

    def to_decide(finding):
        finding.what = "decide"  # a question the review sheet asks: not repeated in its list of what is open
        out.open.append(finding)

    # -- elements
    for eid, e in ok.items():
        if e["kind"] != "element" or decided(e) == "left-out":
            continue
        state, binding = decided(e), e.get("binding") or {}
        if e.get("removed") and state == "new":
            problem(e, GOES_NOT_NEW)
        type_iri, why, warning = resolve(model, table, contents, e["type"])
        if why:
            problem(e, f"type: {why}")
        else:
            out.types[eid] = type_iri
            if warning:
                out.warnings.append(at(where(e), warning))
        for considered in e.get("types_considered") or []:
            # A type the person is shown as possible must be one the model could have.
            _, why, _ = resolve(model, table, contents, considered)
            if why:
                problem(e, f"types_considered: {why}")
        if e.get("folder") is not None and state != "existing":
            _, why = _folder(model, e["folder"])
            if why:
                problem(e, why)
        if state == "existing":
            try:
                iri = model.expand(binding["iri"])
            except ModelError as ex:
                problem(e, f"binding: {ex}")
                continue
            found = contents.by_iri.get(iri)
            if found is None:
                problem(e, f"bound to {binding['iri']}, which is no element of the model")
            elif type_iri and found["type"] != type_iri:
                problem(e, f"bound to {found['label']!r} ({c(iri)}), {_a(table.label(found['type']))}, and the entry "
                           f"says {table.label(type_iri)}: bind it again, which takes the element's type, or bind another")
            else:
                out.iris[eid] = iri
        elif state == "new":
            same = [x for x in contents.elements if x["type"] == type_iri and key(x["label"]) == key(e["name"])]
            if type_iri and same:
                out.duplicates.add(eid)
                out.warnings.append(at(where(e), f"new, and the model has {_a(table.label(type_iri))} of that name, "
                                                  f"{c(same[0]['iri'])}: there will be two"))
        elif e.get("removed"):
            to_decide(at(where(e), "not decided: the model's element, to remove in la-gram, or left out"))
        else:
            to_decide(at(where(e), "not decided: an element of the model, new, or left out"))

    # Two entries of one type and name are one thing, or two that need names apart.
    marked = {(a, b) for a, e in ok.items() for b in e.get("possibly_same_as") or []}
    groups = {}
    for eid, e in ok.items():
        if eid in out.types and e["kind"] == "element":
            groups.setdefault((out.types[eid], key(e["name"])), []).append(eid)
    for (type_iri, _), ids in groups.items():
        unmarked = [b for b in ids[1:] if (ids[0], b) not in marked and (b, ids[0]) not in marked]
        if unmarked:
            out.problems.append(Finding(f"{' and '.join(ids)}: each is {_a(table.label(type_iri))} named "
                                        f"{entries[ids[0]]['name']!r}: make them one ({BIND} {ids[0]} --same "
                                        f"{unmarked[0]}), or name them apart", ids))
    bound = {}
    for eid, iri in out.iris.items():
        if entries[eid]["kind"] == "element":
            bound.setdefault(iri, []).append(eid)
    for iri, ids in bound.items():
        if len(ids) > 1:
            out.open.append(Finding(f"{' and '.join(ids)} are bound to one element, {contents.label(iri)!r} ({c(iri)}): "
                                    f"make them one ({BIND} {ids[0]} --same {ids[1]})", ids))
    for a, b in sorted({tuple(sorted(p)) for p in marked if p[0] in ok and p[1] in ok}):
        to_decide(Finding(f"{a} and {b} may be one thing: say so ({BIND} {a} --same {b}) or not "
                          f"({BIND} {a} --not-same {b})", [a, b]))

    # -- relationships
    seen = {}
    for eid, e in ok.items():
        if e["kind"] != "relationship" or decided(e) == "left-out":
            continue
        state, binding = decided(e), e.get("binding") or {}
        if e.get("removed") and state == "new":
            problem(e, GOES_NOT_NEW)
        rtype, why = relationship_type(model, table, forms, e["type"], spaces, used_types)
        for considered in e.get("types_considered") or []:
            # A type the person is shown as possible must be one the model could have, as for an element.
            _, not_one = relationship_type(model, table, forms, considered, spaces, used_types)
            if not_one:
                problem(e, f"types_considered: {not_one}")
        if why:
            problem(e, f"type: {why}")
            continue
        out.types[eid] = rtype
        ends = [ok.get(e["from"]), ok.get(e["to"])]
        if None in ends:
            continue
        # A type with no direction is one relationship either way round, so its key does not keep the order.
        pair = (e["from"], e["to"]) if not forms.undirected(rtype) else tuple(sorted((e["from"], e["to"])))
        same_key = (rtype, *pair)
        if same_key in seen:
            span = (f"between {pair[0]} and {pair[1]}" if forms.undirected(rtype) else
                    f"from {pair[0]} to {pair[1]}")
            out.problems.append(Finding(f"{seen[same_key]} and {eid} are one {local(rtype)} {span}: make them one "
                                        f"({BIND} {seen[same_key]} --same {eid})", [seen[same_key], eid]))
        seen.setdefault(same_key, eid)
        out_ends = [d["id"] for d in ends if decided(d) == "left-out"]
        if out_ends:
            to_open(e, f"its end {out_ends[0]} is left out: leave this out too ({BIND} {eid} --left-out WHY), "
                       f"or bind {out_ends[0]} again")
            continue
        iris = [out.iris.get(d["id"]) if decided(d) == "existing" else None for d in ends]
        new_end = next((d["id"] for d in ends if decided(d) == "new"), None)
        gone = next((d["id"] for d in ends if d.get("removed")), None)  # an end the text removes
        added = f"its end {gone} is removed, and this {local(rtype)} would be added: leave it out ({BIND} {eid} --left-out WHY)"
        # What the text only implies is added when the person says so, never by default.
        implied = (f"inferred, no quote states it: add it ({BIND} {eid} --new) or leave it out (--left-out WHY)"
                   if state == "unresolved" and not e.get("removed") and inferred(e) else None)
        if None in iris:
            if state == "existing":
                problem(e, "bound to a relationship of the model, and its ends are not both elements of the model")
            elif new_end and all(decided(d) in ("existing", "new") for d in ends):
                if e.get("removed") and state != "new":
                    to_open(e, f"marked removed, and its end {new_end} is new: the model has no such {local(rtype)} "
                               f"to remove; leave it out ({BIND} {eid} --left-out WHY)")
                elif gone and not e.get("removed"):
                    to_open(e, added)
                elif implied:
                    to_decide(at(where(e), implied))
            continue
        same = [r["iri"] for r in contents.relationships
                if r["type"] == rtype and forms.same_ends(rtype, iris, (r["source"], r["target"]))]
        out.in_model[eid] = same
        span = (f"between {contents.label(iris[0])!r} and {contents.label(iris[1])!r}" if forms.undirected(rtype) else
                f"from {contents.label(iris[0])!r} to {contents.label(iris[1])!r}")
        if e.get("removed") and state == "unresolved":  # the model's, to accept, or nothing to remove
            if same:
                to_decide(at(where(e), f"the text removes the model's {local(rtype)} {c(same[0])}: accept it ({BIND} "
                                       f"{eid} --existing {c(same[0])}, or --exact for every such match), to remove it "
                                       f"in la-gram; or leave it out (--left-out WHY)"))
            else:
                other = next((r for r in contents.relationships if r["type"]
                              and forms.same_ends(r["type"], iris, (r["source"], r["target"]))), None)
                hint = (f"; it has {_a(local(other['type']))} between them, {c(other['iri'])}: bind the entry to it "
                        f"({BIND} {eid} --existing {c(other['iri'])})" if other else "")
                to_open(e, f"marked removed, and the model has no {local(rtype)} {span}: nothing to remove; leave it "
                           f"out ({BIND} {eid} --left-out WHY){hint}")
            continue
        if gone and not e.get("removed") and state != "existing" and (state == "new" or not same):
            to_open(e, added)
            continue
        if state == "existing":
            try:
                iri = model.expand(binding["iri"])
            except ModelError as ex:
                problem(e, f"binding: {ex}")
                continue
            if iri in same:
                out.iris[eid] = iri
            else:
                problem(e, f"bound to {binding['iri']}, which is no {local(rtype)} of the model {span}")
        elif same and state == "new":
            out.duplicates.add(eid)
            out.warnings.append(at(where(e), f"new, and the model has this {local(rtype)} already, {c(same[0])}: "
                                              "there will be two"))
        elif same:
            to_decide(at(where(e), f"the model has this {local(rtype)} already, {c(same[0])}: accept it ({BIND} "
                                   f"{eid} --existing {c(same[0])}, or --exact for every such match), or say it is "
                                   "another (--new)"))
        elif implied:
            to_decide(at(where(e), implied))

    # -- quotes, of the entries and the views, where their selectors say
    source_ids = {s.get("id") for s in reg.sources}
    quotes = located = 0
    holders = [(where(e), e) for e in entries.values()] + [(view_where(v, n), v) for n, v in enumerate(reg.views, 1)]
    for place, e in holders:
        for i, ev in enumerate(e.get("evidence") or [] if isinstance(e.get("evidence"), list) else [], 1):
            if not isinstance(ev, dict) or _evidence_problem(ev, source_ids):
                continue
            quotes += 1
            src = reg.source(ev["source"])
            doc = reg.readable(src)
            if doc is None:
                continue
            if "selector" not in ev:
                out.open.append(at(place, f"quote {i} is not located: register locate"))
                continue
            why = at_selector(doc, ev)
            if why:
                out.problems.append(at(place, f"quote {i}: {why}; register locate places a quote given by lines"))
            else:
                located += 1

    # -- the sources' lines
    out.coverage = coverage(reg)
    for row in out.coverage:
        if row["not_covered"]:
            out.open.append(Finding(
                f"source {row['source']} ({row['file']}): lines {show_ranges(row['not_covered'])} are not accounted "
                "for: quote them in an entry, or mark them in its coverage as no-record, omitted (with a reason) or "
                "unresolved", [f"source {row['source']}"]))

    for n, v in enumerate(reg.views, 1):
        for ref in v.get("entries") or [] if isinstance(v.get("entries"), list) else []:
            e = ok.get(ref)
            if e is not None and decided(e) == "left-out":
                out.warnings.append(at(f"view {n} ({v.get('name')})", f"{ref} is left out: the view will not show it"))
            elif e is not None and e.get("removed"):
                out.warnings.append(at(f"view {n} ({v.get('name')})", f"{ref} is removed: the view will not show it"))

    def states(kind):
        counted = {}
        for e in ok.values():
            if e["kind"] == kind:
                state = decided(e)
                if kind == "relationship" and state == "unresolved":
                    # Not answered: new once its ends are decided, unless the model has it, it or an end goes, or
                    # the text only implies it; till then, not known.
                    ends = [ok.get(e.get("from")), ok.get(e.get("to"))]
                    state = ("existing in the model" if out.in_model.get(e["id"]) else
                             "with ends to decide" if not all(d is not None and decided(d) in ("existing", "new")
                                                              for d in ends) else
                             "unresolved" if e.get("removed") or any(d.get("removed") for d in ends) or inferred(e)
                             else "new")
                counted[state] = counted.get(state, 0) + 1
        return counted

    out.counts = {"elements": states("element"), "relationships": states("relationship"),
                  "left_out": sum(1 for e in ok.values() if e["kind"] == "left-out"),
                  "to_remove": sum(1 for e in ok.values() if e.get("removed") and decided(e) == "existing"),
                  "quotes": quotes, "located": located, "views": len(reg.views)}
    return out


def summary(checked):
    """The counts as a line of a report."""
    k = checked.counts

    def part(name, counted):
        total = sum(counted.values())
        inner = ", ".join(f"{n} {s.replace('unresolved', 'to decide')}" for s, n in sorted(counted.items()))
        return f"{total} {name}{'s' if total != 1 else ''}" + (f" ({inner})" if inner else "")
    gone = f", {k['to_remove']} to remove in la-gram" if k.get("to_remove") else ""
    return (f"{part('element', k['elements'])}, {part('relationship', k['relationships'])}, {k['left_out']} left "
            f"out{gone}; {k['quotes']} quotes, {k['located']} located; {k['views']} view{'s' if k['views'] != 1 else ''}")


def run(model, reg, as_json=False):
    """`register check`: prints the report; returns the exit code (1 when a problem is found; open items are not)."""
    checked = check(model, reg)
    code = 1 if checked.problems else 0
    if as_json:
        print(json.dumps({"command": f"{COMMAND} register check", "version": __version__, "register": reg.path,
                          "model": model.model_iri, "exit": code, "ready": checked.ready, "counts": checked.counts,
                          "coverage": checked.coverage, "problems": as_json_list(checked.problems),
                          "open": as_json_list(checked.open), "warnings": as_json_list(checked.warnings)},
                         indent=2, ensure_ascii=False))
        return code
    report(model, reg, checked)
    return code


def run_candidates(model, reg, paths, as_json=False):
    """`register check --candidates FILE`: what `import`, `locate` and `check` would say of candidates files, for
    the agent that wrote them, and the lines of their segments nothing accounts for; nothing is written. Returns
    the exit code: 1 when there is something to correct."""
    problems, entries, cover, views, segments = read_candidates(reg, paths)
    data, brought = with_candidates(reg, entries, cover, views)
    problems += brought
    trial = reg.trial(data)
    ids = {e.get("id") for e in entries}
    names = {v.get("name") for v in views}
    placed, back, counts = place_quotes(trial)
    problems += [p for p in placed if p not in problems]
    back = [b for b in back if b.get("entry") in ids or ("view" in b and b["view"] in names)]
    checked = check(model, trial)
    # Its own entries' problems: what two files have alike is for the coordinator to make one.
    problems += [p for p in checked.problems if p.entries and set(p.entries) <= ids and p not in problems]
    gaps, rows = [], segments_of(reg)
    for seg in dict.fromkeys(segments.values()):
        row = rows.get(seg)
        cov = next((r for r in checked.coverage if row and r["source"] == row["source"]), None)
        if cov is None:
            continue
        a, b = row["lines"]
        missing = [[max(x, a), min(y, b)] for x, y in cov["not_covered"] if x <= b and y >= a]
        if missing:
            gaps.append({"segment": seg, "source": row["source"], "lines": missing})
    code = 1 if problems or back or gaps else 0
    if as_json:
        print(json.dumps({"command": f"{COMMAND} register check", "version": __version__, "register": reg.path,
                          "model": model.model_iri, "candidates": [os.path.abspath(p) for p in paths],
                          "entries": len(entries), "views": len(views), "coverage": len(cover), "quotes": counts,
                          "back": back, "problems": as_json_list(problems), "not_accounted_for": gaps, "exit": code},
                         indent=2, ensure_ascii=False))
        return code
    what = os.path.basename(paths[0]) if len(paths) == 1 else f"{len(paths)} files"
    print(f"{what}: {len(entries)} entries, {len(views)} view{'s' if len(views) != 1 else ''}, {len(cover)} coverage "
          f"ranges, as register import reads them; nothing written")
    if back:
        print("quotes register locate cannot place: quote the words as written, or more of them")
        for x in back:
            print(f"  - {x['entry'] if 'entry' in x else 'view ' + str(x['view'])}, quote {x['quote']}: {x['why']}")
    _problems(problems)
    for g in gaps:
        print(f"lines of {g['segment']} not accounted for: {show_ranges([tuple(r) for r in g['lines']])}: quote them "
              "in an entry, or give them in coverage as no-record, omitted (with a reason) or unresolved")
    if not code:
        print("nothing to correct")
    return code


def report(model, reg, checked):
    print(f"register: {reg.path}, for {model.label(model.model_iri)} ({os.path.basename(model.path)})")
    if checked.counts:
        print(f"entries: {summary(checked)}")
    if checked.coverage:
        print("coverage of the sources' lines:")
        print("\n".join(coverage_lines(checked.coverage)))
    _problems(checked.warnings, "warnings")
    _problems(checked.open, "open, to decide before register spec")
    _problems(checked.problems, "problems")
    if checked.ready:
        print("ready for register spec")
    else:
        print(f"not ready for register spec: {len(checked.open)} open, {len(checked.problems)} "
              f"problem{'s' if len(checked.problems) != 1 else ''}")

