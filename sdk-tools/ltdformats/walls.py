"""Walls for a building: plain boxes made from its model, as the game's own buildings have them (Phive/ShapeParam in an actor pack).

A box is (x0, y0, z0, x1, y1, z1), in the model's space: x to the right, y up, z to the front. The island's cells are 2 wide."""
import math

CELL = 0.5
STEP, HEAD = 0.35, 2.0                             # lower than STEP is floor and steps; higher than HEAD is a roof one can stand under


def columns(meshes, cell=CELL):
    """{(column, row): [does it touch the height of a Mii?, lowest, highest, its x from, to, its z from, to]} of everything above the
    floor; where a wall stands, x and z are the wall's, not those of a roof above it. meshes: [(points, triangles)]"""
    out = {}
    for points, triangles in meshes:
        for t in triangles:
            a, b, c = (points[i] for i in t)
            if max(a[1], b[1], c[1]) < STEP:
                continue
            n = max(1, math.ceil(max(math.dist(a, b), math.dist(b, c), math.dist(c, a)) / (cell / 2)))
            for i in range(n + 1):
                for j in range(n + 1 - i):
                    u, v = i / n, j / n
                    w = 1 - u - v
                    y = w * a[1] + u * b[1] + v * c[1]
                    if y < STEP:
                        continue
                    x, z = w * a[0] + u * b[0] + v * c[0], w * a[2] + u * b[2] + v * c[2]
                    key = (math.floor(x / cell), math.floor(z / cell))
                    got = out.get(key)
                    if got is None:
                        out[key] = [y <= HEAD, y, y, x, x, z, z]
                    else:
                        got[1], got[2] = min(got[1], y), max(got[2], y)
                        if y <= HEAD and not got[0]:
                            got[0], got[3:] = True, (x, x, z, z)
                        elif y <= HEAD or not got[0]:
                            got[3:] = min(got[3], x), max(got[4], x), min(got[5], z), max(got[6], z)
    return out


def solid(cols):
    """The columns that are wall, or closed in by walls on at least three sides."""
    wall = {k for k, v in cols.items() if v[0]}
    if not wall:
        return set()
    xs, zs = [k[0] for k in wall], [k[1] for k in wall]
    left, right, back, front = {}, {}, {}, {}
    for x, z in wall:
        left[z], right[z] = min(left.get(z, x), x), max(right.get(z, x), x)
        back[x], front[x] = min(back.get(x, z), z), max(front.get(x, z), z)
    full = set(wall)
    for x in range(min(xs), max(xs) + 1):
        for z in range(min(zs), max(zs) + 1):
            if (x, z) in wall:
                continue
            sides = (z in left and left[z] < x) + (z in right and right[z] > x) + (x in back and back[x] < z) + (x in front and front[x] > z)
            if sides >= 3:
                full.add((x, z))
    return full


def smooth(cells):
    """Small notches closed: a cell with walls on two sides once, with walls on three sides twice."""
    out = set(cells)
    for least in (2, 3, 3):
        around = {(x + i, z + j) for x, z in out for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))} - out
        out |= {(x, z) for x, z in around if ((x + 1, z) in out) + ((x - 1, z) in out) + ((x, z + 1) in out) + ((x, z - 1) in out) >= least}
    return out


def biggest(cells):
    """The biggest rectangle of these cells: (x0, z0, x1, z1)."""
    best, high = (0, None), {}
    xs = sorted({x for x, _ in cells})
    for z in range(min(z for _, z in cells), max(z for _, z in cells) + 1):
        for x in xs:
            high[x] = high.get(x, 0) + 1 if (x, z) in cells else 0
        for x in xs:
            low, i = high[x], x
            while low:
                area = low * (i - x + 1)
                if area > best[0]:
                    best = (area, (x, z - low + 1, i + 1, z + 1))
                i += 1
                low = min(low, high.get(i, 0))
    return best[1]


def rectangles(cells, least=1):
    """Cells as rectangles, the biggest first; what is smaller than so many cells is left out."""
    left, out = set(cells), []
    while left:
        x0, z0, x1, z1 = biggest(left)
        if out and (x1 - x0) * (z1 - z0) < least:
            break
        left -= {(x, z) for x in range(x0, x1) for z in range(z0, z1)}
        out.append((x0, z0, x1, z1))
    return out


def fit(meshes, most=12):
    """Boxes for a model: (all of them, the ones a Mii can walk into, the ones that stop the round cursor)."""
    if not any(m for m, _ in meshes):
        return [], [], []
    lo = [min(p[i] for m, _ in meshes for p in m) for i in range(3)]
    hi = [max(p[i] for m, _ in meshes for p in m) for i in range(3)]
    cell = CELL
    while True:
        cols = columns(meshes, cell)
        full = solid(cols)
        if not full:
            return [], [], []
        full = smooth(full)
        step = max(hi[1] / 3, 1.0)                              # three heights are enough: walls, a tower, a low part
        level = lambda v: min(3, max(1, math.ceil(v / step - 0.15)))
        tops = {k: level(max((cols[(k[0] + i, k[1] + j)][2] for i in (-1, 0, 1) for j in (-1, 0, 1) if (k[0] + i, k[1] + j) in cols), default=HEAD)) for k in full}
        ground = [r + (0.0, n * step) for n in (3, 2, 1) for r in rectangles({k for k, v in tops.items() if v == n}, 3)]
        over = {k: v for k, v in cols.items() if k not in full and k not in smooth(full)}
        roof = [r + (max(HEAD, min(over[k][1] for k in over if r[0] <= k[0] < r[2] and r[1] <= k[1] < r[3])), max(over[k][2] for k in over if r[0] <= k[0] < r[2] and r[1] <= k[1] < r[3])) for r in rectangles(over, 3)] if over else []
        if len(ground) + len(roof) <= most or cell >= 2:
            break
        cell *= 2
    def clip(x0, z0, x1, z1, y0, y1):
        """A rectangle of cells as a box: a side that faces the open goes back to where the model really ends."""
        ends, inside = [x0 * cell, z0 * cell, x1 * cell, z1 * cell], [cols[k] for k in cols if x0 <= k[0] < x1 and z0 <= k[1] < z1]
        beyond = (((x0 - 1, z) for z in range(z0, z1)), ((x, z0 - 1) for x in range(x0, x1)), ((x1, z) for z in range(z0, z1)), ((x, z1) for x in range(x0, x1)))
        for i, (side, at, pick) in enumerate(zip(beyond, (3, 5, 4, 6), (min, min, max, max))):
            if inside and not any(k in full for k in side):
                ends[i] = pick(v[at] for v in inside)
        return tuple(round(v, 3) for v in (ends[0], y0, ends[1], ends[2], min(y1, hi[1]), ends[3]))
    thick = lambda b: all(b[i + 3] - b[i] > 0.05 for i in range(3))
    low = [b for b in (clip(*r) for r in ground) if thick(b)]
    n = max(1, round(1 / cell))                                 # the cursor goes about 1 into a wall, so that it reaches the edge of the place
    core = {(x, z) for x, z in full if all((x + i, z + j) in full for i in range(-n, n + 1) for j in range(-n, n + 1))} or full
    ring = [b[:1] + (-1.0,) + b[2:4] + (5.0,) + b[5:] for b in (clip(*r, 0.0, 5.0) for r in rectangles(core, 3)) if thick(b)]
    return low + [b for b in (clip(*r) for r in roof) if thick(b)], low, ring


def front(low, x):
    """How far to the front the walls reach around x."""
    near = [b[5] for b in low if b[0] - 0.75 <= x <= b[3] + 0.75] or [b[5] for b in low]
    return max(near) if near else 0.0


def inner(low, by=1.0):
    """Where the round cursor may not go, for walls given as boxes: each one 1 smaller all around, so that it reaches the edge of the place."""
    out = [(b[0] + by, -1.0, b[2] + by, b[3] - by, 5.0, b[5] - by) for b in low if min(b[3] - b[0], b[5] - b[2]) > 2.2 * by]
    return out or [(b[0], -1.0, b[2], b[3], 5.0, b[5]) for b in low]


def shape(boxes):
    """A Phive/ShapeParam file's contents for these boxes."""
    xyz = lambda v: dict(zip("XYZ", (float(x) for x in v)))
    lo, hi = [min(b[i] for b in boxes) for i in range(3)], [max(b[i + 3] for b in boxes) for i in range(3)]
    size = [h - l for l, h in zip(lo, hi)]
    volume = [(b[3] - b[0]) * (b[4] - b[1]) * (b[5] - b[2]) for b in boxes]
    middle = [sum(v * (b[i] + b[i + 3]) / 2 for v, b in zip(volume, boxes)) / sum(volume) for i in range(3)]
    return {"AutoCalc": {"Axis": xyz((0, 0, 0)), "Center": xyz(middle), "Max": xyz(hi), "Min": xyz(lo),
                         "Tensor": xyz([(sum(s * s for s in size) - size[i] ** 2) / 12 for i in range(3)]), "Volume": float(sum(volume))},
            "Box": [{"Center": xyz([(b[i] + b[i + 3]) / 2 for i in range(3)]), "HalfExtents": xyz([(b[i + 3] - b[i]) / 2 for i in range(3)]),
                     "MaterialPresets": ["Normal"]} for b in boxes]}


def boxes_of(root):
    """The boxes of such a file (turned ones are left out)."""
    out = []
    for b in root.get("Box", []):
        if any(abs(v) > 1e-4 for v in b.get("OffsetRotation", {}).values()):
            continue
        c = [b.get("Center", {}).get(a, 0.0) + b.get("OffsetTranslation", {}).get(a, 0.0) for a in "XYZ"]
        h = [b["HalfExtents"][a] for a in "XYZ"]
        out.append(tuple(round(x, 3) for x in [m - e for m, e in zip(c, h)] + [m + e for m, e in zip(c, h)]))
    return out


# the island's cells (WalkingGrid): 2 wide, the last row is the street in front of the building
CLOSED, STREET, OPEN = 1231025032, 3297083986, 120471357


def cell_middle(first, last, i):
    """The middle of cell i: an even number of cells lies around the building's middle, an odd one has a cell on it."""
    return 2.0 * i - (1.0 if (last - first + 1) % 2 == 0 else 0.0)


def paths(grid, low, door):
    """The grid's rows changed: cells no wall touches are open, and Miis go to the cell in front of the door."""
    x0, x1, z0, z1 = grid["XStart"], grid["XEnd"], grid["ZStart"], grid["ZEnd"]
    deep = z1 - z0                                             # without the street
    opened = 0
    for row in range(deep):
        z = cell_middle(0, deep - 1, z0 + row)
        for col in range(x1 - x0 + 1):
            x = cell_middle(x0, x1, x0 + col)
            wall = any(b[0] < x + 0.9 and b[3] > x - 0.9 and b[2] < z + 0.9 and b[5] > z - 0.9 for b in low)
            grid["Grid"][row][col]["CostValueData"] = type(grid["Grid"][row][col]["CostValueData"])(CLOSED if wall else OPEN)
            opened += not wall
    goal = min(range(x0, x1 + 1), key=lambda i: abs(cell_middle(x0, x1, i) - door))
    grid["XGoal"], grid["ZGoal"] = type(grid["XGoal"])(goal), type(grid["ZGoal"])(z1)
    return opened
