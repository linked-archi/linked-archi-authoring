"""Boxes, routes and the layout checks run before anything is written.

Coordinates are absolute, nested boxes too, in whole pixels. A route is the whole polyline
of a line: its first point on the source box's border, its last on the target's, the bends
between them; every segment is horizontal or vertical.
"""
import math

from .findings import Finding

# How la-gram fits an element's name in its box, in its own font: 11px, 0.55em a character by
# its estimate, lines 13px apart, beside the type's badge (20px, 4px from the edges) in the
# top right corner. It gives the name as many lines as the box holds, at least three, and cuts
# the rest, the last line ending in "…".
FONT_PX, LINE_PX, PAD, BADGE, LEAST_LINES = 11, 13, 4, 20, 3
ELLIPSIS = "…"
# la-gram opens a view at (0, 0) and zooms to fit only when asked: a drawing that starts
# further out than this is off-screen in a small window.
FAR = 400


def name_lines(name, w, h):
    """The lines la-gram shows of `name` in a box `w` by `h`, and how many it would need for all of it."""
    per = max(3, math.floor(max(w - BADGE - 2 * PAD, w * 0.5) / (FONT_PX * 0.55)))
    lines, cur = [], ""
    for word in name.split():
        while len(word) > per:  # a word longer than a line is broken
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:per])
            word = word[per:]
        if cur and len(cur) + 1 + len(word) > per:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    if cur:
        lines.append(cur)
    held = max(LEAST_LINES, math.floor((h - 2 * PAD) / LINE_PX))
    if len(lines) <= held:
        return lines, len(lines)
    last = lines[held - 1]
    while last and len(last) + len(ELLIPSIS) > per:
        last = last[:-1]
    return lines[:held - 1] + [last.rstrip() + ELLIPSIS], len(lines)


def box(n):
    return n["x"], n["y"], n["x"] + n["w"], n["y"] + n["h"]


def route(s, t, points=None, bends=None):
    """The route a spec gives a line from box `s` to box `t`: whole, as `points`, or as `bends`, its
    corners, the ends put on the boxes. None when it gives neither: `routes` routes the line."""
    if points:
        return [tuple(int(v) for v in p) for p in points]
    if bends:
        bends = [tuple(int(v) for v in p) for p in bends]
        return [attach(s, bends[0])] + bends + [attach(t, bends[-1])]
    return None


def runs_through(p, q, b):
    """Whether the horizontal or vertical stretch p–q runs through box `b`, or along its border."""
    x0, y0, x1, y1 = b
    sx0, sx1 = sorted((p[0], q[0]))
    sy0, sy1 = sorted((p[1], q[1]))
    return (sx0 == sx1 and x0 <= sx0 <= x1 and sy0 < y1 and y0 < sy1) or \
           (sy0 == sy1 and y0 <= sy0 <= y1 and sx0 < x1 and x0 < sx1)


def attach(b, toward):
    """The point on box `b`'s border level with `toward`, which must face one of its sides."""
    x0, y0, x1, y1 = b
    px, py = toward
    if x0 <= px <= x1 and not (y0 <= py <= y1):
        return (px, y0 if py < y0 else y1)
    if y0 <= py <= y1 and not (x0 <= px <= x1):
        return (x0 if px < x0 else x1, py)
    raise ValueError(f"bend {list(toward)} is not level with box {list(b)}")


def auto_route(s, t):
    """A straight line where the boxes overlap in y or in x, else a Z through the middle between them."""
    sx0, sy0, sx1, sy1 = s
    tx0, ty0, tx1, ty1 = t
    oy0, oy1 = max(sy0, ty0), min(sy1, ty1)
    if oy0 < oy1:
        y = (oy0 + oy1) // 2
        if tx0 >= sx1:
            return [(sx1, y), (tx0, y)]
        if sx0 >= tx1:
            return [(sx0, y), (tx1, y)]
    ox0, ox1 = max(sx0, tx0), min(sx1, tx1)
    if ox0 < ox1:
        x = (ox0 + ox1) // 2
        if ty0 >= sy1:
            return [(x, sy1), (x, ty0)]
        if sy0 >= ty1:
            return [(x, sy0), (x, ty1)]
    scy, tcy, scx, tcx = (sy0 + sy1) // 2, (ty0 + ty1) // 2, (sx0 + sx1) // 2, (tx0 + tx1) // 2
    if tx0 >= sx1:
        mx = (sx1 + tx0) // 2
        return [(sx1, scy), (mx, scy), (mx, tcy), (tx0, tcy)]
    if sx0 >= tx1:
        mx = (tx1 + sx0) // 2
        return [(sx0, scy), (mx, scy), (mx, tcy), (tx1, tcy)]
    if ty0 >= sy1:
        my = (sy1 + ty0) // 2
        return [(scx, sy1), (scx, my), (tcx, my), (tcx, ty0)]
    if sy0 >= ty1:
        my = (ty1 + sy0) // 2
        return [(scx, sy0), (scx, my), (tcx, my), (tcx, ty1)]
    raise ValueError("the boxes overlap; give points or bends")


def on_border(p, b):
    x0, y0, x1, y1 = b
    return (p[0] in (x0, x1) and y0 <= p[1] <= y1) or (p[1] in (y0, y1) and x0 <= p[0] <= x1)


def check_geometry(nodes, links, problems, warnings, faults=None):
    """Add what is wrong with the drawing to `problems` and `warnings`; return the number of crossings.

    `nodes` maps a box key to {x, y, w, h, parent, label_}, `label_` being the name it shows;
    each link has `from`, `to`, `route`, and `n`, its number in the spec. Crossings are counted,
    not refused. Overlaps are refused: two boxes on each other, a line through a third box, two
    lines on one stretch, a diagonal segment. A name la-gram would cut short, and a drawing far
    from where la-gram opens a view, are warned of. `faults`, when given, gathers the keys of
    the boxes and the numbers of the lines at fault in its `boxes` and `links`, for the preview
    to draw in red. Each problem and warning names the boxes and lines it is about.
    """
    faults = faults if faults is not None else {"boxes": set(), "links": set()}
    for k, n in nodes.items():
        if n.get("label_") and n["w"] > 0 and n["h"] > 0:
            shown, needed = name_lines(n["label_"], n["w"], n["h"])
            if needed > len(shown):
                warnings.append(Finding(f"box {k}: {n['label_']!r} needs {needed} lines in a {n['w']}×{n['h']} box, "
                                        f"which holds {len(shown)}; la-gram cuts it with {ELLIPSIS}: make the box "
                                        "wider or taller", [f"box {k}"]))
    xs = [n["x"] for n in nodes.values()] + [p[0] for lk in links for p in lk.get("route") or ()]
    ys = [n["y"] for n in nodes.values()] + [p[1] for lk in links for p in lk.get("route") or ()]
    if xs and (min(xs) > FAR or min(ys) > FAR):
        warnings.append(f"the drawing starts at ({min(xs)}, {min(ys)}); la-gram opens a view at (0, 0), so in a "
                        "small window it looks empty until zoomed to fit: move the drawing up and to the left")

    def ancestors(k):
        out, p = [], nodes[k].get("parent")
        while p:
            out.append(p)
            p = nodes[p].get("parent")
        return out

    for k, n in nodes.items():
        p = n.get("parent")
        if p:
            px0, py0, px1, py1 = box(nodes[p])
            x0, y0, x1, y1 = box(n)
            if not (px0 < x0 and py0 < y0 and x1 < px1 and y1 < py1):
                problems.append(Finding(f"box {k} is not strictly inside its parent {p}", [f"box {k}"]))
                faults["boxes"].add(k)
            elif y0 - py0 < 30:
                warnings.append(Finding(f"box {k} starts {y0 - py0}px below {p}'s top edge; the parent's name needs "
                                        "about 30px", [f"box {k}"]))
    keys = list(nodes)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if a in ancestors(b) or b in ancestors(a):
                continue
            ax0, ay0, ax1, ay1 = box(nodes[a])
            bx0, by0, bx1, by1 = box(nodes[b])
            if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                problems.append(Finding(f"boxes overlap: {a} / {b}", [f"box {a}", f"box {b}"]))
                faults["boxes"].update((a, b))

    segs, ends = [], {}
    for idx, lk in enumerate(links):
        s, t, pts, number = lk["from"], lk["to"], lk["route"], lk.get("n", idx + 1)
        name = f"link {number} ({s} → {t})"

        def fault(text):
            problems.append(Finding(f"{name}: {text}", [f"link {number}"]))
            faults["links"].add(number)

        if len(pts) < 2:
            fault("a route needs at least two points")
            continue
        if not on_border(pts[0], box(nodes[s])):
            fault(f"start {list(pts[0])} is not on {s}'s border")
        if not on_border(pts[-1], box(nodes[t])):
            fault(f"end {list(pts[-1])} is not on {t}'s border")
        for key, p in ((s, pts[0]), (t, pts[-1])):
            if (key, p) in ends:
                warnings.append(Finding(f"{name} and {ends[(key, p)][0]} meet {key} at the same point {list(p)}",
                                        [f"link {number}", f"link {ends[(key, p)][1]}"]))
            ends[(key, p)] = (name, number)
        allowed = {s, t, *ancestors(s), *ancestors(t)}
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x0 != x1 and y0 != y1:
                fault(f"diagonal segment {[x0, y0]}–{[x1, y1]}; add a bend")
            segs.append((name, number, (x0, y0), (x1, y1)))
            for k, n in nodes.items():
                if k not in allowed and runs_through((x0, y0), (x1, y1), box(n)):
                    fault(f"segment {[x0, y0]}–{[x1, y1]} runs through or along box {k}")
    crossings = 0
    for i, (n1, k1, a0, a1) in enumerate(segs):
        for n2, k2, b0, b1 in segs[i + 1:]:
            if k1 == k2:
                continue
            if a0[0] == a1[0] == b0[0] == b1[0] and \
               max(min(a0[1], a1[1]), min(b0[1], b1[1])) < min(max(a0[1], a1[1]), max(b0[1], b1[1])):
                problems.append(Finding(f"{n1} and {n2} overlap on the vertical line x={a0[0]}",
                                        [f"link {k1}", f"link {k2}"]))
                faults["links"].update((k1, k2))
            if a0[1] == a1[1] == b0[1] == b1[1] and \
               max(min(a0[0], a1[0]), min(b0[0], b1[0])) < min(max(a0[0], a1[0]), max(b0[0], b1[0])):
                problems.append(Finding(f"{n1} and {n2} overlap on the horizontal line y={a0[1]}",
                                        [f"link {k1}", f"link {k2}"]))
                faults["links"].update((k1, k2))
            for v0, v1, h0, h1 in ((a0, a1, b0, b1), (b0, b1, a0, a1)):
                if v0[0] == v1[0] and h0[1] == h1[1] and min(h0[0], h1[0]) < v0[0] < max(h0[0], h1[0]) \
                        and min(v0[1], v1[1]) < h0[1] < max(v0[1], v1[1]):
                    crossings += 1
    return crossings
