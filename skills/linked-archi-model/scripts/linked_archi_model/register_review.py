"""The person's part: the review sheet (`register review`) and the answers (`register bind`).

`review` looks each element entry's names up in the model, as `la-model resolve` does, and writes
its report as `resolve.json` beside the register, and `review.md` for the person: first the
entries that have the name and type of one element of the model, to accept together; then each
entry to decide, with its quotes and its candidates; what may be one thing; what is decided; what
the texts remove, for the person to remove in la-gram; how the sources' lines are accounted for.
The candidates listed are kept in the entry's binding, so that an answer can name one by its
number.

`bind` writes an answer back: an entry is an element (or a relationship) of the model, new, or left
out, with why; two entries are one, or not. What the text removes is never new. `--exact` binds
every entry of the first list, as `rule`: the person accepted the list, not each binding. A
binding changes nothing in the model.
"""
import json
import os
import re

from . import COMMAND, __version__
from .add import _a
from .elements import ElementTypes, resolve as resolve_element_type
from .findings import Finding
from .forms import Forms, model_relationship_types, resolve_type
from .names import Contents, key
from .rdf import ModelError, local
from .register import BIND, _problems, as_json_list, coverage_lines, decided, inferred, where
from .register_check import check, relationship_type, summary
from .resolve import ARTICLE, RANKS, _Context, _matches, candidates as resolve_candidates, resolve_names

REVIEW = "review.md"
RESOLVE = "resolve.json"
LIMIT = 5  # candidates kept for an entry
QUOTES = 2  # quotes shown for an entry in the sheet
QUOTE_LENGTH = 240


def lookups(model, reg, table, contents, checked, limit=LIMIT):
    """Each element entry's candidates, and the resolve report on the register.

    Returns ({entry id: [match, best first]}, {id of an entry to decide: the one element of its name and
    type}, results): a match as resolve describes one; the names of an entry looked up with its type.
    """
    wanted_entries = [e for e in reg.entries if e.get("kind") == "element" and decided(e) != "left-out"
                      and isinstance(e.get("name"), str) and e["name"].strip()]
    if not wanted_entries:
        return {}, {}, []
    wanted = resolve_candidates((), None, reg.path)
    results, _ = resolve_names(model, wanted, limit=limit, table=table, contents=contents)
    context = _Context(model, table, contents)
    found, exact = {}, {}
    for e in wanted_entries:
        eid, type_iri = e["id"], checked.types.get(e["id"])
        best = {}
        for n in [e["name"], *(e.get("names") or [])]:
            for m in _matches(contents, n, type_iri):
                iri = m["element"]["iri"]
                rank = (RANKS[(m["match"], m["type_agrees"])] + (0 if n == e["name"] else 0.5), -m["similarity"])
                if iri not in best or rank < best[iri][0]:
                    best[iri] = (rank, m, n)
        ordered = sorted(best.values(), key=lambda x: (x[0], x[1]["element"]["label"], x[1]["element"]["iri"]))
        found[eid] = []
        for _, m, n in ordered[:limit]:
            d = context.describe(m)
            if n != e["name"]:
                d["by_name"] = n  # found by another name the text uses
            found[eid].append(d)
        named = [m for _, m, n in ordered if n == e["name"] and m["match"] == "name" and m["type_agrees"]]
        if type_iri and len(named) == 1 and decided(e) == "unresolved":  # the rule never overrides an answer
            exact[eid] = named[0]["element"]["iri"]
    return found, exact, results


def exact_relationships(reg, checked, exact):
    """Relationship entries the model has, between elements of the model or of the exact list:
    {entry id: the model's relationship}, when the model has one, and only one, of its type between its ends."""
    out = {}
    for e in reg.entries:
        if e.get("kind") != "relationship" or decided(e) in ("existing", "left-out", "new"):
            continue
        ends = [checked.iris.get(e.get(side)) or exact.get(e.get(side)) for side in ("from", "to")]
        type_iri = checked.types.get(e.get("id"))
        if None in ends or not type_iri:
            continue
        same = [r["iri"] for r in checked.contents.relationships
                if r["type"] == type_iri and checked.forms.same_ends(type_iri, ends, (r["source"], r["target"]))]
        if len(same) == 1:
            out[e["id"]] = same[0]
    return out


def _checked(model, reg):
    table, forms, contents = ElementTypes(), Forms(), Contents(model)
    checked = check(model, reg, table, forms, contents)
    checked.contents, checked.table, checked.forms = contents, table, forms
    return checked


def _undirected(model):
    """Whether a relationship entry's type, as the register gives it, has no direction in its metamodel."""
    table, forms = ElementTypes(), Forms()
    spaces, used = table.spaces(model), set(model_relationship_types(model))

    def undirected(ref):
        rtype, why = relationship_type(model, table, forms, ref, spaces, used)
        return not why and forms.undirected(rtype)
    return undirected


def review(model, reg, limit=LIMIT, as_json=False):
    """`register review`: resolve.json and review.md beside the register; the candidates kept in the register."""
    checked = _checked(model, reg)
    table, contents, c = checked.table, checked.contents, model.compact
    found, exact, results = lookups(model, reg, table, contents, checked, limit)
    rel_exact = exact_relationships(reg, checked, exact)
    changed = False
    for e in reg.entries:
        if e.get("id") in found and decided(e) == "unresolved":
            iris = [m["iri"] for m in found[e["id"]]]
            binding = e.get("binding") if isinstance(e.get("binding"), dict) else {}
            if binding.get("candidates") != iris or binding.get("state") != "unresolved":
                e["binding"] = {"state": "unresolved", "candidates": iris}
                changed = True
    if changed:
        reg.save()
    head = {"iri": model.model_iri, "name": model.label(model.model_iri), "file": os.path.basename(model.path),
            "namespace": model.namespace,
            "conforms_to": [table.metamodels.get(m, {}).get("label", c(m)) for m in model.metamodels]}
    resolve_path, review_path = os.path.join(reg.folder, RESOLVE), os.path.join(reg.folder, REVIEW)
    with open(resolve_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"command": f"{COMMAND} resolve", "version": __version__, "model": head, "names": results,
                            "problems": []}, indent=2, ensure_ascii=False) + "\n")
    text = sheet(model, reg, checked, found, exact, rel_exact)
    with open(review_path, "w", encoding="utf-8") as f:
        f.write(text)
    to_decide = [e["id"] for e in reg.entries if e.get("kind") == "element" and decided(e) == "unresolved"
                 and e.get("id") not in exact]
    result = {"command": f"{COMMAND} register review", "version": __version__, "register": reg.path,
              "review": review_path, "resolve": resolve_path, "exact": exact, "exact_relationships": rel_exact,
              "to_decide": to_decide, "candidates": {k: [m["iri"] for m in v] for k, v in found.items()},
              "open": as_json_list(checked.open), "problems": as_json_list(checked.problems), "exit": 0}
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    print(f"register: {reg.path}")
    print(f"entries: {summary(checked)}")
    print(f"the same name and type as one element of the model: {len(exact)}, and {len(rel_exact)} "
          f"relationship{'s' if len(rel_exact) != 1 else ''} it has; to decide: {len(to_decide)}")
    print(f"written: {review_path}")
    print(f"written: {resolve_path}")
    if changed:
        print(f"candidates kept in: {reg.path}")
    return 0


def _label(model, contents, ref):
    """The model's name of the element a binding names, or None when it names none."""
    try:
        iri = model.expand(ref)
    except ModelError:
        return None
    return next((e["label"] for e in contents.elements if e["iri"] == iri), None)


def _quote(text):
    text = " ".join(str(text).split())
    return text if len(text) <= QUOTE_LENGTH else text[:QUOTE_LENGTH - 1] + "…"


def _place(reg, ev):
    sel, src = ev.get("selector"), reg.source(ev.get("source")) or {}
    name = os.path.basename(str(src.get("file") or ev.get("source")))
    if not isinstance(sel, dict):
        return f"{name}, not located"
    if sel.get("kind") == "lines":
        return f"{name}, line {sel['start']}" if sel["start"] == sel["end"] else f"{name}, lines {sel['start']}-{sel['end']}"
    if sel.get("kind") == "characters":
        return f"{name}, characters {sel['start']}-{sel['end']}"
    return f"{name}, {sel['start']}-{sel['end']} s"


def _evidence(reg, e):
    lines = []
    for ev in (e.get("evidence") or [])[:QUOTES]:
        if isinstance(ev, dict):
            how = "" if ev.get("origin") == "source-explicit" else f"; {ev.get('origin')}"
            lines.append(f"> {_quote(ev.get('quote', ''))}\n> — {_place(reg, ev)}{how}")
    more = len(e.get("evidence") or []) - QUOTES
    if more > 0:
        lines.append(f"and {more} more quote{'s' if more != 1 else ''}")
    return "\n\n".join(lines)


def _match(m, c):
    how = {"name": "the same name", "other name": "one of its other names", "close": f"a close name ({m['similarity']:.2f})"}
    said = how[m["match"]] + ("" if m["type_agrees"] else ", another type")
    if m.get("by_name"):
        said += f", by “{m['by_name']}”"
    extra = []
    if m["other_names"]:
        extra.append("also " + ", ".join(f"“{n}”" for n in m["other_names"]))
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
    return f"{m['name']} ({m['type'] or '?'}) `{c(m['iri'])}`: {said}" + ("; " + "; ".join(extra) if extra else "")


def sheet(model, reg, checked, found, exact, rel_exact):
    """review.md."""
    c, table = model.compact, checked.table
    entries = {e.get("id"): e for e in reg.entries}
    register = os.path.basename(reg.path)
    sources = ", ".join(f"{s.get('id')} {os.path.basename(str(s.get('file')))}" for s in reg.sources)
    out = [f"# Review of {register}", "",
           f"For the model {model.label(model.model_iri)} ({os.path.basename(model.path)}), from {sources}.",
           f"Entries: {summary(checked)}.", "",
           "Each answer goes back into the register with `la-model register bind`; nothing changes in the model "
           "until every entry is decided and the specs are written.", ""]

    def type_name(e):
        t = checked.types.get(e.get("id"))
        return table.label(t) if t else str(e.get("type"))

    def name_of(eid):
        return entries.get(eid, {}).get("name") or eid

    def goes(e):
        return "; the text removes it" if e.get("removed") else ""

    out += ["## 1. The same name and type", ""]
    if exact or rel_exact:
        out += ["Each of these has the name and type of one element of the model, or is a relationship the model "
                "has between them. Accept the list, and each is bound to it (`la-model register bind MODEL REGISTER "
                "--exact`); or answer for any of them first, as in 2.", ""]
        if exact:
            out += ["| Entry | Name | Type | The model's element |", "|---|---|---|---|"]
            for eid, iri in exact.items():
                e = entries[eid]
                m = next((x for x in found.get(eid, []) if x["iri"] == iri), None)
                where_drawn = f"; drawn in {', '.join(m['views'])}" if m and m["views"] else ""
                out.append(f"| {eid} | {e['name']} | {type_name(e)} | `{c(iri)}`{where_drawn}{goes(e)} |")
            out.append("")
        if rel_exact:
            out += ["| Entry | Relationship | The model's |", "|---|---|---|"]
            for eid, iri in rel_exact.items():
                e = entries[eid]
                ends = [entries.get(e["from"], {}).get("name", e["from"]), entries.get(e["to"], {}).get("name", e["to"])]
                out.append(f"| {eid} | {type_name(e)}: {ends[0]} → {ends[1]} | `{c(iri)}`{goes(e)} |")
            out.append("")
    else:
        out += ["None.", ""]

    out += ["## 2. To decide", ""]
    pending = [e for e in reg.entries if e.get("kind") == "element" and decided(e) == "unresolved"
               and e.get("id") not in exact]
    if not pending:
        out += ["Nothing.", ""]
    for e in pending:
        eid = e["id"]
        out += [f"### {eid}: {e.get('name')} ({type_name(e)})", ""]
        said = []
        if e.get("names"):
            said.append("Also called " + ", ".join(f"“{n}”" for n in e["names"]) + ".")
        if e.get("types_considered"):
            said.append("Types considered: " + ", ".join(e["types_considered"]) + "; new as one of them: "
                        f"`la-model register bind MODEL REGISTER {eid} --new --type {e['types_considered'][0]}`.")
        if e.get("definition"):
            said.append(f"Definition: {e['definition']}")
        if e.get("removed"):
            said.append("Marked removed: the text says it goes. It is the model's element, which a person removes in "
                        "la-gram once the model is written, or it is left out.")
        if said:
            out += [" ".join(said), ""]
        evidence = _evidence(reg, e)
        if evidence:
            out += [evidence, ""]
        matches = found.get(eid, [])
        if matches:
            out.append("Candidates:")
            out += [f"{i}. {_match(m, c)}" for i, m in enumerate(matches, 1)]
            out.append("")
            if e.get("removed"):
                if not any(m["match"] in ("name", "other name") for m in matches):
                    # A close name is a lead, and what is bound here is what the person removes in la-gram.
                    out += ["None of them is named so: the one bound is the one removed from the model. Bind one only "
                            "if the text means it by another name; what the model does not have, or no longer has, is "
                            "left out.", ""]
                out += [f"Answer: existing *N* (one of the candidates), existing *IRI*, or left out and why: "
                        f"`la-model register bind MODEL REGISTER {eid} --existing N` or `--left-out WHY`.", ""]
            else:
                out += [f"Answer: existing *N* (one of the candidates), existing *IRI*, new, or left out and why: "
                        f"`la-model register bind MODEL REGISTER {eid} --existing N`, `--new` or `--left-out WHY`.", ""]
        elif e.get("removed"):
            out += ["The model has nothing of that name, or close to it: nothing to remove, unless it goes by another "
                    "name (existing *IRI*); else left out and why.", ""]
        else:
            out += ["The model has nothing of that name, or close to it. A lookup that finds nothing speaks for this "
                    "model only: new, existing *IRI*, or left out and why.", ""]

    out += ["## 3. Possibly one thing", ""]
    pairs = sorted({tuple(sorted((e["id"], o))) for e in reg.entries if e.get("kind") == "element"
                    for o in e.get("possibly_same_as") or [] if o in entries})
    if pairs:
        for a, b in pairs:
            out.append(f"- {a} “{entries[a].get('name')}” and {b} “{entries[b].get('name')}”: one thing? "
                       f"(`--same`: `la-model register bind MODEL REGISTER {a} --same {b}`; or `--not-same {b}`)")
        out.append("")
    else:
        out += ["None.", ""]

    out += ["## 4. Decided, and the relationships to add", "",
            "A relationship to add is added as it is once its ends are decided: leave out any the model should not "
            "have (`la-model register bind MODEL REGISTER ID --left-out WHY`). One the text only implies is added "
            "only if you say so. One left out that the model should have becomes an element: `la-model register bind "
            "MODEL REGISTER ID --new --type TYPE`, or `--existing IRI`.", ""]

    def doubt(e):
        tc = e.get("types_considered") or []
        return f"; {', '.join(tc)} considered too (`--new --type {tc[0]}`)" if tc else ""
    lines = []
    for e in reg.entries:
        state, b = decided(e), e.get("binding") or {}
        if e.get("removed"):  # in 5
            continue
        if e.get("kind") == "relationship":
            what = f"{e['id']} {type_name(e)}: {name_of(e.get('from'))} → {name_of(e.get('to'))}"
            if state == "existing":
                lines.append(f"- {what}: the model's `{c(b.get('iri', ''))}` (by {b.get('by')})")
            elif state == "left-out":
                lines.append(f"- {what}: left out, {b.get('reason')} (by {b.get('by')})")
            elif e["id"] not in rel_exact and not checked.in_model.get(e["id"]):  # the model's are in 1
                if state == "unresolved" and inferred(e):
                    lines.append(f"- {what}: inferred, no quote states it: to add only if you say so (`--new`), else "
                                 f"`--left-out WHY`{doubt(e)}")
                    lines += [f"  > {_quote(ev.get('quote', ''))} — {_place(reg, ev)}"
                              for ev in e.get("evidence") or [] if isinstance(ev, dict)]
                else:
                    lines.append(f"- {what}: to add" + (f" (by {b.get('by')})" if state == "new" else "") + doubt(e))
        elif e.get("kind") == "left-out":
            lines.append(f"- {e['id']} {('“' + e['name'] + '” ') if e.get('name') else ''}left out: {e.get('reason')}")
        elif state == "existing":
            lines.append(f"- {where(e)}: the model's `{c(b.get('iri', ''))}` (by {b.get('by')})")
        elif state == "new":
            lines.append(f"- {where(e)}: new, {_a(type_name(e))} (by {b.get('by')})")
        elif state == "left-out":
            lines.append(f"- {where(e)}: left out, {b.get('reason')} (by {b.get('by')})")
    out += (lines or ["Nothing yet."]) + [""]

    out += ["## 5. To remove in la-gram", ""]
    gone = [e for e in reg.entries if e.get("kind") in ("element", "relationship") and e.get("removed")]
    if gone:
        out += ["The texts say these go. The commands add to a model and never remove from it: once the model is "
                "written, remove each of the model's in la-gram, when its quotes say it goes (at once, or once what "
                "replaces it is live). One the model does not have is left out "
                "(`la-model register bind MODEL REGISTER ID --left-out WHY`).", ""]
        for e in gone:
            state, b, eid = decided(e), e.get("binding") or {}, e["id"]
            if e["kind"] == "relationship":
                what = f"{eid} {type_name(e)}: {name_of(e.get('from'))} → {name_of(e.get('to'))}"
            else:
                what = f"{eid} “{e.get('name')}” ({type_name(e)})"
            listed = exact.get(eid) or rel_exact.get(eid)
            said = [x[len(where(e)) + 2:] for x in checked.open + checked.problems if x.startswith(where(e) + ": ")]
            if state == "existing":
                # An element as the model names it: what goes is plain, even when the text named it otherwise.
                label = _label(model, checked.contents, b.get("iri")) if e["kind"] == "element" else None
                named = f"“{label}”, " if label else ""
                how = f"the model's {named}`{c(b.get('iri', ''))}` (by {b.get('by')})"
            elif state == "left-out":
                how = f"left out, {b.get('reason')} (by {b.get('by')})"
            elif listed:
                how = f"the model's `{c(listed)}`, in the list of 1"
            elif e["kind"] == "element" and state == "unresolved":
                how = "to decide, in 2"
            elif said:
                how = said[0]
            else:
                how = "to decide, once its ends are decided"
            out.append(f"- {what}: {how}")
            out += [f"  > {_quote(ev.get('quote', ''))} — {_place(reg, ev)}"
                    for ev in e.get("evidence") or [] if isinstance(ev, dict)]
        out.append("")
    else:
        out += ["None.", ""]

    out += ["## 6. The views proposed", ""]
    if reg.views:
        out += ["Keep, change or drop each in the register's `views`; each is drawn once the specs are written. Its "
                "quotes are where the text asks for it; one no quote asks for is a proposal.", ""]
        for v in reg.views:
            refs = [x for x in v.get("entries") or [] if x in entries] if isinstance(v.get("entries"), list) else []
            shown = [name_of(x) for x in refs if entries[x].get("kind") == "element"]
            rels = sum(1 for x in refs if entries[x].get("kind") == "relationship")
            more = "".join(f", {k} {v[k]}" for k in ("viewpoint", "folder") if v.get(k))
            asked = [ev for ev in v.get("evidence") or [] if isinstance(ev, dict)] \
                if isinstance(v.get("evidence"), list) else []
            out.append(f"- **{v.get('name')}**{more}: {', '.join(shown) or 'no element'}"
                       + (f"; {rels} relationship{'s' if rels != 1 else ''}" if rels else "")
                       + ("" if asked else "; proposed, no quote asks for it"))
            # Every quote: one asks for the view, another often says what it shows.
            out += [f"  > {_quote(ev.get('quote', ''))} — {_place(reg, ev)}" for ev in asked]
        out.append("")
    else:
        out += ["None proposed.", ""]

    out += ["## 7. The sources' lines", ""]
    if checked.coverage:
        out += ["```", *[x[2:] for x in coverage_lines(checked.coverage)], "```", ""]
    else:
        out += ["No source could be read.", ""]

    still = [x for x in checked.open if getattr(x, "what", None) != "decide"]
    out += ["## 8. What else is open, and problems", ""]
    if still or checked.problems:
        out += [f"- open: {x}" for x in still] + [f"- problem: {x}" for x in checked.problems] + [""]
    else:
        out += ["None.", ""]
    return "\n".join(out)


# -- the answers


def bind(model, reg, eid=None, existing=None, new=False, left_out=None, same=None, not_same=None, unresolved=False,
         exact=False, by="person", type_=None, as_json=False):
    """`register bind`: one answer written back into the register; returns the exit code."""
    done, problems = [], []
    try:
        if type_ is not None and not new:
            raise ModelError("--type goes with --new: the type a new element or relationship is; the model's has its own")
        if exact:
            done = _bind_exact(model, reg)
        else:
            e = reg.entry(eid)
            if e is None:
                raise ModelError(f"{eid} is no entry of the register")
            if same or not_same:
                done = [_merge(reg, e, same, _undirected(model)) if same else _not_same(reg, e, not_same)]
            elif e.get("kind") == "left-out":
                done = [_model_it(model, reg, e, existing, new, type_, by)]
            else:
                done = [_answer(model, reg, e, existing, new, left_out, unresolved, by, type_)]
    except ModelError as ex:
        problems.append(Finding(str(ex)))
    if done and not problems:
        reg.save()
    code = 1 if problems else 0
    if as_json:
        print(json.dumps({"command": f"{COMMAND} register bind", "version": __version__, "register": reg.path,
                          "done": done, "problems": as_json_list(problems), "exit": code}, indent=2, ensure_ascii=False))
        return code
    for d in done:
        print(d)
    if exact and not done and not problems:
        print("nothing to bind: no entry to decide has the name and type of one element of the model")
    _problems(problems)
    if done and not problems:
        print(f"written: {reg.path}")
    return code


def _binding(e):
    return e.get("binding") if isinstance(e.get("binding"), dict) else {}


def _model_it(model, reg, e, existing, new, type_, by):
    """A left-out entry the person wants modelled: an element entry, of the model's element or new of the type given."""
    eid = e["id"]
    if existing is None and not (new and type_ is not None):
        raise ModelError(f"{eid} is a left-out entry: to model it, give its type (--new --type TYPE) or the model's "
                         "element (--existing IRI)")
    if not (isinstance(e.get("name"), str) and e["name"].strip()):
        raise ModelError(f"{eid} has no name: give it one in the register first, then model it")
    reason = e.pop("reason", None)
    e["kind"] = "element"
    done = _answer(model, reg, e, existing, new, None, False, by, type_)
    return f"{eid}: no longer left out ({reason}): an element, {done.split(': ', 1)[1]}"


def _considered(e, now):
    """The types an entry was considered as, once it is `now`: its old type kept, the new one taken out."""
    out = [t for t in e.get("types_considered") or [] if _type_key(t) != _type_key(now)]
    if e.get("type") and _type_key(e["type"]) != _type_key(now) and _type_key(e["type"]) not in {_type_key(t) for t in out}:
        out.append(e["type"])
    return out


def _type_key(t):
    """A type as compared: `Serving`, `am4:Serving` and its IRI are one."""
    return key(re.split(r"[#/:]", str(t).rstrip("/#"))[-1])


def _retype(model, e, ref):
    """The entry takes the type the person gives, one the model could have; the one it had is kept as considered.
    Returns what the report says of it."""
    if e.get("kind") == "relationship":
        iri, why = relationship_type(model, ElementTypes(), Forms(), ref)
        label = local(iri) if iri else None
    else:
        table = ElementTypes()
        iri, why, _ = resolve_element_type(model, table, Contents(model), ref)
        label = table.label(iri) if iri else None
    if why:
        raise ModelError(f"--type: {why}")
    if e.get("type") and _type_key(e["type"]) == _type_key(ref):
        return ""
    had = bool(e.get("type"))
    considered = _considered(e, ref)
    e["type"] = str(ref).strip()
    if considered:
        e["types_considered"] = considered
    else:
        e.pop("types_considered", None)
    return f"; its type is now {label}" if had else f", {_a(label)}"


def _answer(model, reg, e, existing, new, left_out, unresolved, by, type_=None):
    eid, c, old = e["id"], model.compact, _binding(e)
    keep = {"candidates": old["candidates"]} if "candidates" in old else {}  # none listed is worth keeping too
    if existing is not None:
        contents = Contents(model)
        if e.get("kind") == "element":
            iri = _pick(model, old, existing)
            found = contents.by_iri.get(iri)
            if found is None:
                raise ModelError(f"{existing} is no element of the model")
            e["binding"] = {"state": "existing", "iri": iri, "by": by, **keep}
            note = ""
            if found["type"]:
                table = ElementTypes()
                wanted = check_type(model, table, contents, e.get("type"))
                if wanted != found["type"]:
                    # The model's element is what it is: the entry takes its type, and keeps the other as considered.
                    considered = [t for t in e.get("types_considered") or [] if key(t) != key(local(found["type"]))]
                    if e.get("type") and key(str(e["type"])) not in {key(t) for t in considered}:
                        considered.append(e["type"])
                    e["type"] = c(found["type"]) if ":" in c(found["type"]) else found["type"]
                    if considered:
                        e["types_considered"] = considered
                    note = f"; its type is now the element's, {table.label(found['type'])}"
            return f"{eid}: existing, {found['label']!r} ({c(iri)}){note}"
        iri = model.expand(existing)
        rel = next((r for r in contents.relationships if r["iri"] == iri), None)
        if rel is None:
            raise ModelError(f"{existing} is no relationship of the model")
        e["binding"] = {"state": "existing", "iri": iri, "by": by, **keep}
        note = ""
        if rel["type"]:
            try:
                wanted, _ = resolve_type(model, Forms(), e.get("type"))
            except ModelError:
                wanted = None
            if wanted != rel["type"]:
                # The model's relationship is what it is: the entry takes its type, and keeps the other as considered,
                # as an element entry does.
                considered = _considered(e, local(rel["type"]))
                e["type"] = c(rel["type"]) if ":" in c(rel["type"]) else rel["type"]
                if considered:
                    e["types_considered"] = considered
                note = f"; its type is now the relationship's, {local(rel['type'])}"
        return f"{eid}: existing, the model's {local(rel['type'] or '')} {c(iri)}{note}"
    if new:
        if e.get("removed"):
            raise ModelError(f"{eid} is marked removed: the text says it goes, so it is the model's (--existing) or "
                             "left out (--left-out WHY), not new")
        note = _retype(model, e, type_) if type_ is not None else ""
        e["binding"] = {"state": "new", "by": by, **keep}
        return f"{eid}: new{note}"
    if left_out is not None:
        if not str(left_out).strip():
            raise ModelError("--left-out says why: a person, a team, an action, an element of another model, …")
        e["binding"] = {"state": "left-out", "reason": str(left_out).strip(), "by": by, **keep}
        return f"{eid}: left out, {str(left_out).strip()}"
    if unresolved:
        e["binding"] = {"state": "unresolved", **keep}
        return f"{eid}: to decide again"
    raise ModelError("give one answer: --existing IRI|N, --new, --left-out WHY, --unresolved, --same ID or --not-same ID")


def check_type(model, table, contents, ref):
    from .elements import resolve
    iri, _, _ = resolve(model, table, contents, ref)
    return iri


def _pick(model, binding, ref):
    """The IRI an answer names: a candidate's number, or the element's IRI."""
    ref = str(ref).strip()
    if ref.isdigit():
        listed = binding.get("candidates") or []
        if not 1 <= int(ref) <= len(listed):
            raise ModelError(f"no candidate {ref}: the review listed {len(listed)}" if listed else
                             f"no candidate {ref}: the review listed none; give the element's IRI"
                             if "candidates" in binding else
                             f"no candidate {ref}: run register review first, or give the element's IRI")
        return listed[int(ref) - 1]
    return model.expand(ref)


def _bind_exact(model, reg):
    checked = _checked(model, reg)
    if checked.problems:
        raise ModelError(f"the register has {len(checked.problems)} problem"
                         f"{'s' if len(checked.problems) != 1 else ''}: register check lists them")
    _, exact, _ = lookups(model, reg, checked.table, checked.contents, checked)
    rel_exact = exact_relationships(reg, checked, exact)
    done, c = [], model.compact
    for eid, iri in {**exact, **rel_exact}.items():
        e = reg.entry(eid)
        keep = {"candidates": _binding(e)["candidates"]} if "candidates" in _binding(e) else {}
        e["binding"] = {"state": "existing", "iri": iri, "by": "rule", **keep}
        what = (f"{checked.contents.label(iri)!r} ({c(iri)})" if eid in exact
                else f"the model's {local(checked.types[eid])} {c(iri)}")
        done.append(f"{eid}: existing, {what}, by rule")
    return done


def _not_same(reg, e, other_id):
    other = reg.entry(other_id)
    if other is None:
        raise ModelError(f"{other_id} is no entry of the register")
    marked = other_id in (e.get("possibly_same_as") or []) or e["id"] in (other.get("possibly_same_as") or [])
    if not marked:
        raise ModelError(f"{e['id']} and {other_id} are not marked as possibly one thing")
    for a, b in ((e, other_id), (other, e["id"])):
        left = [x for x in a.get("possibly_same_as") or [] if x != b]
        if left:
            a["possibly_same_as"] = left
        else:
            a.pop("possibly_same_as", None)
    return f"{e['id']} and {other_id}: two things"


def _merge(reg, keep, gone_id, undirected=lambda ref: False):
    """Make `gone_id` one with `keep`: its names, quotes and binding go to `keep`, and every reference to it too.
    `undirected(type)` says whether a relationship type has no direction: two relationships the other way round
    are one when each type `gone_id` is or may be has none, as `keep`'s ends become its ends."""
    gone = reg.entry(gone_id)
    kid = keep["id"]
    if gone is None:
        raise ModelError(f"{gone_id} is no entry of the register")
    if gone is keep:
        raise ModelError(f"{kid} is one with itself")
    if keep.get("kind") != gone.get("kind"):
        raise ModelError(f"{kid} is {_a(str(keep.get('kind')))} entry and {gone_id} {_a(str(gone.get('kind')))}: "
                         "they are not one thing")
    kind = keep["kind"]
    if kind == "relationship" and (keep.get("from"), keep.get("to")) != (gone.get("from"), gone.get("to")):
        if (keep.get("from"), keep.get("to")) != (gone.get("to"), gone.get("from")):
            raise ModelError(f"{kid} and {gone_id} are not one relationship: their ends differ")
        directed = next((t for t in [gone.get("type"), *(gone.get("types_considered") or [])]
                         if t and not undirected(t)), None)
        if directed:
            if all(undirected(t) for t in [keep.get("type"), *(keep.get("types_considered") or [])] if t):
                raise ModelError(f"{kid} and {gone_id} are the other way round, and {gone_id}'s {directed} has a "
                                 f"direction: keep {gone_id} ({BIND} {gone_id} --same {kid})")
            raise ModelError(f"{kid} and {gone_id} are not one relationship: their ends are the other way round, "
                             f"and {_a(directed)} has a direction")
    a, b = _binding(keep), _binding(gone)
    if kind != "left-out" and a.get("state", "unresolved") != "unresolved" and \
            b.get("state", "unresolved") != "unresolved" and (a.get("state"), a.get("iri")) != (b.get("state"), b.get("iri")):
        raise ModelError(f"{kid} is {a.get('state')} and {gone_id} {b.get('state')}: answer both alike, "
                         f"or set one to be decided again (--unresolved), first")
    if kind == "element":
        names = [n for n in [*(keep.get("names") or []), gone.get("name"), *(gone.get("names") or [])] if n]

        def bare(n):  # "the ERP" is ERP
            return key(ARTICLE.sub("", str(n).strip()) or n)
        seen, own = set(), bare(keep.get("name", ""))
        merged_names = []
        for n in names:
            if bare(n) != own and bare(n) not in seen:
                seen.add(bare(n))
                merged_names.append(n)
        if merged_names:
            keep["names"] = merged_names
        same = [x for x in [*(keep.get("possibly_same_as") or []), *(gone.get("possibly_same_as") or [])]
                if x not in (kid, gone_id)]
        if same:
            keep["possibly_same_as"] = list(dict.fromkeys(same))
        else:
            keep.pop("possibly_same_as", None)
    doubt = ""
    if kind != "left-out":  # one thing of two types: the type kept, the other considered
        types = [t for t in [*(keep.get("types_considered") or []), gone.get("type"),
                             *(gone.get("types_considered") or [])] if t]
        considered, seen = [], {_type_key(keep.get("type"))}
        for t in types:
            if _type_key(t) not in seen:
                seen.add(_type_key(t))
                considered.append(t)
        if considered:
            keep["types_considered"] = considered
        if gone.get("type") and _type_key(gone["type"]) != _type_key(keep.get("type")):
            doubt = f"; of type {keep.get('type')}, and {gone['type']} considered"
    for k in ("definition", "folder", "name", "reason"):
        if not keep.get(k) and gone.get(k):
            keep[k] = gone[k]
    if kind == "left-out" and gone.get("reason") and gone["reason"] != keep.get("reason"):
        keep["reason"] = f"{keep['reason']}; {gone['reason']}"  # each says why, for the record
    marked = ""
    if gone.get("removed"):  # what one of them says goes, the one thing goes
        if not keep.get("removed"):
            marked = (f"; {kid} is now marked removed, as {gone_id} was: take \"removed\" out of {kid} if the text "
                      "does not remove it")
        keep["removed"] = True
    if kind != "left-out":
        if a.get("state", "unresolved") == "unresolved" and b:
            keep["binding"] = dict(b)
        candidates = list(dict.fromkeys([*(a.get("candidates") or []), *(b.get("candidates") or [])]))
        if candidates and isinstance(keep.get("binding"), dict):
            keep["binding"]["candidates"] = candidates
    evidence = list(keep.get("evidence") or [])
    for ev in gone.get("evidence") or []:
        if ev not in evidence:
            evidence.append(ev)
    keep["evidence"] = evidence
    keep["merged"] = list(dict.fromkeys([*(keep.get("merged") or []), gone_id, *(gone.get("merged") or [])]))
    for e in reg.entries:
        if e is gone:
            continue
        for side in ("from", "to"):
            if e.get(side) == gone_id:
                e[side] = kid
        if e.get("possibly_same_as") and e is not keep:
            same = list(dict.fromkeys(kid if x == gone_id else x for x in e["possibly_same_as"]))
            same = [x for x in same if x != e.get("id")]
            if same:
                e["possibly_same_as"] = same
            else:
                e.pop("possibly_same_as")
    for v in reg.views:
        if isinstance(v.get("entries"), list):
            v["entries"] = list(dict.fromkeys(kid if x == gone_id else x for x in v["entries"]))
    reg.data["entries"] = [e for e in reg.data["entries"] if e is not gone]
    return f"{kid} and {gone_id}: one thing, {kid}" + (f" (also called {', '.join(repr(n) for n in keep['names'])})"
                                                      if kind == "element" and keep.get("names") else "") + doubt + marked

