"""What a change comes from: the IRIs a spec's `source` means, written as `prov:wasDerivedFrom`.

A source is written as:

- an IRI, `<IRI>` or `prefix:local`: taken as given;
- the name of a document of the spec's `sources:`, or of a concept of the model, such as a
  decision it records;
- a mapping, for a part of a document or a recording, written as a fragment of its IRI:

      {iri: IRI, lines: [41, 42]}         IRI#line=40,42     lines 41 to 42 (RFC 5147, RFC 7763)
      {iri: IRI, chars: [1200, 1265]}     IRI#char=1200,1265 (RFC 5147; text/plain only)
      {iri: IRI, file: PATH, quote: TEXT} IRI#line=…         the lines the quote is on
      {iri: IRI, time: [754, 781]}        IRI#t=754,781      seconds, the end excluded (Media Fragments 1.0)
      {iri: IRI, time: "12:34"}           IRI#t=754          from then to the end

  `file` is the document's local copy, relative to the spec: with it, lines and characters must
  lie inside it, and a quote must be in it once. `document: NAME` stands for the `iri` and `file`
  of an entry of the spec's `sources:`.

RFC 5147 counts positions from zero, between lines or characters: `#line=40,42` is lines 41 and
42, and a line ending (CR LF, CR or LF) counts as one character. RFC 7763 gives Markdown `line=`
alone, so a quote is named by its lines, which a person can find too.
"""
import difflib
import os
import re

from .rdf import KNOWN_PREFIXES, ModelError, check_iri, sparql_string

SELECTIONS = ("lines", "chars", "quote", "time")
SOURCE_KEYS = {"iri", "file", "document", *SELECTIONS}
DOCUMENT_KEYS = {"iri", "file"}
MARKDOWN = (".md", ".markdown", ".mdown", ".mkd")
EMPHASIS = "*_`"  # Markdown's marks of emphasis and code, which a quote of the text leaves out


class Document:
    """A document's IRI, and its local copy as text: its lines as RFC 5147 counts them."""

    def __init__(self, iri, path=None):
        self.iri, self.path, self.text, self.lines = iri, path, None, []
        if path is not None:
            try:
                with open(path, encoding="utf-8-sig") as f:  # a BOM is not counted (RFC 5147, 2.1.2)
                    raw = f.read()
            except UnicodeDecodeError:
                raise ModelError(f"{path} is not UTF-8 text") from None
            # Every line ending counts as one character, whatever it is made of (RFC 5147, 4.1).
            self.text = raw.replace("\r\n", "\n").replace("\r", "\n")
            self.lines = self.text.split("\n") if self.text else []
            if self.text.endswith("\n"):
                self.lines.pop()  # the ending of the last line starts no line

    @property
    def markdown(self):
        return (self.path or self.iri.split("#")[0].split("?")[0]).lower().endswith(MARKDOWN)

    def line_of(self, offset):
        return self.text.count("\n", 0, offset) + 1

    def find(self, quote, within=None):
        """Where a quote is: [(first line, last line)] of each place it is found.

        Spaces are read as one space, a line ending as a space. If it is not found so, it is looked
        for with case aside, and then, in Markdown, without the marks of emphasis and code.
        """
        passes = [("", False), ("", True)] + ([(EMPHASIS, True)] if self.markdown else [])
        for drop, fold in passes:
            text, at = _squeeze(self.text, drop, fold)
            wanted, _ = _squeeze(str(quote), drop, fold)
            found, start = [], text.find(wanted) if wanted else -1
            while start != -1:
                first, last = self.line_of(at[start]), self.line_of(at[start + len(wanted) - 1])
                if within is None or (within[0] <= first and last <= within[1]):
                    found.append((first, last))
                start = text.find(wanted, start + 1)
            if found:
                return found
        return []

    def closest_line(self, quote):
        """The line most like a quote that is not found: (number, text), or None."""
        lines = {line.strip(): n for n, line in reversed(list(enumerate(self.lines, 1))) if line.strip()}
        close = difflib.get_close_matches(" ".join(str(quote).split()), list(lines), n=1, cutoff=0.5)
        return (lines[close[0]], close[0]) if close else None


def _squeeze(text, drop="", fold=False):
    """`text` with each run of spaces as one space and the characters of `drop` left out, lower case
    if `fold`; and, for each character of the result, where it is in `text`."""
    out, at = [], []
    for i, ch in enumerate(text):
        if ch in drop:
            continue
        if ch.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                at.append(i)
            continue
        if fold and len(ch.lower()) == 1:  # one character for one, so that the places hold
            ch = ch.lower()
        out.append(ch)
        at.append(i)
    if out and out[-1] == " ":
        out.pop()
        at.pop()
    return "".join(out), at


def documents(spec, spec_dir):
    """The spec's `sources:`, the documents its sources refer to by name: ({name: Document}, problems)."""
    value, found, problems = spec.get("sources"), {}, []
    if value is None:
        return found, problems
    if not isinstance(value, dict):
        return found, ["sources is a mapping: a name for each document, with its iri and, optionally, its file"]
    for name, d in value.items():
        if isinstance(d, str):
            d = {"iri": d}
        if not isinstance(d, dict):
            problems.append(f"sources: {name}: a mapping with iri and file")
            continue
        unknown = sorted(set(d) - DOCUMENT_KEYS)
        if unknown:
            problems.append(f"sources: {name}: unknown key {unknown[0]!r}: a document has iri and file")
            continue
        try:
            found[str(name)] = _document(d, spec_dir)
        except ModelError as e:
            problems.append(f"sources: {name}: {e}")
    return found, problems


_READ = {}  # (IRI, path, modified) -> Document: a file several entries quote is read once


def _document(d, spec_dir):
    if not d.get("iri"):
        raise ModelError("its iri is required: where the document is published or kept; file is its copy here")
    iri = check_iri(str(d["iri"]).strip())
    if not d.get("file"):
        return Document(iri)
    path = os.path.join(spec_dir, str(d["file"]))
    if not os.path.isfile(path):
        raise ModelError(f"file {d['file']} is not there (looked for {path})")
    known = (iri, os.path.abspath(path), os.path.getmtime(path))
    if known not in _READ:
        _READ[known] = Document(iri, path)
    return _READ[known]


def resolve_sources(model, contents, value, spec_dir, docs, extra=()):
    """The IRIs an entry is derived from: (IRIs, why any could not be read)."""
    if value is None or value == "" or value == []:
        return [], []
    refs = value if isinstance(value, list) else [value]
    found, whys = [], []
    for ref in refs:
        if isinstance(ref, dict):
            try:
                found.append(selection(ref, spec_dir, docs))
            except ModelError as e:
                whys.append(str(e))
            continue
        if not isinstance(ref, str) or not ref.strip():
            whys.append(f"{ref!r} is not an IRI, a name or a mapping")
            continue
        ref = ref.strip()
        if ref in docs:
            found.append(docs[ref].iri)
            continue
        if _iri_like(model, ref):
            try:
                found.append(model.expand(ref))
            except ModelError as e:
                whys.append(str(e))
            continue
        named = contents.named(ref, extra) or [{"iri": r["c"]} for r in model.select(
            f"SELECT DISTINCT ?c WHERE {{ ?c skos:prefLabel ?l ; arch:inModel ?m FILTER(STR(?l) = {sparql_string(ref)}) }}")]
        if len(named) == 1:
            found.append(named[0]["iri"])
        elif named:
            whys.append(f"the name {ref!r} matches {len(named)} concepts: give its IRI")
        else:
            whys.append(f"{ref!r} is no IRI, no document of sources:, and no concept of the model is named so")
    return list(dict.fromkeys(found)), whys


def derived_from(compact, entries, everything="everything added"):
    """What the entries come from, for a report: its lines, and the mark that numbers an entry's sources,
    "from 1, 2", or "" when it has none.

    Each entry has its `sources`. When every entry has the same, they are listed once and no entry
    is marked.
    """
    numbers = {}
    for x in entries:
        for s in x["sources"]:
            numbers.setdefault(s, len(numbers) + 1)
    if not numbers:
        return [], lambda x: ""
    if len({tuple(x["sources"]) for x in entries}) == 1:
        return [f"derived from (prov:wasDerivedFrom), for {everything}:"] + [f"  {compact(s)}" for s in numbers], \
            lambda x: ""
    return (["derived from (prov:wasDerivedFrom):"] + [f"  {n}. {compact(s)}" for s, n in numbers.items()],
            lambda x: f"from {', '.join(str(numbers[s]) for s in x['sources'])}" if x["sources"] else "")


def _iri_like(model, ref):
    if ref.startswith("<") or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", ref) or ref.startswith("urn:"):
        return True
    prefix, colon, rest = ref.partition(":")
    return bool(colon and rest and " " not in ref and (prefix in model.prefixes or prefix in KNOWN_PREFIXES))


def selection(ref, spec_dir, docs):
    """A source given as a mapping: its IRI, with the fragment its selection is written as."""
    unknown = sorted(set(ref) - SOURCE_KEYS)
    if unknown:
        raise ModelError(f"unknown key {unknown[0]!r}: a source has {', '.join(sorted(SOURCE_KEYS))}")
    if ref.get("document") is not None:
        if ref.get("iri") or ref.get("file"):
            raise ModelError("give document, or iri and file, not both")
        doc = docs.get(str(ref["document"]))
        if doc is None:
            raise ModelError(f"document {ref['document']!r} is not one of sources:"
                             + (f" ({', '.join(sorted(docs))})" if docs else " (the spec has none)"))
    else:
        doc = _document(ref, spec_dir)
    picked = [k for k in SELECTIONS if ref.get(k) is not None]
    if not picked:
        return doc.iri
    if len(picked) > 1 and set(picked) != {"quote", "lines"}:
        raise ModelError(f"one of {', '.join(SELECTIONS)}, not {' and '.join(picked)} (lines may narrow a quote)")
    if "#" in doc.iri:
        raise ModelError(f"{doc.iri} has a fragment already: give the document's IRI, and the part with "
                         f"{', '.join(SELECTIONS)}")
    if "quote" in picked:
        return f"{doc.iri}#line={_quote(doc, ref)}"
    kind = picked[0]
    if kind == "lines":
        first, last = _range(ref["lines"], "lines")
        if first < 1:
            raise ModelError("lines count from 1")
        if doc.text is not None and last > len(doc.lines):
            raise ModelError(f"lines {first} to {last}: {_name(doc)} has {len(doc.lines)} lines")
        return f"{doc.iri}#line={first - 1},{last}"
    if kind == "chars":
        if doc.markdown:
            raise ModelError("a Markdown document's part is given by lines or a quote: RFC 7763 defines line= alone")
        start, end = _range(ref["chars"], "chars")
        if start < 0 or end <= start:
            raise ModelError("chars: [start, end], counted from 0, the end after the last character, so end > start")
        if doc.text is not None and end > len(doc.text):
            raise ModelError(f"chars {start} to {end}: {_name(doc)} has {len(doc.text)} characters")
        return f"{doc.iri}#char={start},{end}"
    if not isinstance(ref["time"], (list, tuple)):
        return f"{doc.iri}#t={_number(_seconds(ref['time']))}"
    start, end = (_seconds(v) for v in _pair(ref["time"], "time"))
    if end <= start:
        raise ModelError("time: [start, end] in seconds, the end after the start")
    return f"{doc.iri}#t={_number(start)},{_number(end)}"


def _quote(doc, ref):
    if doc.text is None:
        raise ModelError("a quote is found in the document's file: give file, or document with one")
    if not isinstance(ref["quote"], str) or not ref["quote"].strip():
        raise ModelError("quote: text of the document")
    within = _range(ref["lines"], "lines") if ref.get("lines") is not None else None
    places = doc.find(ref["quote"], within)
    if len(places) == 1:
        first, last = places[0]
        return f"{first - 1},{last}"
    if places:
        where = ", ".join(f"line {a}" if a == b else f"lines {a}-{b}" for a, b in places[:5])
        raise ModelError(f"the quote is in {_name(doc)} {len(places)} times ({where}"
                         + (", …" if len(places) > 5 else "") + "): give lines too, or quote more")
    near = doc.closest_line(ref["quote"])
    raise ModelError(f"the quote is not in {_name(doc)}" + (f" within lines {within[0]}-{within[1]}" if within else "")
                     + (f"; the closest line is {near[0]}: {near[1][:80]!r}" if near else ""))


def _name(doc):
    return os.path.basename(doc.path) if doc.path else doc.iri


def _pair(value, what):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return value
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        return [value, value]
    raise ModelError(f"{what}: [start, end], or one value")


def _range(value, what):
    a, b = _pair(value, what)
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (a, b)):
        raise ModelError(f"{what}: whole numbers")
    if b < a:
        raise ModelError(f"{what}: the end comes before the start")
    return a, b


def _seconds(value):
    """Seconds, from a number or from h:mm:ss, m:ss or s, with a fraction allowed."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ModelError("time: seconds, or m:ss, or h:mm:ss")
    if isinstance(value, (int, float)):
        if value < 0:
            raise ModelError("time: seconds from the start of the recording, 0 or more")
        return float(value)
    m = re.fullmatch(r"(?:(?:(\d+):)?(\d+):)?(\d+(?:\.\d+)?)", value.strip())
    if not m:
        raise ModelError(f"time: {value!r} is not seconds, m:ss or h:mm:ss")
    hours, minutes, seconds = m.groups()
    if (minutes is not None and float(seconds) >= 60) or (hours is not None and int(minutes) >= 60):
        raise ModelError(f"time: {value!r}: minutes and seconds go up to 59")
    return int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds)


def _number(value):
    """A number of seconds as Media Fragments writes one: no trailing zeros."""
    return str(int(value)) if float(value).is_integer() else f"{value:.3f}".rstrip("0").rstrip(".")
