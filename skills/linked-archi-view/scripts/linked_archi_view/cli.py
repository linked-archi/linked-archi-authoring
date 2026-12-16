"""la-view: add a view to a Linked.Archi model file as la-gram writes it, and look at what is there.

  la-view add MODEL SPEC --outdir DIR [--write | --out FILE] [--agent IRI] [--no-fix] [--no-png] [--json]
  la-view render MODEL --outdir DIR (--label NAME | --view IRI | --all) [--no-png]
  la-view inventory MODEL
  la-view check MODEL [-o REPORT.md] [--max N]
  la-view fix-reifies MODEL --outdir DIR [--write | --out FILE] [--no-fix]
  la-view doctor

MODEL is a model file la-gram opens: TriG (.trig, la-gram's default) or Turtle (.ttl); N-Quads
and N-Triples are read too. `add` and `fix-reifies` are dry runs unless --write or --out is
given. Exit codes: 0 done, 1 problems found, 2 the command could not run. With --json, `add`
prints one JSON object, also when the command could not run.
"""
import argparse
import json
import os
import platform
import sys

from . import COMMAND, __version__


def _parser():
    ap = argparse.ArgumentParser(prog="la-view", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"la-view {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add", help="add a diagram from a spec (a dry run unless --write or --out)")
    p.add_argument("model")
    p.add_argument("spec", help="YAML or JSON: view, nodes, links (references/spec-format.md)")
    p.add_argument("--outdir", required=True, help="work directory: report, preview, the checked file")
    w = p.add_mutually_exclusive_group()
    w.add_argument("--write", action="store_true", help="write the result over MODEL")
    w.add_argument("--out", help="write the result to this file instead")
    p.add_argument("--agent", metavar="IRI",
                   help="the agent that runs the skill: named beside it in the record of the edit, and "
                        "what the edit makes is attributed to it")
    p.add_argument("--no-fix", action="store_true",
                   help="write without la-gram-git fix: valid RDF, not laid out as la-gram writes it")
    p.add_argument("--no-png", action="store_true", help="SVG preview only")
    p.add_argument("--json", action="store_true",
                   help="print the report as one JSON object; it is saved as add-view-report.json either way")

    p = sub.add_parser("render", help="draw views to SVG and PNG from the RDF alone")
    p.add_argument("model")
    p.add_argument("--outdir", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--label", help="the view's name")
    g.add_argument("--view", help="the view's IRI")
    g.add_argument("--all", action="store_true", help="every diagram of the model")
    p.add_argument("--no-png", action="store_true")

    p = sub.add_parser("inventory", help="every view: kind, viewpoint, boxes, lines, members")
    p.add_argument("model")

    p = sub.add_parser("check", help="integrity and hygiene of the model")
    p.add_argument("model")
    p.add_argument("-o", "--out", help="write the full report as Markdown")
    p.add_argument("--max", type=int, default=40, help="rows listed per check (counts are always complete)")

    p = sub.add_parser("fix-reifies", help="make each rdf:reifies name its relationship's own ends")
    p.add_argument("model")
    p.add_argument("--outdir", required=True)
    w = p.add_mutually_exclusive_group()
    w.add_argument("--write", action="store_true")
    w.add_argument("--out")
    p.add_argument("--no-fix", action="store_true")

    sub.add_parser("doctor", help="what this command runs with, and what it can find")
    return ap


def main(argv=None):
    a = _parser().parse_args(argv)
    if a.command == "doctor":
        return doctor()
    from .rdf import ModelError, ModelFile
    try:
        if a.command == "add":
            from .add import add_view
            return add_view(a.model, a.spec, a.outdir, write=a.write, out=a.out, fix=not a.no_fix, png=not a.no_png,
                            agent=a.agent, as_json=a.json)
        model = ModelFile(a.model)
        if a.command == "render":
            return _render(model, a)
        if a.command == "inventory":
            return _inventory(model)
        if a.command == "check":
            return _check(model, a)
        if a.command == "fix-reifies":
            from .reifies import fix_reifies
            return fix_reifies(model, a.outdir, write=a.write, out=a.out, fix=not a.no_fix)
    except (ModelError, OSError) as e:
        if getattr(a, "json", False):
            # A program reading the output reads why too, in the form it reads a report.
            print(json.dumps({"command": f"{COMMAND} {a.command}", "version": __version__, "exit": 2,
                              "error": str(e)}, indent=2, ensure_ascii=False))
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    return 2


def _render(model, a):
    from . import render
    os.makedirs(a.outdir, exist_ok=True)
    if a.all:
        views = [(r["v"], r["l"] or r["v"]) for r in model.select(
            "SELECT ?v (SAMPLE(?label) AS ?l) WHERE { ?v a arch:Diagram . OPTIONAL { ?v skos:prefLabel ?label } } "
            "GROUP BY ?v ORDER BY ?l ?v")]
    else:
        try:
            v = render.find_view(model, a.label, a.view)
        except KeyError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
        views = [(v, model.label(v))]
    names = {}
    for v, label in views:
        name = render.slug(label)
        names[name] = names.get(name, 0) + 1
        if names[name] > 1:
            name = f"{name}-{names[name]}"
        svg, png = render.render_view(model, model.store, v, os.path.join(a.outdir, name + ".svg"),
                                      png=not a.no_png, title=label)
        note = f", {png}" if png else (" (no PNG asked)" if a.no_png else " (no PNG: no Chrome or Chromium found)")
        print(f"{label}: {svg}{note}")
    return 0


def _inventory(model):
    from .checks import inventory
    rows = inventory(model)
    header = ("name", "kind", "viewpoint", "boxes", "lines", "members", "view")
    table = [header] + [(r["label"] or "", r["kind"] or "", r["viewpoint"] or "", r["nodes"], r["links"],
                         r["members"], model.compact(r["view"])) for r in rows]
    widths = [max(len(str(row[i])) for row in table) for i in range(len(header))]
    for row in table:
        print("  ".join(str(v).ljust(widths[i]) for i, v in enumerate(row)).rstrip())
    print(f"{len(rows)} views")
    return 0


def _check(model, a):
    from .checks import run_checks
    summary, report, errors = run_checks(model, limit=a.max)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(report)
    print("\n".join(summary))
    print(f"errors: {errors}" + (f"; report: {a.out}" if a.out else ""))
    return 1 if errors else 0


def doctor():
    from . import bootstrap, lagramgit, render
    print(f"la-view {__version__}")
    print(f"python {platform.python_version()} at {sys.executable}")
    if bootstrap.pyoxigraph_version() is None:
        print("pyoxigraph missing")
    else:
        import pyoxigraph
        print(f"pyoxigraph {pyoxigraph.__version__}")
    try:
        import yaml
        print(f"PyYAML {yaml.__version__}")
    except ImportError:
        print("PyYAML missing: specs must be JSON")
    command, how = lagramgit.resolve()
    if command is None:
        print(f"la-gram-git {how}")
    else:
        found = lagramgit.version(command) if how != "npx" else None
        print(f"la-gram-git via {how}: {' '.join(command)}" + (f" ({found})" if found else ""))
        if found and not found.startswith(lagramgit.MAJOR + "."):
            print(f"  this skill reads la-gram-git {lagramgit.MAJOR}.x; install {lagramgit.NPX_PACKAGE}")
    print(f"browser for PNG previews: {render.chrome() or 'none found (SVG only); set CHROME'}")
    print(f"skill directory: {os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))}")
    return 0
