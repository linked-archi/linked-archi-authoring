"""Problems and warnings with the entries of the spec they are about, for the text report and the JSON one.

A finding is a line of the text report: a `str`, so that a report joins it and a test reads it as
text. It also knows the entries of the spec it is about — `element 2`, `relationship 1`,
`box web-shop`, `link 3`, `view` — or none, when it is about the whole spec, and what found it.
What la-gram-git lists it keeps line by line, each line with its entries: la-gram-git names the
concept at fault by its IRI, or by its name when it has one, and `Concepts` finds the entry that
added that concept, or else the relationships added to or from it, or else what draws it.
"""
import re

from .names import key
from .rdf import local

CHECK = "la-gram-git check"


class Finding(str):
    def __new__(cls, text, entries=(), by=None, lines=()):
        f = super().__new__(cls, text)
        f.by = by
        f.lines = list(lines)  # [(a line as la-gram-git printed it, its entries)]
        f.entries = list(dict.fromkeys([e for e in entries if e] + [e for _, es in f.lines for e in es]))
        return f


def at(where, text):
    """A finding about the entry `where` names, such as "element 2 (Order)": the line starts with it."""
    return Finding(f"{where}: {text}", [entry(where)])


def entry(where):
    """The entry a report names, "element 2", from how it names it: "element 2 (Order)"."""
    return str(where).split(" (")[0]


_LINE = re.compile(r"^(?:(?P<severity>violation|warning|info): )?(?P<focus>.+?)(?: \((?P<type>[^()]+)\))? · "
                   r"(?P<message>.+?)(?: \((?P<shape>[A-Za-z][A-Za-z0-9+.-]*:[^\s()]+)\))?$")
_IRI = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:\S+$")


def parse(line):
    """A line la-gram-git prints for a concept, `[severity: ]FOCUS (Type) · message (shape)`, as a dict;
    None for a line of another form."""
    m = _LINE.match(str(line).strip())
    return m.groupdict() if m else None


class Concepts:
    """What a change adds and draws, by entry: to find the entry a line of la-gram-git is about.

    `iris` are the IRIs the entry adds; `names` the names of what it adds; `ends` the elements a
    relationship it adds joins, with its `predicate` and `type`; `shows` and `shown_names` what
    it draws without adding: the element a box shows, the relationship a line draws.
    """

    def __init__(self, contents):
        self.contents, self.items = contents, []

    def add(self, entry, iris=(), names=(), type_label=None, ends=(), predicate=None, type_=None, shows=(),
            shown_names=()):
        self.items.append({"entry": entry, "iris": [i for i in iris if i], "names": [n for n in names if n],
                           "type_label": type_label, "ends": [e for e in ends if e], "predicate": predicate,
                           "type": type_, "shows": [s for s in shows if s], "shown_names": [n for n in shown_names if n]})

    def entries_of(self, line):
        """The entries a line of la-gram-git is about, most likely first; none when it names nothing of the change."""
        found = parse(line)
        if not found:
            return []
        focus, message, is_iri = found["focus"], found["message"], bool(_IRI.match(found["focus"]))
        # What the change adds, by its IRI or name; two of one name told apart by their type.
        own = [x for x in self.items if focus in x["iris"]]
        if not own and not is_iri:
            own = [x for x in self.items if focus in x["names"]]
            typed = [x for x in own if x["type_label"] == found["type"]]
            own = typed or own
        if own:
            return [x["entry"] for x in own]
        # A relationship the change adds to or from it: the one the message names, by its predicate
        # ("Assigned To: …") or its type.
        ends = {focus} if is_iri else ({e["iri"] for e in self.contents.named(focus)}
                                       | {i for x in self.items if focus in x["names"] for i in x["iris"]})
        touching = [x for x in self.items if ends & set(x["ends"])]
        head, words = key(message.split(":")[0]), key(message)
        named = ([x for x in touching if x["predicate"] and key(local(x["predicate"])) == head]
                 or [x for x in touching if x["type"] and key(local(x["type"])) in words])
        if named:
            return [x["entry"] for x in named]
        # Every relationship the change adds to or from it: a drawing makes no element invalid, what is
        # added to it can. Else what draws it, such as a box that shows an element with a new finding.
        shown = [x for x in self.items if focus in x["shows"] or (not is_iri and focus in x["shown_names"])]
        return [x["entry"] for x in touching or shown]


def as_json(items, by):
    """Findings as the JSON report lists them: la-gram-git's lines one by one, each with its entries."""
    out = []
    for f in items:
        lines = getattr(f, "lines", None)
        if lines:
            for line, entries in lines:
                p = parse(line) or {}
                out.append({"entries": entries, "message": line, "by": CHECK, "severity": p.get("severity"),
                            "focus": p.get("focus"), "type": p.get("type"), "shape": p.get("shape")})
        else:
            out.append({"entries": getattr(f, "entries", []), "message": str(f), "by": getattr(f, "by", None) or by})
    return out
