"""la-model: add elements and relationships to a Linked.Archi model file as la-gram writes them.

  la-model new FILE --name NAME --outdir DIR [--namespace NS] [--prefix P] [--metamodel MM ...] [--agent IRI]
  la-model inventory MODEL [--find TEXT]
  la-model types MODEL [--json]
  la-model resolve MODEL [NAME ...] [--type TYPE] [--from FILE] [--json] [--limit N]
  la-model add MODEL SPEC --outdir DIR [--write | --out FILE] [--agent IRI] [--no-fix] [--json]
  la-model register init MODEL REGISTER --source FILE IRI [--source FILE IRI ...]
  la-model register segment REGISTER [--words N] [--overlap N]
  la-model register import REGISTER FILE [FILE ...]
  la-model register locate REGISTER
  la-model register check MODEL REGISTER
  la-model register review MODEL REGISTER [--limit N]
  la-model register bind MODEL REGISTER (ENTRY ANSWER | --exact)
  la-model register spec MODEL REGISTER [--added REPORT]
  la-model doctor

MODEL is a model file la-gram opens: TriG (.trig, la-gram's default) or Turtle (.ttl); N-Quads
and N-Triples are read too. `add` is a dry run unless --write or --out is given; `new` writes a
file that does not exist yet. A register (references/register.md) holds what long texts name,
for a person to confirm before `register spec` writes the specs `add` and la-view run. Exit codes:
0 done, 1 problems found, 2 the command could not run. With --json, `add`, `resolve` and the
register's commands print one JSON object, also when the command could not run.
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

    p = sub.add_parser("types", help="the element and relationship types a spec may name: those of the metamodels "
                                     "the model conforms to, and core's")
    p.add_argument("model")
    p.add_argument("--json", action="store_true", help="print one JSON object instead of text")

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

    p = sub.add_parser("register", help="a register of what long texts name, for a person to confirm before the "
                                        "model changes (references/register.md)")
    rs = p.add_subparsers(dest="action", required=True)
    q = rs.add_parser("init", help="start a register for a model and the texts to read")
    q.add_argument("model")
    q.add_argument("register", help="the register to make: register.json, in the folder of the run")
    q.add_argument("--source", nargs=2, action="append", required=True, metavar=("FILE", "IRI"),
                   help="a text to read, and the IRI it is published or kept at; repeat for several")
    q = rs.add_parser("segment", help="segments.json: the parts of each text an agent reads, at speaker turns "
                                      "or paragraphs")
    q.add_argument("register")
    q.add_argument("--words", type=int, default=2000, metavar="N", help="words in a part, about (default 2000)")
    q.add_argument("--overlap", type=int, default=1, metavar="N",
                   help="turns or paragraphs a part shares with the one before (default 1)")
    q = rs.add_parser("import", help="the candidates files extracting agents wrote, added to the register")
    q.add_argument("register")
    q.add_argument("files", nargs="+", metavar="FILE", help="a candidates file: segment, entries and coverage")
    q = rs.add_parser("locate", help="the lines of each quote, written into the register")
    q.add_argument("register")
    q = rs.add_parser("check", help="the register against the model: problems, and what is still open")
    q.add_argument("model")
    q.add_argument("register")
    q.add_argument("--candidates", nargs="+", metavar="FILE",
                   help="instead, candidates files as import, locate and check would take them, for the agent that "
                        "wrote them: what to correct; nothing is written")
    q = rs.add_parser("review", help="review.md for the person, and resolve.json, beside the register")
    q.add_argument("model")
    q.add_argument("register")
    q.add_argument("--limit", type=int, default=5, metavar="N", help="candidates listed for an entry (default 5)")
    q = rs.add_parser("bind", help="an answer of the person's, written into the register")
    q.add_argument("model")
    q.add_argument("register")
    q.add_argument("entry", nargs="?", help="the id of the entry the answer is about")
    w = q.add_mutually_exclusive_group(required=True)
    w.add_argument("--existing", metavar="IRI|N", help="the model's element (or relationship): its IRI, or the "
                                                       "number of a candidate the review listed")
    w.add_argument("--new", action="store_true", help="a new element (or relationship)")
    w.add_argument("--left-out", metavar="WHY", help="not for the model, and why")
    w.add_argument("--same", metavar="ID", help="the entry ID is this one too: make them one")
    w.add_argument("--not-same", metavar="ID", help="the entry ID is another thing")
    w.add_argument("--unresolved", action="store_true", help="to decide again")
    w.add_argument("--exact", action="store_true",
                   help="bind every entry of the review's first list: the same name and type as one element")
    q.add_argument("--type", metavar="TYPE", help="with --new: the type it is, one of those considered or another; "
                                                "a left-out entry becomes an element of it")
    q.add_argument("--by", choices=("person", "rule"), default="person", help="who decided (default person)")
    q = rs.add_parser("spec", help="model-spec.yaml and a spec for each view, from a register with nothing open")
    q.add_argument("model")
    q.add_argument("register")
    q.add_argument("--added", metavar="REPORT", help="la-model add's add-model-report.json from the dry run of "
                                                     "model-spec.yaml: the IRIs of what it adds, for the views")
    for q in rs.choices.values():
        q.add_argument("--json", action="store_true", help="print one JSON object instead of text")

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
        if a.command == "types":
            from .typelist import run
            return run(ModelFile(a.model), as_json=a.json)
        if a.command == "register":
            return _register(a)
    except (ModelError, OSError) as e:
        if getattr(a, "json", False):
            # A program reading the output reads why too, in the form it reads a report.
            command = f"{COMMAND} {a.command}" + (f" {a.action}" if a.command == "register" else "")
            print(json.dumps({"command": command, "version": __version__, "exit": 2,
                              "error": str(e)}, indent=2, ensure_ascii=False))
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    return 2


def _register(a):
    from .rdf import ModelError, ModelFile
    from .register import Register
    if a.action == "init":
        from .register import init
        return init(ModelFile(a.model), a.register, a.source, as_json=a.json)
    reg = Register(a.register)
    if a.action == "segment":
        from .register import segment
        if a.words < 200 or a.overlap < 0:
            raise ModelError("--words is 200 or more, and --overlap 0 or more")
        return segment(reg, a.words, a.overlap, as_json=a.json)
    if a.action == "import":
        from .register import import_candidates
        return import_candidates(reg, a.files, as_json=a.json)
    if a.action == "locate":
        from .register import locate
        return locate(reg, as_json=a.json)
    model = ModelFile(a.model)
    if a.action == "check":
        from .register_check import run, run_candidates
        if a.candidates:
            return run_candidates(model, reg, a.candidates, as_json=a.json)
        return run(model, reg, as_json=a.json)
    if a.action == "review":
        from .register_review import review
        return review(model, reg, limit=a.limit, as_json=a.json)
    if a.action == "bind":
        from .register_review import bind
        if a.exact == bool(a.entry):
            raise ModelError("give an entry and its answer, or --exact alone")
        return bind(model, reg, a.entry, existing=a.existing, new=a.new, left_out=a.left_out, same=a.same,
                    not_same=a.not_same, unresolved=a.unresolved, exact=a.exact, by=a.by, type_=a.type,
                    as_json=a.json)
    from .register_spec import run
    return run(model, reg, added=a.added, as_json=a.json)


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
