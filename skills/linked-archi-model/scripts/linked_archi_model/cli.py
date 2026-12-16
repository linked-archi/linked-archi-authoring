"""la-model: add elements and relationships to a Linked.Archi model file as la-gram writes them.

  la-model new FILE --name NAME --outdir DIR [--namespace NS] [--prefix P] [--metamodel MM ...] [--agent IRI]
  la-model inventory MODEL [--find TEXT]
  la-model resolve MODEL [NAME ...] [--type TYPE] [--from FILE] [--json] [--limit N]
  la-model add MODEL SPEC --outdir DIR [--write | --out FILE] [--agent IRI] [--no-fix] [--json]
  la-model doctor

MODEL is a model file la-gram opens: TriG (.trig, la-gram's default) or Turtle (.ttl); N-Quads
and N-Triples are read too. `add` is a dry run unless --write or --out is given; `new` writes a
file that does not exist yet. Exit codes: 0 done, 1 problems found, 2 the command could not run.
With --json, `add` and `resolve` print one JSON object, also when the command could not run.
"""
import argparse
import json
import os
import platform
import sys

from . import COMMAND, __version__


def _parser():
    ap = argparse.ArgumentParser(prog=COMMAND, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"{COMMAND} {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("new", help="start a model file as la-gram starts a new model")
    p.add_argument("file", help="the file to make, .trig or .ttl; never one that exists")
    p.add_argument("--name", required=True, help="the model's name")
    p.add_argument("--outdir", required=True, help="work directory: the file before it is put in place")
    p.add_argument("--namespace", help="the model's namespace, where every IRI of it is minted; "
                                       "minted under https://example.org/ as la-gram does when left out")
    p.add_argument("--prefix", default="m", help="the namespace's prefix (default m, as la-gram's)")
    p.add_argument("--metamodel", action="append", default=[], metavar="MM",
                   help="a metamodel it conforms to: ArchiMate4, ArchiMate3.2, ArchitectureDecisions, "
                        "ArchitectureProcesses, Basic, or an IRI; repeat for several (default ArchiMate4)")
    p.add_argument("--lang", default="en", help="the language of its name (default en)")
    p.add_argument("--agent", metavar="IRI", help="the agent that runs the skill, named in the record of the edit")
    p.add_argument("--no-fix", action="store_true",
                   help="write without la-gram-git fix: valid RDF, not laid out as la-gram writes it")

    p = sub.add_parser("inventory", help="the elements, relationships and folders, or what a name could mean")
    p.add_argument("model")
    p.add_argument("--find", metavar="TEXT", help="only the elements whose name has these words or is close to it")

    p = sub.add_parser("resolve", help="what names could mean in the model, before a spec is written")
    p.add_argument("model")
    p.add_argument("names", nargs="*", metavar="NAME", help="a name to look up; quote one with spaces")
    p.add_argument("--type", metavar="TYPE", help="the element type the names given here are meant to have")
    p.add_argument("--from", dest="from_file", metavar="FILE",
                   help="names from a file: a list of names (or of name and type), a la-model spec or a la-view spec")
    p.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    p.add_argument("--limit", type=int, default=5, metavar="N", help="matches shown for each name (default 5)")

    p = sub.add_parser("add", help="add elements and relationships from a spec (a dry run unless --write or --out)")
    p.add_argument("model")
    p.add_argument("spec", help="YAML or JSON: source, elements, relationships (references/spec-format.md)")
    p.add_argument("--outdir", required=True, help="work directory: report, the checked file")
    w = p.add_mutually_exclusive_group()
    w.add_argument("--write", action="store_true", help="write the result over MODEL")
    w.add_argument("--out", help="write the result to this file instead")
    p.add_argument("--agent", metavar="IRI",
                   help="the agent that runs the skill: named beside it in the record of the edit, and "
                        "what the edit adds is attributed to it")
    p.add_argument("--no-fix", action="store_true",
                   help="write without la-gram-git fix: valid RDF, not laid out as la-gram writes it")
    p.add_argument("--json", action="store_true",
                   help="print the report as one JSON object; it is saved as add-model-report.json either way")

    sub.add_parser("doctor", help="what this command runs with, and what it can find")
    return ap


def main(argv=None):
    a = _parser().parse_args(argv)
    if a.command == "doctor":
        return doctor()
    from .rdf import ModelError, ModelFile
    try:
        if a.command == "new":
            from .new import new_model
            return new_model(a.file, a.name, a.outdir, namespace=a.namespace, prefix=a.prefix,
                             metamodels=a.metamodel, lang=a.lang, agent=a.agent, fix=not a.no_fix)
        if a.command == "add":
            from .add import add_content
            return add_content(a.model, a.spec, a.outdir, write=a.write, out=a.out, fix=not a.no_fix, agent=a.agent,
                               as_json=a.json)
        if a.command == "resolve":
            from .resolve import run
            return run(ModelFile(a.model), a.names, a.type, a.from_file, as_json=a.json, limit=a.limit)
        if a.command == "inventory":
            from .inventory import inventory
            return inventory(ModelFile(a.model), find=a.find)
    except (ModelError, OSError) as e:
        if getattr(a, "json", False):
            # A program reading the output reads why too, in the form it reads a report.
            print(json.dumps({"command": f"{COMMAND} {a.command}", "version": __version__, "exit": 2,
                              "error": str(e)}, indent=2, ensure_ascii=False))
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    return 2


def doctor():
    from . import bootstrap, lagramgit
    from .elements import ElementTypes
    from .forms import Forms
    print(f"{COMMAND} {__version__}")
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
    table, forms = ElementTypes(), Forms()
    print(f"element types: {len(table.types)} of {len(table.metamodels)} metamodels, from {table.source}")
    print(f"relationship types: {len(forms.classes)}, from {forms.source}")
    print(f"skill directory: {os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))}")
    return 0
