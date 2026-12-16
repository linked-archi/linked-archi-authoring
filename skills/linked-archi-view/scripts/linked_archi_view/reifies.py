"""Repair rdf:reifies triple terms that name other ends than their relationship's.

la-gram makes a relationship's triple name its own ends when it opens a file, its predicate
kept (File formats › The vocabulary); this does the same without opening la-gram, for a model
an agent works on. Such a mismatch is typically what a namespace change leaves behind when a
tool renames every IRI but those inside triple terms.

Only the rdf:reifies statements change: the same number of statements before and after. A
relationship without arch:source or arch:target is reported and left as it is.
"""
import os

import pyoxigraph as ox

from . import writer
from .rdf import RDF, nn, triples

MISMATCH = """SELECT ?r ?s ?p ?o ?src ?tgt WHERE { ?r rdf:reifies <<( ?s ?p ?o )>> .
  OPTIONAL { ?r arch:source ?src } OPTIONAL { ?r arch:target ?tgt }
  FILTER(!BOUND(?src) || !BOUND(?tgt) || ?s != ?src || ?o != ?tgt) } ORDER BY ?r"""


def fix_reifies(model, outdir, write=False, out=None, fix=True):
    os.makedirs(outdir, exist_ok=True)
    writer.clear(model, outdir)
    rows = model.select(MISMATCH)
    report, problems, warnings = [f"mismatched rdf:reifies: {len(rows)}"], [], []
    if not rows:
        report.append("nothing to do")
        return _finish(report, problems, warnings)
    new_store = ox.Store()
    new_store.extend(model.store)
    removed, added = [], []
    for r in rows:
        if not r["src"] or not r["tgt"]:
            warnings.append(f"{model.compact(r['r'])}: no arch:source or arch:target; left as it is")
            continue
        old = ox.Triple(nn(r["s"]), nn(r["p"]), nn(r["o"]))
        new = ox.Triple(nn(r["src"]), nn(r["p"]), nn(r["tgt"]))
        for q in list(model.store.quads_for_pattern(nn(r["r"]), nn(RDF + "reifies"), old)):
            removed.append(q)
            added.append(ox.Quad(q.subject, q.predicate, new, q.graph_name))
        report.append(f"  {model.compact(r['r'])}: <<( {model.compact(r['s'])} … {model.compact(r['o'])} )>> -> "
                      f"<<( {model.compact(r['src'])} … {model.compact(r['tgt'])} )>>")
    for q in removed:
        new_store.remove(q)
    new_store.extend(added)
    if not added:
        return _finish(report, problems, warnings)
    left = model.select(MISMATCH, store=new_store)
    if any(x["src"] and x["tgt"] for x in left):
        problems.append(f"{len(left)} mismatches left after the repair")
    old_t = triples(model.store)
    expected_added = {q.triple for q in added} - old_t
    expected_removed = {q.triple for q in removed} - {q.triple for q in added}
    written = writer.write_checked(model, new_store, expected_added, outdir, fix=fix, check=fix,
                                   expected_removed=expected_removed)
    report += written.report
    problems += written.problems
    warnings += written.warnings
    if not problems:
        target = model.path if write else out
        if target:
            writer.install(written, target)
            report.append(f"WRITTEN: {target}")
        else:
            report.append(f"dry run: the model is unchanged; the repaired file is {written.path}")
    return _finish(report, problems, warnings)


def _finish(report, problems, warnings):
    report = report + ["warnings:"] + ([f"  - {w}" for w in warnings] or ["  none"])
    if problems:
        report += ["problems:"] + [f"  - {p}" for p in problems]
    print("\n".join(report))
    return 1 if problems else 0
