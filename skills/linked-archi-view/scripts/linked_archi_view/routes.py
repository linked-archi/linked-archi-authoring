"""Routes for the lines a spec gives neither points nor bends.

Such a line takes the route `geometry.auto_route` gives it, a straight line where its boxes overlap
in x or y and else a Z through the middle between them, when that route is clear: it runs through
no box but its own two and the boxes they are drawn in, along no other line, and it does not end
where another line ends on the same box. Otherwise a route is searched for on tracks 10px apart,
from any point of one box's sides to any point of the other's: the one with the fewest bends and
crossings and the least length, kept off the boxes it passes where there is room.

The lines a spec gives points or bends are drawn as given, and the others pass around them. The
rest are routed in the spec's order, the clear straight lines and Zs first, so that a line that
needs no detour keeps the route it would have alone, as a spec with every box placed by hand
had it before routes were searched for.
"""
import bisect
import heapq
import itertools

from .geometry import auto_route, box, runs_through

TRACK = 10        # a searched route's tracks are this far apart
CLEARANCE = 10    # it keeps this far from a box it passes, at a cost where it cannot
CORNER = 10       # its ends keep this far from their box's corners
BEND = 40         # a bend costs as much as 40px more line,
CROSS = 30        # a crossing 30px,
OFF_CENTRE = 0.5  # and an end half a pixel for each pixel it is off the middle of its side
LIMIT = 50000     # states searched before a line is left the straight line or Z, for the checks to judge
STEPS = ((1, 0), (0, 1), (-1, 0), (0, -1))  # right, down, left, up: a direction is its index here
INF = float("inf")


def route_lines(nodes, links):
    """Give each line whose `route` is None one; returns [(line, why)] for those it cannot route.

    `nodes` maps a box key to its {x, y, w, h, parent}; a line has `from`, `to` and `route`.
    """
    router = Router(nodes)
    for lk in links:
        if lk.get("route") is not None:
            router.add(lk["from"], lk["to"], lk["route"])
    later, failed = [], []
    for lk in links:
        if lk.get("route") is not None:
            continue
        s, t = nodes[lk["from"]], nodes[lk["to"]]
        try:
            first = auto_route(box(s), box(t))
        except ValueError as e:
            if not router.nested(lk["from"], lk["to"]):
                # Two boxes on each other: a problem of their own, which a route would only hide.
                failed.append((lk, str(e)))
                lk["route"] = [(s["x"], s["y"]), (t["x"], t["y"])]
                continue
            first = None
        if first and router.clear(lk["from"], lk["to"], first):
            lk["route"] = first
            router.add(lk["from"], lk["to"], first)
        else:
            later.append((lk, first))
    for lk, first in later:
        lk["route"] = router.search(lk["from"], lk["to"]) or first
        if lk["route"] is None:
            failed.append((lk, "no route found from the box to the box inside it; give points or bends"))
            s, t = nodes[lk["from"]], nodes[lk["to"]]
            lk["route"] = [(s["x"], s["y"]), (t["x"], t["y"])]
        router.add(lk["from"], lk["to"], lk["route"])
    return failed


class Router:
    """The boxes, the lines routed so far, and the search for a route between two boxes."""

    def __init__(self, nodes):
        self.boxes = {k: box(n) for k, n in nodes.items() if n["w"] > 0 and n["h"] > 0}
        self.parent = {k: n.get("parent") for k, n in nodes.items()}
        self.h, self.v = {}, {}  # y -> [(x0, x1)] and x -> [(y0, y1)]: the stretches of the lines routed
        self.hy, self.vx = [], []  # their y and x, sorted
        self.ends = set()  # (box key, point): where a line routed meets its box
        self.xs = None

    def ancestors(self, k):
        out, p = [], self.parent.get(k)
        while p is not None and p not in out:
            out.append(p)
            p = self.parent.get(p)
        return out

    def nested(self, a, b):
        return a in self.ancestors(b) or b in self.ancestors(a)

    def add(self, a, b, pts):
        """A line's route, which the lines routed after it pass around."""
        pts = [tuple(p) for p in pts]
        for p, q in zip(pts, pts[1:]):
            if p[1] == q[1] and p[0] != q[0]:
                if p[1] not in self.h:
                    bisect.insort(self.hy, p[1])
                self.h.setdefault(p[1], []).append(tuple(sorted((p[0], q[0]))))
            elif p[0] == q[0] and p[1] != q[1]:
                if p[0] not in self.v:
                    bisect.insort(self.vx, p[0])
                self.v.setdefault(p[0], []).append(tuple(sorted((p[1], q[1]))))
        if pts:
            self.ends.update({(a, pts[0]), (b, pts[-1])})

    def along(self, p, q):
        """Whether the stretch p–q runs along a line routed, for more than a point."""
        if p[1] == q[1]:
            lo, hi = sorted((p[0], q[0]))
            return any(a < hi and lo < b for a, b in self.h.get(p[1], ()))
        lo, hi = sorted((p[1], q[1]))
        return any(a < hi and lo < b for a, b in self.v.get(p[0], ()))

    def crossings(self, p, q):
        """The lines routed that the stretch p–q crosses, at q or between p and q."""
        if p[1] == q[1]:
            lo, hi = sorted((p[0], q[0]))
            keys = self.vx[bisect.bisect_left(self.vx, lo):bisect.bisect_right(self.vx, hi)]
            return sum(1 for x in keys if x != p[0] for a, b in self.v[x] if a < p[1] < b)
        lo, hi = sorted((p[1], q[1]))
        keys = self.hy[bisect.bisect_left(self.hy, lo):bisect.bisect_right(self.hy, hi)]
        return sum(1 for y in keys if y != p[1] for a, b in self.h[y] if a < p[0] < b)

    def clear(self, a, b, pts):
        """Whether a route runs through no box but its ends' and theirs, along no line routed, and ends
        where no line routed ends on the same box."""
        pts = [tuple(p) for p in pts]
        if (a, pts[0]) in self.ends or (b, pts[-1]) in self.ends:
            return False
        allowed = {a, b, *self.ancestors(a), *self.ancestors(b)}
        for p, q in zip(pts, pts[1:]):
            if self.along(p, q):
                return False
            if any(runs_through(p, q, bx) for k, bx in self.boxes.items() if k not in allowed):
                return False
        return True

    def _tracks(self):
        """The tracks a route may take: every box's sides and middle, and lines 10px apart around them,
        none nearer than 6px to a side or a middle."""
        def coords(special):
            special = sorted(special)
            lo, hi = special[0] - 4 * TRACK, special[-1] + 4 * TRACK
            out = set(special)
            for c in range(lo - lo % TRACK, hi + 1, TRACK):
                i = bisect.bisect_left(special, c)
                if all(abs(c - special[j]) > TRACK // 2 for j in (i - 1, i) if 0 <= j < len(special)):
                    out.add(c)
            return sorted(out)

        self.xs = coords({v for x0, _, x1, _ in self.boxes.values() for v in (x0, x1, (x0 + x1) // 2)})
        self.ys = coords({v for _, y0, _, y1 in self.boxes.values() for v in (y0, y1, (y0 + y1) // 2)})
        self.xi = {x: i for i, x in enumerate(self.xs)}
        self.yi = {y: j for j, y in enumerate(self.ys)}
        self.inside, self.near = {}, {}  # a crossing of tracks -> the boxes it is in, or near
        for k, (x0, y0, x1, y1) in self.boxes.items():
            for i in range(bisect.bisect_left(self.xs, x0 - CLEARANCE + 1),
                           bisect.bisect_right(self.xs, x1 + CLEARANCE - 1)):
                for j in range(bisect.bisect_left(self.ys, y0 - CLEARANCE + 1),
                               bisect.bisect_right(self.ys, y1 + CLEARANCE - 1)):
                    x, y = self.xs[i], self.ys[j]
                    within = x0 <= x <= x1 and y0 <= y <= y1
                    (self.inside if within else self.near).setdefault((i, j), []).append(k)

    def ports(self, k, other, leaving):
        """The points of box k's sides where a line to or from `other` may end, as (i, j, direction, cost):
        the direction it leaves in or arrives in, out of k or into it, or the other way round when
        `other` is inside k."""
        x0, y0, x1, y1 = self.boxes[k]
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        flip = leaving == (k in self.ancestors(other))  # a line leaves a box outward, and enters it inward

        def along(coords, lo, hi, middle):
            return [c for c in coords[bisect.bisect_left(coords, lo + CORNER):bisect.bisect_right(coords, hi - CORNER)]
                    if c != middle] + [middle]

        out = []
        for x in along(self.xs, x0, x1, cx):
            out += [(x, y0, 3, abs(x - cx)), (x, y1, 1, abs(x - cx))]  # top: out is up; bottom: down
        for y in along(self.ys, y0, y1, cy):
            out += [(x0, y, 2, abs(y - cy)), (x1, y, 0, abs(y - cy))]  # left: out is left; right: right
        return [(self.xi[x], self.yi[y], d if not flip else (d + 2) % 4, OFF_CENTRE * off)
                for x, y, d, off in out if (k, (x, y)) not in self.ends]

    def search(self, a, b):
        """The best route found from box a to box b on the tracks, or None."""
        if a not in self.boxes or b not in self.boxes:
            return None
        if self.xs is None:
            self._tracks()
        xs, ys = self.xs, self.ys
        passable = set(self.ancestors(a)) | set(self.ancestors(b))
        starts = self.ports(a, b, leaving=True)
        goals = {(i, j, d): cost for i, j, d, cost in self.ports(b, a, leaving=False)}
        if not starts or not goals:  # every point of a side taken: nothing to search for
            return None
        tx0, ty0, tx1, ty1 = self.boxes[b]

        def blocked(i, j):
            return any(k not in passable for k in self.inside.get((i, j), ()))

        def near(i, j):
            return any(k not in passable for k in self.near.get((i, j), ()))

        def estimate(i, j, d):
            """No more than what is left: the distance to b, and a bend unless heading straight at it."""
            x, y = xs[i], ys[j]
            dx = tx0 - x if x < tx0 else (x - tx1 if x > tx1 else 0)
            dy = ty0 - y if y < ty0 else (y - ty1 if y > ty1 else 0)
            sx, sy = STEPS[d]
            straight = (dy == 0 and dx > 0 and sx == (1 if x < tx0 else -1)) or \
                       (dx == 0 and dy > 0 and sy == (1 if y < ty0 else -1))
            return dx + dy + (0 if straight or dx == dy == 0 else BEND)

        tie, heap, best, came, done = itertools.count(), [], {}, {}, set()
        for i, j, d, cost in starts:
            if cost < best.get((i, j, d), INF):
                best[(i, j, d)], came[(i, j, d)] = cost, None
                heapq.heappush(heap, (cost + estimate(i, j, d), next(tie), cost, (i, j, d), True))
        while heap and len(done) < LIMIT:
            _, _, g, state, first = heapq.heappop(heap)
            if state in done:
                continue
            done.add(state)
            if state in goals and not first:
                path = []
                while state is not None:
                    path.append((xs[state[0]], ys[state[1]]))
                    state = came[state]
                return _corners(path[::-1])
            i, j, d = state
            # A line leaves its box straight out of the side; it never turns back on itself.
            for nd in (d,) if first else (d, (d + 1) % 4, (d + 3) % 4):
                ni, nj = i + STEPS[nd][0], j + STEPS[nd][1]
                if not (0 <= ni < len(xs) and 0 <= nj < len(ys)):
                    continue
                nxt = (ni, nj, nd)
                goal = nxt in goals
                if not goal and blocked(ni, nj):
                    continue
                p, q = (xs[i], ys[j]), (xs[ni], ys[nj])
                if self.along(p, q):
                    continue
                step = abs(q[0] - p[0]) + abs(q[1] - p[1])
                cost = (g + step + (BEND if nd != d else 0) + CROSS * self.crossings(p, q)
                        + (step if near(ni, nj) else 0) + (goals[nxt] if goal else 0))
                if cost < best.get(nxt, INF):
                    best[nxt], came[nxt] = cost, state
                    heapq.heappush(heap, (cost + (0 if goal else estimate(ni, nj, nd)), next(tie), cost, nxt, False))
        return None


def _corners(path):
    """A path through the tracks' crossings as a route: its ends and its corners."""
    out = [path[0]]
    for p, q in zip(path[1:], path[2:]):
        o = out[-1]
        if not (o[0] == p[0] == q[0] or o[1] == p[1] == q[1]):
            out.append(p)
    return out + [path[-1]]
