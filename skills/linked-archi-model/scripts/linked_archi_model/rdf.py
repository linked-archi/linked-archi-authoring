"""A model file read with pyoxigraph, and the vocabulary and IRI layout la-gram writes it in.

The layout is the one every Linked.Archi tool shares (meta.linked.archi, IRI Minting):

    {ns}model                               the arch:Model
    {ns}{kind}/{uuid}                       an element, relationship, view or folder
    {view}#node-{uuid}  {view}#link-{uuid}  a shape, named in its view's IRI
    {link}-points-{i}  {link}-point-{i}     a route's list cells and points
    {ns}graph/model|semantic|views|provenance   the named graphs of a TriG file

Names a model already has are never changed; only what is added is minted.
"""
import os
import re
import uuid
from collections import Counter

import pyoxigraph as ox

ARCH = "https://meta.linked.archi/core#"
VIS = "https://meta.linked.archi/core-vis#"
AM4 = "https://meta.linked.archi/archimate4/onto#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
XSD = "http://www.w3.org/2001/XMLSchema#"
PROV = "http://www.w3.org/ns/prov#"
VANN = "http://purl.org/vocab/vann/"
DCT = "http://purl.org/dc/terms/"
SCHEMA = "https://schema.org/"

#: Prefixes a spec may use without the model file binding them. The file's own come first.
KNOWN_PREFIXES = {
    "arch": ARCH, "arch-vis": VIS, "av": VIS,
    "am4": AM4, "am4mm": "https://meta.linked.archi/archimate4/metamodel#",
    "am4vp": "https://meta.linked.archi/archimate4/viewpoints#",
    "rdf": RDF, "rdfs": RDFS, "skos": SKOS, "xsd": XSD, "prov": PROV, "vann": VANN,
    "dcterms": DCT, "schema": SCHEMA,
}

SPARQL_PREFIXES = f"""PREFIX arch: <{ARCH}>
PREFIX av: <{VIS}>
PREFIX am4: <{AM4}>
PREFIX rdf: <{RDF}>
PREFIX rdfs: <{RDFS}>
PREFIX skos: <{SKOS}>
PREFIX prov: <{PROV}>
PREFIX vann: <{VANN}>
PREFIX dcterms: <{DCT}>
PREFIX schema: <{SCHEMA}>
"""

FORMATS = {
    ".trig": ox.RdfFormat.TRIG,
    ".ttl": ox.RdfFormat.TURTLE,
    ".nq": ox.RdfFormat.N_QUADS,
    ".nt": ox.RdfFormat.N_TRIPLES,
}
GRAPH_FORMATS = (ox.RdfFormat.TRIG, ox.RdfFormat.N_QUADS)
GRAPH_KINDS = ("model", "semantic", "views", "provenance")

_IRI_FORBIDDEN = re.compile(r'[\s<>"{}|\\^`]')
_PN_LOCAL = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")


class ModelError(ValueError):
    """The file cannot be worked on: not RDF, not one model, or a format not supported."""


def nn(iri):
    return ox.NamedNode(iri)


def literal(text, lang=None, datatype=None):
    if lang:
        return ox.Literal(text, language=lang)
    if datatype:
        return ox.Literal(text, datatype=ox.NamedNode(datatype))
    return ox.Literal(text)


def double(value):
    """A coordinate, as la-gram writes one: a whole number, typed xsd:double."""
    return ox.Literal(str(int(round(value))), datatype=ox.NamedNode(XSD + "double"))


def sparql_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r") + '"'


def check_iri(iri):
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", iri) or _IRI_FORBIDDEN.search(iri):
        raise ModelError(f"not an absolute IRI: {iri!r}")
    return iri


def local(iri):
    return re.split(r"[/#]", iri.rstrip("/#"))[-1]


def ensure_namespace(ns):
    ns = ns.strip()
    return ns if re.search(r"[/#:]$", ns) else ns + "/"


def mint(namespace, kind):
    """A new `{ns}{kind}/{uuid}`, as la-gram mints an element, relationship, view or folder."""
    return f"{ensure_namespace(namespace)}{kind}/{uuid.uuid4()}"


def mint_shape(view_iri, kind, namespace):
    """A new node or link in its view's IRI; flat in the namespace when the view's IRI already has a `#`."""
    if "#" in view_iri:
        return f"{ensure_namespace(namespace)}{kind}-{uuid.uuid4()}"
    return f"{view_iri}#{kind}-{uuid.uuid4()}"


def part(owner, *segments):
    """A part of `owner`: joined with `-` after a `#`, with `/` elsewhere."""
    return ("-" if "#" in owner else "/").join([owner, *segments])


class ModelFile:
    """A Linked.Archi model file: its quads, prefixes, model, namespace and graphs."""

    def __init__(self, path):
        self.path = path
        ext = os.path.splitext(path)[1].lower()
        if ext not in FORMATS:
            raise ModelError(f"{path}: unsupported extension {ext!r}; use .trig, .ttl, .nq or .nt "
                             "(la-gram saves any of its formats as TriG or Turtle)")
        self.ext = ext
        self.format = FORMATS[ext]
        with open(path, "rb") as f:
            data = f.read()
        try:
            parser = ox.parse(data, format=self.format)
            quads = list(parser)
            self.prefixes = dict(getattr(parser, "prefixes", {}) or {})
        except (SyntaxError, ValueError, OSError) as e:
            raise ModelError(f"{path}: does not parse as {ext[1:]}: {e}") from e
        self.store = ox.Store()
        self.store.extend(quads)
        self._read_model()

    # -- what the file says
    def _read_model(self):
        models = sorted({r["m"] for r in self.select("SELECT ?m WHERE { ?m a arch:Model }")})
        if len(models) != 1:
            raise ModelError(f"{self.path}: {len(models)} arch:Model resources; this needs exactly one")
        self.model_iri = models[0]
        declared = self.select(f"SELECT ?ns WHERE {{ <{self.model_iri}> vann:preferredNamespaceUri ?ns }}")
        if declared and declared[0]["ns"]:
            self.namespace = ensure_namespace(declared[0]["ns"])
        else:
            m = re.search(r"[/#]model$", self.model_iri)
            if m:
                self.namespace = self.model_iri[: m.start() + 1]
            else:
                self.namespace = ensure_namespace(self.model_iri)
        self.metamodels = [r["mm"] for r in self.select(
            f"SELECT ?mm WHERE {{ <{self.model_iri}> arch:modelConformsToMetamodel ?mm }} ORDER BY ?mm")]
        langs = Counter(q.object.language for q in self.store.quads_for_pattern(None, nn(SKOS + "prefLabel"), None)
                        if isinstance(q.object, ox.Literal) and q.object.language)
        self.lang = langs.most_common(1)[0][0] if langs else "en"
        self.named = self.format in GRAPH_FORMATS and any(
            not isinstance(q.graph_name, ox.DefaultGraph) for q in self.store)
        self.graphs = {}
        if self.named:
            names = sorted({q.graph_name.value for q in self.store if isinstance(q.graph_name, ox.NamedNode)})
            for kind in GRAPH_KINDS:
                own = [g for g in names if g.endswith(f"graph/{kind}")]
                if own:
                    self.graphs[kind] = own[0]
            for kind, pattern in (("semantic", f"?s a <{ARCH}View>"), ("views", f"?s a <{VIS}ArchNode>"),
                                  ("model", f"?s a <{ARCH}Model>")):
                if kind not in self.graphs:
                    found = self.select(f"SELECT DISTINCT ?g WHERE {{ GRAPH ?g {{ {pattern} }} }} LIMIT 1", union=False)
                    if found:
                        self.graphs[kind] = found[0]["g"]

    def graph(self, kind):
        """Where a new statement of `kind` goes: the file's graph for it, la-gram's name for one, or the default graph."""
        if not self.named:
            return ox.DefaultGraph()
        return nn(self.graphs.get(kind) or f"{self.namespace}graph/{kind}")

    # -- queries
    def select(self, query, union=True, store=None):
        result = (store or self.store).query(SPARQL_PREFIXES + query, use_default_graph_as_union=union)
        names = [v.value for v in result.variables]
        return [{n: (None if s[n] is None else s[n].value) for n in names} for s in result]

    def ask(self, query, store=None):
        return bool((store or self.store).query(SPARQL_PREFIXES + query, use_default_graph_as_union=True))

    def exists(self, iri):
        return any(True for _ in self.store.quads_for_pattern(nn(iri), None, None))

    # -- names
    def expand(self, ref):
        """A spec's reference as an IRI: a full IRI, <IRI>, prefix:local, or a name in the model's namespace.

        A bare name is tried as given under the namespace and then under each kind, so `element/…`
        can be left out: `web-shop`, `element/3f2c…` and `3f2c…` all find `{ns}element/3f2c…`.
        """
        ref = str(ref).strip()
        if ref.startswith("<") and ref.endswith(">"):
            return check_iri(ref[1:-1])
        if re.match(r"^(https?|urn):", ref):
            return check_iri(ref)
        prefix, colon, rest = ref.partition(":")
        if colon:
            ns = self.prefixes.get(prefix) or KNOWN_PREFIXES.get(prefix)
            if ns is None:
                raise ModelError(f"unknown prefix in {ref!r}")
            return check_iri(ns + rest)
        candidates = [self.namespace + ref] + [f"{self.namespace}{k}/{ref}" for k in
                                               ("element", "relationship", "view", "folder")]
        for c in candidates:
            if self.exists(c):
                return check_iri(c)
        return check_iri(candidates[0])

    def compact(self, iri):
        """A short form for reports: prefix:local where the file binds one, else <iri>."""
        best = None
        for p, ns in {**KNOWN_PREFIXES, **self.prefixes}.items():
            if iri.startswith(ns) and _PN_LOCAL.match(iri[len(ns):]) and (best is None or len(ns) > len(best[1])):
                best = (p, ns)
        if best:
            return f"{best[0]}:{iri[len(best[1]):]}"
        if iri.startswith(self.namespace):
            return iri[len(self.namespace):]
        return f"<{iri}>"

    def label(self, iri, store=None):
        rows = self.select(f"SELECT ?l WHERE {{ <{iri}> skos:prefLabel ?l }} ORDER BY ?l", store=store)
        return rows[0]["l"] if rows else local(iri)


def serialize(model, store, path):
    """Write `store` to `path` in the model file's format, with the file's prefixes."""
    prefixes = dict(KNOWN_PREFIXES)
    prefixes.pop("av", None)
    prefixes.update(model.prefixes)
    if model.format in (ox.RdfFormat.TURTLE, ox.RdfFormat.N_TRIPLES):
        stray = [q for q in store if not isinstance(q.graph_name, ox.DefaultGraph)]
        if stray:
            raise ModelError(f"{len(stray)} statements in named graphs cannot be written as {model.ext[1:]}")
        data = (q.triple for q in store)
    else:
        data = iter(store)
    kwargs = {"prefixes": prefixes} if model.format in (ox.RdfFormat.TURTLE, ox.RdfFormat.TRIG) else {}
    with open(path, "wb") as f:
        ox.serialize(data, f, format=model.format, **kwargs)


def triples(store):
    """The statements without their graphs: what `la-gram-git fix` promises not to change."""
    return {q.triple for q in store}
