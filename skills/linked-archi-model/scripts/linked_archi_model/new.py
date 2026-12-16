"""Start a model file as la-gram starts a new model: the model, and one empty diagram.

la-gram writes a new model as its resource — its name, its namespace and prefix, the metamodels it
conforms to, when it was made — and a first diagram, *Default View*, which it opens; it makes one
when it opens a model that has none, so a file without it would not come out of la-gram's Save
as it went in. The new file is recorded as an edit of this skill's, as `add` records one, laid out
by `la-gram-git fix`, read back and compared with what was planned, and checked with
`la-gram-git check`. It is never written over a file that exists.
"""
import os
import re
import shutil
import types
import uuid

import pyoxigraph as ox

from . import lagramgit, provenance
from .elements import ElementTypes
from .names import key
from .rdf import (ARCH, DCT, FORMATS, GRAPH_FORMATS, KNOWN_PREFIXES, PROV, RDF, SKOS, VANN, ModelError, check_iri,
                  ensure_namespace, literal, local, mint, nn, serialize)

DEFAULT_METAMODEL = "https://meta.linked.archi/archimate4/metamodel#ArchiMate4"
DEFAULT_BASE = "https://example.org/"
DEFAULT_VIEW = "Default View"
PREFIX = re.compile(r"^[A-Za-z]([\w.-]*[\w-])?$")  # a Turtle prefix name, as la-gram accepts one


def new_model(path, name, outdir, namespace=None, prefix="m", metamodels=(), lang="en", agent=None, fix=True):
    """Run the command; returns the exit code (0 written, 1 problems found)."""
    problems, warnings, report = [], [], []
    ext = os.path.splitext(path)[1].lower()
    if ext not in FORMATS:
        raise ModelError(f"{path}: use .trig, la-gram's default, or .ttl")
    if os.path.exists(path):
        raise ModelError(f"{path} exists: la-model new never writes over a file")
    if not name or not name.strip() or "\n" in name.strip():
        raise ModelError("--name is required, one line of text")
    if not PREFIX.match(prefix or ""):
        raise ModelError(f"--prefix {prefix!r} is not a prefix name: a letter, then letters, digits, '_', '-' or '.'")
    table = ElementTypes()
    chosen = []
    for ref in metamodels or [DEFAULT_METAMODEL]:
        iri, why = _metamodel(table, ref)
        if why:
            problems.append(why)
        elif iri not in chosen:
            chosen.append(iri)
            if iri not in table.metamodels:
                warnings.append(f"{iri} is not a metamodel la-gram bundles: la-gram loads it from its address, and "
                                "la-model add checks no element type of it")
    if namespace:
        namespace = ensure_namespace(check_iri(namespace.strip()))
    else:
        namespace = f"{DEFAULT_BASE}{_slug(chosen[0] if chosen else None)}/{uuid.uuid4()}/"
        warnings.append(f"no --namespace: minted {namespace} as la-gram does; give the model's own address to keep")
    if agent is not None and ":" not in agent:
        raise ModelError(f"the agent is named by an IRI, such as https://example.org/agents/drafter, not {agent!r}")
    model_iri = f"{namespace}model"
    view_iri = mint(namespace, "view")
    report += [f"model: {name.strip()} ({model_iri}), prefix {prefix}",
               "conforms to: " + (", ".join(table.metamodels.get(m, {}).get("label", m) for m in chosen) or "nothing"),
               f"first diagram: {DEFAULT_VIEW} ({view_iri})"]
    if problems:
        return _finish(report, problems, warnings)

    os.makedirs(outdir, exist_ok=True)
    head = types.SimpleNamespace(namespace=namespace, model_iri=model_iri, ext=ext, format=FORMATS[ext],
                                 prefixes={prefix: namespace, "am4mm": "https://meta.linked.archi/archimate4/metamodel#"})
    when = provenance.timestamp()
    planned = [(model_iri, RDF + "type", nn(ARCH + "Model"), "model"),
               (model_iri, SKOS + "prefLabel", literal(name.strip(), lang=lang), "model"),
               (model_iri, VANN + "preferredNamespacePrefix", literal(prefix), "model"),
               (model_iri, VANN + "preferredNamespaceUri", literal(namespace), "model"),
               (model_iri, DCT + "created", when, "model")]
    planned += [(model_iri, ARCH + "modelConformsToMetamodel", nn(m), "model") for m in chosen]
    planned += [(view_iri, RDF + "type", nn(ARCH + "View"), "semantic"),
                (view_iri, RDF + "type", nn(ARCH + "Diagram"), "semantic"),
                (view_iri, ARCH + "inModel", nn(model_iri), "semantic"),
                (view_iri, SKOS + "prefLabel", literal(DEFAULT_VIEW, lang="en"), "semantic")]
    planned = [(nn(s), nn(p), o, kind) for s, p, o, kind in planned]
    store = ox.Store()
    named = head.format in GRAPH_FORMATS

    def graph(kind):
        return nn(f"{namespace}graph/{kind}") if named else ox.DefaultGraph()

    store.extend(ox.Quad(s, p, o, graph(kind)) for s, p, o, kind in planned)
    activity, stamped, stamps, _ = provenance.stamp(head, store, [(s, p, o) for s, p, o, _ in planned], when=when,
                                                    agent=agent)
    if agent:
        # The model is made by the edit too: attributed as what `add` makes is.
        stamps.append((nn(model_iri), nn(PROV + "wasAttributedTo"), nn(agent), "provenance"))
    store.extend(ox.Quad(s, p, o, graph(kind)) for s, p, o, kind in stamps)
    expected = {ox.Triple(s, p, o) for s, p, o, _ in planned + stamps}
    by = f"by {agent} " if agent else ""
    report.append(f"recorded as an edit {by}with {provenance.NAME} {provenance.__version__}: {activity}")

    work = os.path.join(outdir, f"{os.path.splitext(os.path.basename(path))[0]}.new{ext}")
    serialize(head, store, work)
    command, how = lagramgit.resolve() if fix else (None, "")
    if fix and command is None:
        problems.append(f"la-gram-git {how}; pass --no-fix to write without la-gram's form")
        return _finish(report, problems, warnings)
    if fix:
        code, text = lagramgit.run(command, ["fix", os.path.abspath(work)], cwd=outdir)
        report.append(f"la-gram-git fix: exit {code}")
        if code != 0:
            problems.append(f"la-gram-git fix failed: {text.splitlines()[-1] if text else 'no output'}")
            return _finish(report, problems, warnings)
    else:
        warnings.append("written without la-gram-git fix: valid RDF, not laid out as la-gram writes it")
    parsed = ox.Store()
    with open(work, "rb") as f:
        parsed.extend(ox.parse(f.read(), format=head.format))
    got = {q.triple for q in parsed}
    report.append(f"triples: {len(got)}; unexpected {len(got - expected)}; missing {len(expected - got)}")
    if got != expected:
        problems.append("the written file does not hold exactly the planned statements (see the triples line)")
    if fix and not problems:
        code, text = lagramgit.run(command, ["check", os.path.abspath(work)], cwd=outdir)
        if code == 0:
            report.append("la-gram-git check: passed")
        else:
            report.append(f"la-gram-git check: exit {code}")
            failures = [f"      {line.strip()}" for line in (text or "").splitlines() if line.startswith("    ")]
            problems.append("\n".join(["la-gram-git check fails on the new model:"] + (failures or [f"      {text}"])))
    if not problems:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        shutil.copyfile(work, path)
        report.append(f"WRITTEN: {path}")
    return _finish(report, problems, warnings)


def _slug(metamodel):
    """What la-gram mints a model's namespace under: the metamodel's first path segment, its version cut."""
    found = re.match(r"^https?://[^/]+/([^/#]+)", metamodel or "")
    segment = re.sub(r"[0-9.]+$", "", found[1] if found else "model")
    return re.sub(r"[^a-z0-9-]", "", segment, flags=re.I).lower() or "model"


def _metamodel(table, ref):
    """A metamodel by IRI, prefix:local, or name (`ArchiMate4`, `ArchiMate 4.0`): (IRI, None) or (None, why)."""
    ref = str(ref).strip()
    if ref.startswith("<") and ref.endswith(">"):
        return check_iri(ref[1:-1]), None
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", ref) or ref.startswith("urn:"):
        return check_iri(ref), None
    prefix, colon, rest = ref.partition(":")
    if colon and prefix in KNOWN_PREFIXES:
        return check_iri(KNOWN_PREFIXES[prefix] + rest), None
    names = {}
    for iri, m in table.metamodels.items():
        for n in (local(iri), m["label"], re.sub(r"\s*metamodel$", "", m["label"], flags=re.I)):
            names.setdefault(key(n), set()).add(iri)
    found = names.get(key(ref), set())
    if len(found) == 1:
        return next(iter(found)), None
    known = ", ".join(sorted(local(i) for i in table.metamodels))
    return None, f"no metamodel {ref!r} among those la-gram bundles ({known}); give its IRI"


def _finish(report, problems, warnings):
    report = report + ["warnings:"] + ([f"  - {w}" for w in warnings] or ["  none"])
    if problems:
        report += ["problems:"] + [f"  - {p}" for p in problems]
    print("\n".join(report))
    return 1 if problems else 0
