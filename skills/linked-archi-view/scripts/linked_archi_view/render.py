"""A preview of a diagram drawn from the RDF alone: SVG, and PNG through headless Chrome or Chromium.

Boxes at their stored bounds, lines along their stored routes, coloured by element and
relationship type. It shows what the file says, not what la-gram shows: no notation, plain
boxes. A line with no route is drawn straight between its boxes' centres, as la-gram
draws it before anyone routes it.
"""
import html
import os
import re
import shutil
import subprocess

from .rdf import RDF, local

FILL = {
    "ApplicationComponent": "#b5e8ff", "ApplicationInterface": "#b5e8ff", "ApplicationCollaboration": "#b5e8ff",
    "ApplicationFunction": "#b5e8ff", "ApplicationProcess": "#b5e8ff", "ApplicationService": "#b5e8ff",
    "ApplicationEvent": "#b5e8ff", "ApplicationInteraction": "#b5e8ff",
    "Function": "#d6f3ff", "Process": "#d6f3ff", "Event": "#d6f3ff", "Service": "#d6f3ff", "Interaction": "#d6f3ff",
    "DataObject": "#ffffff", "BusinessObject": "#ffffff", "Artifact": "#ffffff", "Representation": "#ffffff",
    "Contract": "#ffffff", "Material": "#ffffff",
    "BusinessActor": "#ffffb5", "BusinessRole": "#ffffb5", "BusinessCollaboration": "#ffffb5", "Role": "#ffffb5",
    "Actor": "#ffffb5", "Collaboration": "#ffffb5", "BusinessInterface": "#ffffb5",
    "Node": "#c9e7b7", "Device": "#c9e7b7", "SystemSoftware": "#c9e7b7", "TechnologyInterface": "#c9e7b7",
    "CommunicationNetwork": "#c9e7b7", "Path": "#c9e7b7", "Equipment": "#c9e7b7", "Facility": "#c9e7b7",
    "Capability": "#f5deaa", "ValueStream": "#f5deaa", "Resource": "#f5deaa", "CourseOfAction": "#f5deaa",
    "Stakeholder": "#ccccff", "Driver": "#ccccff", "Assessment": "#ccccff", "Goal": "#ccccff", "Outcome": "#ccccff",
    "Principle": "#ccccff", "Requirement": "#ccccff", "Meaning": "#ccccff", "Value": "#ccccff",
    "WorkPackage": "#ffe0e0", "Deliverable": "#ffe0e0", "Plateau": "#e0ffe0",
    "Grouping": "#ffffff", "Location": "#fbe9d0", "Product": "#ffffb5",
}
EDGE = {  # relationship class's local name -> (stroke, dash, start marker, end marker)
    "Flow": ("#c0392b", "6,3", None, "tri"),
    "Triggering": ("#333333", None, None, "tri"),
    "Serving": ("#8e44ad", None, None, "open"),
    "ReadAccess": ("#1e8449", "2,2", "open", None),
    "WriteAccess": ("#1e8449", "2,2", None, "open"),
    "ReadWriteAccess": ("#1e8449", "2,2", "open", "open"),
    "Access": ("#1e8449", "2,2", None, None),
    "Assignment": ("#333333", None, "dot", "tri"),
    "Realization": ("#333333", "5,3", None, "hollow"),
    "Specialization": ("#333333", None, None, "hollow"),
    "Composition": ("#333333", None, "diamond", None),
    "Aggregation": ("#333333", None, "hollowdiamond", None),
    "Association": ("#888888", None, None, None),
    "DirectedAssociation": ("#888888", None, None, "open"),
    "Influence": ("#333333", "5,3", None, "open"),
}
MARKERS = {  # kind -> (viewBox, refX, refY, markerWidth, markerHeight, shape with {c} for the colour)
    "tri": ("0 0 10 10", 10, 5, 8, 8, '<path d="M0,0 L10,5 L0,10 z" fill="{c}"/>'),
    "open": ("0 0 10 10", 10, 5, 8, 8, '<path d="M0,0 L10,5 L0,10" fill="none" stroke="{c}" stroke-width="1.5"/>'),
    "hollow": ("0 0 10 10", 10, 5, 9, 9, '<path d="M0,0 L10,5 L0,10 z" fill="white" stroke="{c}"/>'),
    "dot": ("0 0 10 10", 5, 5, 6, 6, '<circle cx="5" cy="5" r="4" fill="{c}"/>'),
    "diamond": ("0 0 12 8", 0, 4, 12, 8, '<path d="M0,4 L6,0 L12,4 L6,8 z" fill="{c}"/>'),
    "hollowdiamond": ("0 0 12 8", 0, 4, 12, 8, '<path d="M0,4 L6,0 L12,4 L6,8 z" fill="white" stroke="{c}"/>'),
}
CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)


def chrome():
    """A headless-capable Chrome or Chromium: $CHROME, PATH, then the usual macOS places."""
    env = os.environ.get("CHROME")
    if env and os.path.exists(env):
        return env
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return next((p for p in CHROME_PATHS if os.path.exists(p)), None)


def _marker(kind, colour, used):
    mid = f"{kind}-{colour.lstrip('#')}"
    if mid not in used:
        vb, rx, ry, mw, mh, shape = MARKERS[kind]
        used[mid] = (f'<marker id="{mid}" viewBox="{vb}" refX="{rx}" refY="{ry}" markerWidth="{mw}" '
                     f'markerHeight="{mh}" orient="auto-start-reverse">{shape.format(c=colour)}</marker>')
    return f"url(#{mid})"


def _wrap(text, width_px, char_px=6.3):
    per = max(4, int(width_px // char_px))
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > per:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines or [""]


def view_geometry(model, store, view_iri):
    """The boxes and lines of a view, read from `store`."""
    nodes = model.select(f"""SELECT ?n ?e ?x ?y ?w ?h ?parent ?label ?type WHERE {{
        ?n a av:ArchNode ; av:view <{view_iri}> ; av:archElement ?e ;
           av:bounds-x ?x ; av:bounds-y ?y ; av:bounds-w ?w ; av:bounds-h ?h .
        OPTIONAL {{ ?n av:inNode ?parent }}
        OPTIONAL {{ ?e skos:prefLabel ?label }}
        OPTIONAL {{ ?e a ?type FILTER(!STRSTARTS(STR(?type), STR(arch:))) }} }}""", store=store)
    seen, unique = set(), []
    for n in nodes:  # one row per box, whatever its labels and types
        if n["n"] not in seen:
            seen.add(n["n"])
            unique.append(n)
    links = model.select(f"""SELECT DISTINCT ?l ?r ?type ?head ?sn ?tn WHERE {{
        ?l a av:Link ; av:view <{view_iri}> ; av:archRelationship ?r .
        OPTIONAL {{ ?l av:points ?head }} OPTIONAL {{ ?l av:source ?sn }} OPTIONAL {{ ?l av:target ?tn }}
        OPTIONAL {{ ?r a ?type FILTER(!STRSTARTS(STR(?type), STR(arch:))) }} }}""", store=store)
    seen, out = set(), []
    for lk in links:
        if lk["l"] in seen:
            continue
        seen.add(lk["l"])
        lk["points"] = _points(model, store, lk["head"]) if lk["head"] else []
        out.append(lk)
    return unique, out


def _points(model, store, head):
    rows = model.select(f"""SELECT ?c ?next ?x ?y WHERE {{ <{head}> rdf:rest* ?c .
        ?c rdf:first ?p ; rdf:rest ?next . ?p av:point-x ?x ; av:point-y ?y }}""", store=store)
    by_cell = {r["c"]: r for r in rows}
    points, cell, seen = [], head, set()
    while cell and cell != RDF + "nil" and cell in by_cell and cell not in seen:
        seen.add(cell)
        points.append((float(by_cell[cell]["x"]), float(by_cell[cell]["y"])))
        cell = by_cell[cell]["next"]
    return points


def render_view(model, store, view_iri, svg_path, png=True, title=None):
    """Write the view as SVG, and PNG when a browser is found; returns (svg path, png path or None)."""
    nodes, links = view_geometry(model, store, view_iri)
    by_iri = {n["n"]: n for n in nodes}
    for lk in links:
        if not lk["points"] and lk.get("sn") in by_iri and lk.get("tn") in by_iri:
            s, t = by_iri[lk["sn"]], by_iri[lk["tn"]]
            lk["points"] = [(float(s["x"]) + float(s["w"]) / 2, float(s["y"]) + float(s["h"]) / 2),
                            (float(t["x"]) + float(t["w"]) / 2, float(t["y"]) + float(t["h"]) / 2)]
    xs, ys = [], []
    for n in nodes:
        x, y, w, h = (float(n[k]) for k in "xywh")
        xs += [x, x + w]
        ys += [y, y + h]
    for lk in links:
        for x, y in lk["points"]:
            xs.append(x)
            ys.append(y)
    if not xs:
        xs, ys = [0, 400], [0, 200]
    x0, y0, x1, y1 = min(xs) - 30, min(ys) - 50, max(xs) + 30, max(ys) + 30
    width, height = int(x1 - x0), int(y1 - y0)

    def depth(n):
        d, p = 0, n.get("parent")
        while p and p in by_iri and d < 50:
            d, p = d + 1, by_iri[p].get("parent")
        return d

    used = {}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="{x0} {y0} {width} {height}" font-family="Helvetica, Arial, sans-serif" font-size="11">',
           f'<rect x="{x0}" y="{y0}" width="{width}" height="{height}" fill="white"/>', "<!--DEFS-->"]
    if title:
        out.append(f'<text x="{x0 + 10}" y="{y0 + 22}" font-size="14" font-weight="bold">{html.escape(title)}</text>')
    for n in sorted(nodes, key=depth):
        x, y, w, h = (float(n[k]) for k in "xywh")
        kind = local(n["type"]) if n.get("type") else "?"
        fill = FILL.get(kind, "#eeeeee")
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="#1f6f9f"/>')
        for k, line in enumerate(_wrap(n.get("label") or local(n["e"]), w - 10)[:3]):
            out.append(f'<text x="{x + 5}" y="{y + 14 + 13 * k}" font-weight="bold">{html.escape(line)}</text>')
        out.append(f'<text x="{x + w - 4}" y="{y + h - 4}" text-anchor="end" fill="#777" font-size="8">'
                   f'{html.escape(kind)}</text>')
    for lk in links:
        if len(lk["points"]) < 2:
            continue
        kind = local(lk["type"]) if lk.get("type") else ""
        stroke, dash, start, end = EDGE.get(kind, ("#555555", None, None, None))
        attrs = [f'stroke="{stroke}"', 'stroke-width="1.4"', 'fill="none"']
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if start:
            attrs.append(f'marker-start="{_marker(start, stroke, used)}"')
        if end:
            attrs.append(f'marker-end="{_marker(end, stroke, used)}"')
        pts = " ".join(f"{x},{y}" for x, y in lk["points"])
        out.append(f'<polyline points="{pts}" {" ".join(attrs)}/>')
    out.append("</svg>")
    out[out.index("<!--DEFS-->")] = "<defs>" + "".join(used.values()) + "</defs>"
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    return svg_path, (_screenshot(svg_path, width, height) if png else None)


def _screenshot(svg_path, width, height):
    exe = chrome()
    if not exe:
        return None
    png_path = os.path.splitext(svg_path)[0] + ".png"
    try:
        subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
                        f"--screenshot={os.path.abspath(png_path)}", f"--window-size={width},{height + 140}",
                        "file://" + os.path.abspath(svg_path)], capture_output=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return png_path if os.path.exists(png_path) else None


def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower() or "view"


def find_view(model, label=None, iri=None):
    if iri:
        return model.expand(iri)
    from .rdf import sparql_string
    rows = model.select(f"SELECT DISTINCT ?v WHERE {{ ?v a arch:View ; skos:prefLabel ?l . "
                        f"FILTER(STR(?l) = {sparql_string(label)}) }}")
    if not rows:
        raise KeyError(f"no view named {label!r}")
    if len(rows) > 1:
        raise KeyError(f"{len(rows)} views named {label!r}: " + ", ".join(r["v"] for r in rows))
    return rows[0]["v"]
