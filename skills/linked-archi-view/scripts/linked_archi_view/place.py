"""Where the boxes a spec gives no x and y go, and how large a box given no w or h is.

A metamodel's diagrams keep its elements in bands, top first (arch:diagramGroupOrder): for
ArchiMate, motivation, strategy, business, application, technology, implementation and migration.
assets/element-types.json gives each element type its band, built from the ontologies by `make
forms`; a class the model declares itself is in its superclass's band. A box of no band, such as
ArchiMate 4's behaviour, which belongs to no one domain, goes in the band most of the boxes it is
related to are in, by a line of the spec or a relationship of the model; else in a row below them.

A box with neither x nor y is placed. The boxes placed at the top go below those the spec places
itself, and inside a box, under its name and below the boxes the spec places in it. A band is a
row, or several of about the same length when it has more than six boxes. In a row the boxes are
ordered as a layered drawing orders them, by where the boxes they are linked to are in the rows
above and then below, and each is put above or below those as nearly as its row leaves room for.

A box given no w or h is as large as the boxes in it need, and at least la-gram's 120 × 55; a box
placed with nothing in it is as wide as its name needs, from 120 to 240, and then taller.
"""
import json
import math
import os
from collections import Counter

from .geometry import LINE_PX, PAD, name_lines

TABLE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "element-types.json")
DEFAULT_W, DEFAULT_H = 120, 55  # la-gram's
LEFT, TOP = 40, 40  # where a drawing starts: la-gram opens a view at (0, 0)
COL_GAP, ROW_GAP = 80, 80  # room between boxes for a line or a few
INSET_SIDE, INSET_TOP, INSET_BOTTOM = 40, 40, 20  # a box's boxes from its sides, from its top (its name), from its bottom
WRAP = 6  # boxes in a row at most
WIDTHS = (120, 140, 160, 180, 200, 240)
TRACK = 10  # lines between two rows are kept this far apart, and a row gap grows to hold them
SWEEPS = 4


class Bands:
    """The bands of the first metamodel the model conforms to that has them, and each type's."""

    def __init__(self, model, path=TABLE_PATH):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.metamodel = next((m for m in model.metamodels if data["metamodels"].get(m, {}).get("bands")), None)
        entry = data["metamodels"].get(self.metamodel) or {}
        self.label = entry.get("label")
        self.names = [name for _, name in entry.get("bands", [])]
        self.types = data["types"]
        self.supers = {}
        for r in model.select("SELECT ?c ?s WHERE { ?c rdfs:subClassOf ?s FILTER(isIRI(?c) && isIRI(?s)) }"):
            self.supers.setdefault(r["c"], []).append(r["s"])

    def of(self, types):
        """The band of an element of these classes: a class's own, else its nearest superclass's in the model."""
        seen, todo = set(types), sorted(types)
        while todo:
            t = todo.pop(0)
            band = self.types.get(t, {}).get("bands", {}).get(self.metamodel)
            if band is not None:
                return band
            for s in sorted(self.supers.get(t, ())):
                if s not in seen:
                    seen.add(s)
                    todo.append(s)
        return None

    def name(self, band):
        return self.names[band] if band is not None and band < len(self.names) else None


def fit(name, w=None, h=None):
    """The size of a box with nothing in it that shows its whole name: the narrowest that does, then taller."""
    hh = h if h is not None else DEFAULT_H
    widths = (w,) if w is not None else WIDTHS
    if not name:
        return widths[0], hh
    for ww in widths:
        shown, needed = name_lines(name, ww, hh)
        if needed <= len(shown):
            return ww, hh
    ww = widths[-1]
    if h is None:
        hh = max(hh, name_lines(name, ww, hh)[1] * LINE_PX + 2 * PAD)
    return ww, hh


def place(model, nodes, pairs, problem):
    """Place each box with neither x nor y, and size each box with no w or h; returns the report's lines on it.

    `nodes` maps a box key to its spec: x, y, w and h (None where not given), `parent`, `iri` (the
    element it shows) and `label_` (its name). `pairs` are the (from, to) keys of the spec's lines.
    `problem(text, box)` takes what keeps a box from being placed as asked. Each placed box gets
    `placed_` and `band_`, its band's name.
    """
    kids = {None: [], **{k: [] for k in nodes}}
    for k, n in nodes.items():
        kids[n.get("parent")].append(k)
    placed = set()
    todo = list(kids[None])
    while todo:  # top down, for a box with x and y in a placed box is placed with it
        k = todo.pop(0)
        n, p = nodes[k], nodes[k].get("parent")
        if n.get("x") is None and n.get("y") is None:
            placed.add(k)
        elif p in placed:
            problem(f"box {k} has x and y, and the box it is in, {p}, has none: give {p} x and y too, or leave "
                    f"out {k}'s", k)
            placed.add(k)
        todo += kids[k]

    bands = Bands(model)
    band = _bands(model, nodes, pairs, bands)
    for k in placed:
        nodes[k]["placed_"], nodes[k]["band_"] = True, bands.name(band[k])
    offsets, origin = {}, {}  # a box (None: the view) -> where the boxes placed in it go, from its corner

    def visit(c):  # the boxes inside first: a box is sized by them
        for k in kids[c]:
            visit(k)
        units = [k for k in kids[c] if k in placed]
        if units:
            offsets[c] = _arrange(units, nodes, kids, pairs, band, len(bands.names))
        if c is not None:
            _size(c, nodes, kids[c], placed, offsets.get(c), origin, problem)

    visit(None)
    fixed = [nodes[k] for k in kids[None] if k not in placed]
    if fixed:  # below what the spec places itself
        start = (min(n["x"] for n in fixed), max(n["y"] + n["h"] for n in fixed) + ROW_GAP)
    else:
        start = (LEFT, TOP)

    def position(c, x, y):
        for k, (dx, dy) in (offsets.get(c) or ({}, None))[0].items():
            nodes[k]["x"], nodes[k]["y"] = x + dx, y + dy
        for k in kids[c]:
            ox, oy = origin.get(k, (0, 0))
            position(k, nodes[k]["x"] + ox, nodes[k]["y"] + oy)

    position(None, *start)
    if not placed:
        return None
    rows = {}
    for k in nodes:
        if k in placed:
            rows.setdefault(nodes[k]["band_"], []).append(k)
    head = f"placed: {len(placed)} box{'es' if len(placed) > 1 else ''}, "
    if not bands.label:
        return [head + f"in rows of up to {WRAP}: the model's metamodels give no bands"]
    return [head + f"in rows by the bands of {bands.label}:"] + \
        [f"  {name}: {', '.join(rows[name])}" for name in bands.names if name in rows] + \
        ([f"  of no band: {', '.join(rows[None])}"] if None in rows else [])


def _bands(model, nodes, pairs, bands):
    """Each box's band: its element's, else the one most of the boxes it is related to are in, if any."""
    iris = {k: n["iri"] for k, n in nodes.items() if n.get("iri")}
    types, related = {}, set(pairs)
    if iris:
        values = " ".join(f"<{e}>" for e in sorted(set(iris.values())))
        for r in model.select(f"SELECT ?e ?t WHERE {{ VALUES ?e {{ {values} }} ?e a ?t }}"):
            types.setdefault(r["e"], set()).add(r["t"])
        box_of = {}
        for k, e in iris.items():
            box_of.setdefault(e, []).append(k)
        for r in model.select(f"""SELECT ?s ?t WHERE {{ VALUES ?s {{ {values} }} VALUES ?t {{ {values} }}
                ?r arch:source ?s ; arch:target ?t }}"""):
            related |= {(a, b) for a in box_of[r["s"]] for b in box_of[r["t"]]}
    band = {k: bands.of(types.get(iris.get(k), ())) for k in nodes}
    near = {k: set() for k in nodes}
    for a, b in related:
        if a != b:
            near[a].add(b)
            near[b].add(a)
    while True:  # in rounds, each from the bands the round before settled
        votes = {}
        for k in nodes:
            if band[k] is None:
                count = Counter(band[o] for o in near[k] if band[o] is not None)
                if count:
                    votes[k] = min(count, key=lambda b: (-count[b], b))  # a tie: the higher band
        if not votes:
            return band
        band.update(votes)


def _arrange(units, nodes, kids, pairs, band, other):
    """Rows of boxes side by side: their places from the corner of the space they take, and its size."""
    unit_of = {}
    for u in units:
        todo = [u]
        while todo:
            k = todo.pop()
            unit_of[k] = u
            todo += kids[k]
    links = [(unit_of[a], unit_of[b]) for a, b in pairs
             if a in unit_of and b in unit_of and unit_of[a] != unit_of[b]]
    nb = {u: [] for u in units}
    for a, b in links:
        nb[a].append(b)
        nb[b].append(a)
    by_band = {}
    for u in units:
        by_band.setdefault(other if band[u] is None else band[u], []).append(u)
    rows = []
    for b in sorted(by_band):
        us = by_band[b]
        per = math.ceil(len(us) / math.ceil(len(us) / WRAP))
        rows += [us[i:i + per] for i in range(0, len(us), per)]

    def reorder(row, others):
        # A box's place in its row stands for its x, as the rows are drawn from the left.
        pos = {u: i for r in others for i, u in enumerate(r)}
        keyed = []
        for i, u in enumerate(row):
            seen = [pos[o] for o in nb[u] if o in pos]
            keyed.append((sum(seen) / len(seen) if seen else i, i, u))
        return [u for _, _, u in sorted(keyed)]

    for _ in range(SWEEPS):
        for r in range(1, len(rows)):
            rows[r] = reorder(rows[r], rows[:r])
        for r in range(len(rows) - 2, -1, -1):
            rows[r] = reorder(rows[r], rows[r + 1:])
    row_of = {u: r for r, row in enumerate(rows) for u in row}
    xs, ys, y = {}, {}, 0
    for r, row in enumerate(rows):
        cursor = 0
        for u in row:
            above = [o for o in nb[u] if row_of[o] < r]
            x = cursor
            if above:
                centre = sum(xs[o] + nodes[o]["w"] / 2 for o in above) / len(above)
                x = max(cursor, int(round((centre - nodes[u]["w"] / 2) / TRACK)) * TRACK)
            xs[u], ys[u] = x, y
            cursor = x + nodes[u]["w"] + COL_GAP
        y += max(nodes[u]["h"] for u in row)
        if r + 1 < len(rows):
            passing = sum(1 for a, b in links if min(row_of[a], row_of[b]) <= r < max(row_of[a], row_of[b]))
            y += max(ROW_GAP, TRACK * (passing + 2))
    return {u: (xs[u], ys[u]) for u in units}, (max(xs[u] + nodes[u]["w"] for u in units), y)


def _size(c, nodes, inner, placed, arranged, origin, problem):
    """A box's w and h where the spec gives none, and where the boxes placed in it go."""
    n = nodes[c]
    w, h = n.get("w"), n.get("h")
    if not inner:
        fw, fh = fit(n.get("label_"), w, h) if c in placed else (w or DEFAULT_W, h or DEFAULT_H)
        n["w"], n["h"] = w if w is not None else fw, h if h is not None else fh
        return
    block_w, block_h = arranged[1] if arranged else (0, 0)
    if c in placed:  # then so is every box in it
        origin[c] = (INSET_SIDE, INSET_TOP)
        need_w, need_h = block_w + 2 * INSET_SIDE, block_h + INSET_TOP + INSET_BOTTOM
    else:
        # The spec's own boxes in it stay where it puts them, and the placed ones go below them.
        fixed = [nodes[k] for k in inner if k not in placed]
        bottom = max((m["y"] + m["h"] for m in fixed), default=None)
        origin[c] = (INSET_SIDE, bottom - n["y"] + ROW_GAP if bottom is not None else INSET_TOP)
        need_w = max([m["x"] + m["w"] - n["x"] + INSET_SIDE for m in fixed]
                     + ([origin[c][0] + block_w + INSET_SIDE] if arranged else []))
        need_h = max([m["y"] + m["h"] - n["y"] + INSET_BOTTOM for m in fixed]
                     + ([origin[c][1] + block_h + INSET_BOTTOM] if arranged else []))
    n["w"] = w if w is not None else max(DEFAULT_W, need_w)
    n["h"] = h if h is not None else max(DEFAULT_H, need_h)
    if arranged and (n["w"] < need_w or n["h"] < need_h):
        problem(f"box {c} is {n['w']}×{n['h']}, and the boxes placed in it need {need_w}×{need_h}: give it no w "
                "and h, or larger ones", c)
