"""Chamber model: config defaults and validation, panel tiling, cut-list packing
and 3D solids.

Nothing in here prints or touches the file system, so the command line and the
GUI can share it. Dimensions are in millimetres.

Coordinate system (plan view): x runs west->east along chamber length L,
y runs south->north along chamber width W, z is up.

Surfaces
  floor / ceiling : (L + t_west + t_east) x (W + t_south + t_north)
  north / south   : (L + t_west + t_east) x H   (run full length, E/W walls butt between them)
  east / west     : W x H
Door offset is measured along the wall from the INTERNAL west face (north/south walls)
or INTERNAL south face (east/west walls) to the nearest door edge.
"""
import copy
import math

EXAMPLE = {
    "internal": {"length": 4000, "width": 3000, "height": 2400},
    "sheet": {"length": 2440, "width": 1220},
    "board_thickness": 22,
    "steel_thickness": 0.7,
    "thickness_override": {},
    "hat_flat": {
        "hat_width": 50, "hat_depth": 25, "flat_width": 50,
        "stock_length": 3000, "end_clearance": 0, "screw_pitch": 150
    },
    "stagger": 0.5,
    "kerf": 3,
    "door": {"wall": "south", "offset": 1000, "width": 900, "height": 2000}
}

SURFACES = ["floor", "ceiling", "north", "south", "east", "west"]
WALLS = ["north", "south", "east", "west"]

# Values used when an optional key is missing. Required geometry (internal, sheet,
# board_thickness) falls back to the example so a partial file still opens.
DEFAULTS = {
    "internal": EXAMPLE["internal"],
    "sheet": EXAMPLE["sheet"],
    "board_thickness": EXAMPLE["board_thickness"],
    "steel_thickness": 0,
    "thickness_override": {},
    "hat_flat": {
        "hat_width": 50, "hat_depth": 25, "flat_width": 50, "flat_thickness": 3,
        "stock_length": 3000, "end_clearance": 0, "screw_pitch": 0,
    },
    "corner_cove": {"leg": 50, "end_trim": None},   # end_trim None = the leg size
    "stagger": 0.5,
    "kerf": 3,
    "min_panel": 0,
    "explode_mm": 300,
}

# Refuse layouts that would need an absurd number of sheets (tiny sheet size typed
# into a form) rather than hanging while tiling them.
MAX_SHEETS_ESTIMATE = 20000


class ConfigError(ValueError):
    """Invalid configuration. `issues` is a list of (field_path, message); the
    path is dotted ("door.offset") or "" when the problem is not tied to one field."""

    def __init__(self, issues):
        self.issues = list(issues)
        super().__init__("; ".join(msg for _, msg in self.issues))


# ---------------------------------------------------------------- config
def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def normalise_config(raw):
    """Deep copy of `raw` with defaults filled in. Unknown keys are kept."""
    if not isinstance(raw, dict):
        raise ConfigError([("", "The configuration must be a JSON object")])
    cfg = copy.deepcopy(raw)
    for key, default in DEFAULTS.items():
        if cfg.get(key) is None:
            cfg[key] = copy.deepcopy(default)
        elif isinstance(default, dict) and isinstance(cfg[key], dict):
            for k, v in default.items():
                cfg[key].setdefault(k, copy.deepcopy(v))
    return cfg


def validate_config(raw):
    """Return (normalised_cfg, issues). `issues` is a list of (field_path, message)
    in plain English; it is empty when the config is usable."""
    cfg = normalise_config(raw)
    issues = []

    def section(key):
        if not isinstance(cfg[key], dict):
            issues.append((key, "Must be an object"))
            return {}
        return cfg[key]

    def number(path, value, minimum=None, strict=False, label=None):
        label = label or path.split(".")[-1].replace("_", " ").capitalize()
        if not _is_num(value):
            issues.append((path, f"{label} must be a number"))
        elif minimum is not None and (value <= minimum if strict else value < minimum):
            word = "greater than" if strict else "at least"
            issues.append((path, f"{label} must be {word} {minimum:g}"))

    for key in ("internal", "sheet", "hat_flat"):
        sec = section(key)
        for k, default in DEFAULTS[key].items():
            if key == "hat_flat" and k in ("end_clearance", "screw_pitch"):
                number(f"{key}.{k}", sec.get(k), 0)
            else:
                number(f"{key}.{k}", sec.get(k), 0, strict=True)
    number("corner_cove.leg", section("corner_cove").get("leg"), 0, strict=True, label="Corner cove leg")
    if section("corner_cove").get("end_trim") is not None:
        number("corner_cove.end_trim", cfg["corner_cove"]["end_trim"], 0, label="Corner cove end trim")
    number("board_thickness", cfg["board_thickness"], 0, strict=True)
    number("steel_thickness", cfg["steel_thickness"], 0)
    number("stagger", cfg["stagger"], 0)
    number("kerf", cfg["kerf"], 0)
    number("min_panel", cfg["min_panel"], 0, label="Minimum panel size")
    number("explode_mm", cfg["explode_mm"], 0)

    ov = section("thickness_override")
    for k, v in ov.items():
        if k not in SURFACES:
            issues.append((f"thickness_override.{k}",
                           f"Unknown surface '{k}' (use {', '.join(SURFACES)})"))
        else:
            number(f"thickness_override.{k}", v, 0, strict=True, label=f"{k.capitalize()} thickness")

    dcfg = cfg.get("door")
    if dcfg:
        if not isinstance(dcfg, dict):
            issues.append(("door", "Door must be an object"))
        else:
            if dcfg.get("wall") not in WALLS:
                issues.append(("door.wall", "Door wall must be north, south, east or west"))
            dcfg.setdefault("offset", 0)
            number("door.offset", dcfg["offset"], 0)
            number("door.width", dcfg.get("width"), 0, strict=True)
            number("door.height", dcfg.get("height"), 0, strict=True)

    if issues:
        return cfg, issues

    # Cross-field checks need the numbers to be sane first.
    I, S = cfg["internal"], cfg["sheet"]
    base_t = cfg["board_thickness"] + 2 * cfg["steel_thickness"]
    t = {n: ov.get(n, cfg["board_thickness"]) + 2 * cfg["steel_thickness"] for n in SURFACES}
    L, W, H = I["length"], I["width"], I["height"]
    sheet_area = S["length"] * S["width"]
    total_area = 2 * (L + 2 * base_t) * (W + 2 * base_t) + 2 * (L + 2 * base_t) * H + 2 * W * H
    if total_area / sheet_area > MAX_SHEETS_ESTIMATE:
        issues.append(("sheet.length", "The sheet size is too small for this chamber "
                                       "(it would need an unreasonable number of sheets)"))
    if cfg["min_panel"] > min(S["length"], S["width"]) / 2:
        issues.append(("min_panel", "Minimum panel size must be at most "
                                    f"{min(S['length'], S['width']) / 2:g} mm (half the shorter sheet side)"))
    if dcfg:
        wall = dcfg["wall"]
        wl = (L + t["west"] + t["east"]) if wall in ("north", "south") else W
        start = t["west"] if wall in ("north", "south") else 0.0
        if start + dcfg["offset"] + dcfg["width"] > wl:
            issues.append(("door.width", "Door does not fit within the wall "
                                        f"(the wall is {wl:g} mm long, the door ends at "
                                        f"{start + dcfg['offset'] + dcfg['width']:g} mm)"))
        if dcfg["height"] > H:
            issues.append(("door.height", f"Door does not fit within the wall "
                                          f"(the wall is {H:g} mm high)"))
    return cfg, issues


def check_config(raw):
    """Normalise and validate; return the normalised config or raise ConfigError."""
    cfg, issues = validate_config(raw)
    if issues:
        raise ConfigError(issues)
    return cfg


# ---------------------------------------------------------------- geometry
def subtract(rect, door):
    """rect, door = (x0,y0,x1,y1). Return list of rects of rect minus door."""
    x0, y0, x1, y1 = rect
    dx0, dy0, dx1, dy1 = door
    ix0, iy0, ix1, iy1 = max(x0, dx0), max(y0, dy0), min(x1, dx1), min(y1, dy1)
    if ix0 >= ix1 or iy0 >= iy1:
        return [rect]
    out = [(x0, y0, x1, iy0),          # below
           (x0, iy1, x1, y1),          # above
           (x0, iy0, ix0, iy1),        # left
           (ix1, iy0, x1, iy1)]        # right
    return [r for r in out if r[2] - r[0] > 0.01 and r[3] - r[1] > 0.01]


def grid_lines(total, step):
    pts, p = [0.0], step
    while p < total - 0.01:
        pts.append(p)
        p += step
    pts.append(float(total))
    return pts


def row_lines(w, step, offset):
    """Joint positions along a row of length w: first piece 'offset' long (if >0),
    then full sheets of length 'step', remainder last."""
    pts, p = [0.0], offset if offset > 0.01 else step
    while p < w - 0.01:
        pts.append(p)
        p += step
    pts.append(float(w))
    return pts


def balance_ends(pts, step, min_panel):
    """Stop a row (or the column of rows) ending in a sliver. If the first or last
    piece is shorter than min_panel, join it to its neighbour when the two fit on one
    sheet (<= step), otherwise move the shared joint just far enough that the end piece
    is exactly min_panel (2440 + 387 with a 500 minimum becomes 2327 + 500). Returns a new
    list; no-op when min_panel <= 0."""
    if min_panel <= 0 or len(pts) < 3:
        return pts
    lens = [b - a for a, b in zip(pts, pts[1:])]
    for end in (-1, 0):                      # tail first, then head
        if len(lens) < 2:
            break
        i, j = (len(lens) - 2, len(lens) - 1) if end == -1 else (0, 1)
        if lens[j if end == -1 else i] < min_panel - 0.01:
            combined = lens[i] + lens[j]
            if combined <= step + 0.01:
                lens[i:j + 1] = [combined]
            else:   # shift the joint just far enough that the end piece is min_panel
                lens[i:j + 1] = [combined - min_panel, min_panel] if end == -1 else [min_panel, combined - min_panel]
    out = [pts[0]]
    for ln in lens:
        out.append(out[-1] + ln)
    out[-1] = pts[-1]                        # no float drift at the far edge
    return out


def avoid_aligned_joints(rows, min_panel, stagger):
    """Running bond needs neighbouring rows not to share a joint. Balancing can move a
    joint onto one in the next row, so slide it a little, keeping both pieces it
    separates at least min_panel long. rows is a list of joint lists, edited in place."""
    if min_panel <= 0 or stagger <= 0:
        return
    for j in range(1, len(rows)):
        for k in range(1, len(rows[j]) - 1):
            x = rows[j][k]
            if not any(abs(x - o) < 1.0 for o in rows[j - 1][1:-1]):
                continue
            lo, hi = rows[j][k - 1] + min_panel, rows[j][k + 1] - min_panel
            for d in (40, -40, 80, -80, 120, -120, 160, -160):
                nx = x + d
                if lo <= nx <= hi and not any(abs(nx - o) < 1.0 for o in rows[j - 1][1:-1]):
                    rows[j][k] = nx
                    break


def tile_surface(w, h, sheet, door=None, stagger=0.5, min_panel=0):
    """Tile a w x h surface with sheets in running bond: alternate rows are shifted
    by stagger * sheet-length (0 = straight grid). Tries both sheet orientations,
    keeps whichever gives fewer pieces then less seam length. With min_panel > 0 the
    ends of rows and of the column of rows are balanced so no piece there is narrower
    than that, and orientations with fewer undersize pieces win first."""
    best = None
    a, b = max(sheet), min(sheet)
    for sx, sy in ((a, b), (b, a)):
        ys = balance_ends(grid_lines(h, sy), sy, min_panel)
        rows_xs = [balance_ends(row_lines(w, sx, (stagger * sx) % sx if j % 2 else 0.0), sx, min_panel)
                   for j in range(len(ys) - 1)]
        avoid_aligned_joints(rows_xs, min_panel, stagger)
        pieces, seams, xs_first = [], [], None
        for j in range(len(ys) - 1):
            y0, y1 = ys[j], ys[j + 1]
            xs = rows_xs[j]
            if xs_first is None:
                xs_first = xs
            for i in range(len(xs) - 1):
                r = (xs[i], y0, xs[i + 1], y1)
                parts = subtract(r, door) if door else [r]
                for p in parts:
                    full = (abs((p[2] - p[0]) - sx) < 0.01 and abs((p[3] - p[1]) - sy) < 0.01)
                    pieces.append((p, full))
            for x in xs[1:-1]:   # cross joints only span this one row
                for s, e in clip_line(y0, y1, door, vertical=True, pos=x):
                    seams.append(("V", x, s, e))
        for y in ys[1:-1]:       # joints between rows run the full width
            for s, e in clip_line(0, w, door, vertical=False, pos=y):
                seams.append(("H", y, s, e))
        seam_len = sum(e - s for _, _, s, e in seams)
        slivers = (sum(1 for p, _ in pieces if min(p[2] - p[0], p[3] - p[1]) < min_panel - 0.01)
                   if min_panel > 0 else 0)
        key = (slivers, len(pieces), seam_len)
        if best is None or key < best[0]:
            best = (key, pieces, seams, xs_first, ys)
    return best[1], best[2], best[3], best[4]


def clip_line(lo, hi, door, vertical, pos):
    """Seam line from lo..hi at pos; remove portion passing through door opening."""
    if not door:
        return [(lo, hi)]
    dx0, dy0, dx1, dy1 = door
    if vertical:
        across0, across1, along0, along1 = dx0, dx1, dy0, dy1
    else:
        across0, across1, along0, along1 = dy0, dy1, dx0, dx1
    if not (across0 < pos < across1):
        return [(lo, hi)]
    segs = []
    if along0 > lo:
        segs.append((lo, min(along0, hi)))
    if along1 < hi:
        segs.append((max(along1, lo), hi))
    return [s for s in segs if s[1] - s[0] > 0.01]


# ---------------------------------------------------------------- model
def build(cfg):
    """Build the chamber model from a config dict. Missing optional keys take their
    defaults; a bad config raises ConfigError with plain-English messages."""
    cfg = check_config(cfg)
    I = cfg["internal"]
    L, W, H = I["length"], I["width"], I["height"]
    base_t = cfg["board_thickness"] + 2 * cfg["steel_thickness"]
    ov = cfg["thickness_override"]

    def total_t(name):
        if name in ov:
            return ov[name] + 2 * cfg["steel_thickness"]
        return base_t

    t = {n: total_t(n) for n in SURFACES}
    board_t = {n: ov.get(n, cfg["board_thickness"]) for n in SURFACES}
    sheet = (cfg["sheet"]["length"], cfg["sheet"]["width"])

    size = {
        "floor": (L + t["west"] + t["east"], W + t["south"] + t["north"]),
        "ceiling": (L + t["west"] + t["east"], W + t["south"] + t["north"]),
        "north": (L + t["west"] + t["east"], H),
        "south": (L + t["west"] + t["east"], H),
        "east": (W, H),
        "west": (W, H),
    }

    door = None
    dcfg = cfg.get("door")
    if dcfg:
        wall = dcfg["wall"]
        wl = size[wall][0]
        start = t["west"] if wall in ("north", "south") else 0.0
        u0 = start + dcfg["offset"]
        u1 = u0 + dcfg["width"]
        door = {"wall": wall, "rect": (u0, 0.0, u1, dcfg["height"])}

    surfaces = {}
    for n in SURFACES:
        w, h = size[n]
        d = door["rect"] if door and door["wall"] == n else None
        pieces, seams, xs, ys = tile_surface(w, h, sheet, d, cfg["stagger"], cfg["min_panel"])
        surfaces[n] = dict(w=w, h=h, pieces=pieces, seams=seams, door=d, xs=xs, ys=ys)

    return dict(cfg=cfg, L=L, W=W, H=H, t=t, board_t=board_t, sheet=sheet,
                surfaces=surfaces, door=door)


# ---------------------------------------------------------------- cut lists
def pack_offcuts(cut_pieces, sheet, kerf):
    """Shelf packing of (id, w, h) onto sheets; returns list of sheets with placements."""
    sw, sh = max(sheet), min(sheet)
    items = sorted(cut_pieces, key=lambda p: -max(p[1], p[2]))
    sheets = []  # each: dict(shelves=[{y,h,x}], used_h, placements=[])
    for pid, w, h in items:
        placed = False
        for s in sheets:
            if place(s, pid, w, h, sw, sh, kerf):
                placed = True
                break
        if not placed:
            s = dict(shelves=[], used=0.0, placements=[])
            if not place(s, pid, w, h, sw, sh, kerf):
                raise ValueError(f"Piece {pid} ({w:.0f}x{h:.0f}) does not fit on a sheet")
            sheets.append(s)
    return sheets


def place(s, pid, w, h, sw, sh, kerf):
    for (pw, ph, rot) in ((w, h, False), (h, w, True)):
        pw_k, ph_k = pw + kerf, ph + kerf
        if pw_k > sw + kerf or ph_k > sh + kerf:
            continue
        for shelf in s["shelves"]:
            if ph_k <= shelf["h"] + 0.01 and shelf["x"] + pw_k <= sw + kerf + 0.01:
                s["placements"].append((pid, pw, ph, shelf["x"], shelf["y"], rot))
                shelf["x"] += pw_k
                return True
        if s["used"] + ph_k <= sh + kerf + 0.01:
            s["shelves"].append(dict(y=s["used"], h=ph_k, x=pw_k))
            s["placements"].append((pid, pw, ph, 0.0, s["used"], rot))
            s["used"] += ph_k
            return True
    return False


PANEL_COLS = ["id", "surface", "type", "width", "height", "board_mm", "x0", "y0",
              "from_sheet", "sheet_x", "sheet_y", "rotated"]
HATFLAT_COLS = ["joint", "surface", "cut_length_mm", "qty_hat", "qty_flat", "from_stock_bar"]
COVE_COLS = ["joint", "cut_length_mm", "from_stock_bar"]
BOM_COLS = ["item", "size", "notes", "qty", "unit"]


def panel_id(surface, k):
    return f"{surface[:3].upper()}-{k:02d}"


def cove_end_trim(cfg):
    """How far each corner cove piece stops short of the corner, for the corner cap.
    Defaults to the leg size."""
    cc = cfg["corner_cove"]
    return cc["leg"] if cc.get("end_trim") is None else cc["end_trim"]


def seam_span(m, surface, seam):
    """(a, b) along the seam, shortened at any end that reaches the edge of the surface
    so the hat & flat stops short of the corner cove. The cove leg lies on the inside
    face, which starts one wall thickness in from the edge of a floor, ceiling or
    north/south surface (they run the full external width)."""
    o, pos, a, b = seam
    s = m["surfaces"][surface]
    t = m["t"]
    # (start, end) wall thickness around the inside face, along u and along v
    if surface in ("floor", "ceiling"):
        off_u, off_v = (t["west"], t["east"]), (t["south"], t["north"])
    elif surface in ("north", "south"):
        off_u, off_v = (t["west"], t["east"]), (0, 0)
    else:
        off_u, off_v = (0, 0), (0, 0)
    extent, (lo, hi) = (s["h"], off_v) if o == "V" else (s["w"], off_u)
    leg = m["cfg"]["corner_cove"]["leg"]
    if a <= 0.5:
        a = lo + leg
    if b >= extent - 0.5:
        b = extent - hi - leg
    return a, max(b, a)


def compute_plan(m):
    """Cut lists, bill of materials and summary text for a built model. Pure data:
    the exporters turn it into files and the GUI into tables."""
    cfg = m["cfg"]
    kerf = cfg["kerf"]
    hf = cfg["hat_flat"]

    panel_rows, cut_items, full_count = [], [], 0
    for n in SURFACES:
        s = m["surfaces"][n]
        for k, ((x0, y0, x1, y1), full) in enumerate(s["pieces"], 1):
            pid = panel_id(n, k)
            w, h = x1 - x0, y1 - y0
            panel_rows.append(dict(id=pid, surface=n, type="FULL" if full else "CUT",
                                   width=round(w, 1), height=round(h, 1),
                                   board_mm=m["board_t"][n], x0=round(x0, 1), y0=round(y0, 1)))
            if full:
                full_count += 1
            else:
                cut_items.append((pid, w, h))
    # which sheet does each cut piece come from
    sheets = pack_offcuts(cut_items, m["sheet"], kerf)
    sheet_of = {}
    for i, sh in enumerate(sheets, 1):
        for pid, w, h, x, y, rot in sh["placements"]:
            sheet_of[pid] = (i, round(x, 1), round(y, 1), rot)
    for r in panel_rows:
        if r["type"] == "CUT":
            i, x, y, rot = sheet_of[r["id"]]
            r.update(from_sheet=i, sheet_x=x, sheet_y=y, rotated="Y" if rot else "")
        else:
            r.update(from_sheet="", sheet_x="", sheet_y="", rotated="")

    # ---- hat & flat
    stock = hf["stock_length"]
    clr = hf["end_clearance"]

    def pack_bars(runs):
        """Cut each (label, surface, length) run into stock-length pieces and pack the
        pieces onto bars, first-fit decreasing. Returns (pieces, bars, bar_of)."""
        pieces = []  # (label, surface, length)
        for lab, surf, ln in runs:
            ln = ln - 2 * clr
            parts = max(1, math.ceil(ln / stock - 1e-9))
            each = ln / parts
            for p in range(parts):
                pieces.append((lab + (f"/{p+1}" if parts > 1 else ""), surf, each))
        bars = []
        for lab, surf, ln in sorted(pieces, key=lambda p: -p[2]):
            for b in bars:
                if b["left"] >= ln + kerf - 0.01:
                    b["cuts"].append((lab, ln))
                    b["left"] -= ln + kerf
                    break
            else:
                bars.append(dict(left=stock - ln - kerf, cuts=[(lab, ln)]))
        bar_of = {}
        for i, b in enumerate(bars, 1):
            for lab, ln in b["cuts"]:
                bar_of[lab] = i
        return pieces, bars, bar_of

    seams = []
    for n in SURFACES:
        for k, seam in enumerate(m["surfaces"][n]["seams"], 1):
            a, b = seam_span(m, n, seam)
            seams.append((f"{n[:3].upper()}-J{k:02d}", n, b - a))
    pieces, bars, bar_of = pack_bars(seams)
    total_hf = sum(p[2] for p in pieces)
    hatflat_rows = [[lab, surf, round(ln, 1), 1, 1, bar_of[lab]] for lab, surf, ln in pieces]
    bar_offcuts = [round(b["left"], 0) for b in bars]

    # ---- corner cove: the 90 degree connector on the 12 edges, in place of hat & flat.
    # Each edge has a pair, one piece inside and one outside, with the panels held in the
    # gap between them and bolted through. Inside runs are the internal size, outside
    # runs the external size.
    cove_runs = []
    inside_run = 0.0
    trim = cove_end_trim(cfg)
    t = m["t"]
    Li, Wi, Hi = m["L"], m["W"], m["H"]
    Le = Li + t["west"] + t["east"]
    We = Wi + t["south"] + t["north"]
    He = Hi + t["floor"] + t["ceiling"]
    edges = [(f"{s}-EDGE-{d}", Li if d in "NS" else Wi, Le if d in "NS" else We)
             for s in ("FLR", "CLG") for d in "NSEW"]
    edges += [(f"VERT-{d}", Hi, He) for d in ("NE", "NW", "SE", "SW")]
    for lab, inner, outer in edges:
        # three pieces meet at every corner, where a cap goes: each piece stops short
        # of it at both ends
        inner, outer = max(inner - 2 * trim, 0), max(outer - 2 * trim, 0)
        cove_runs.append((lab + "-IN", "corner", inner))
        cove_runs.append((lab + "-OUT", "corner", outer))
        inside_run += inner
    cove_pieces, cove_bars, cove_bar_of = pack_bars(cove_runs)
    total_cove = sum(p[2] for p in cove_pieces)
    cove_rows = [[lab, round(ln, 1), cove_bar_of[lab]] for lab, _, ln in cove_pieces]
    cove_offcuts = [round(b["left"], 0) for b in cove_bars]
    seams += cove_runs

    # ---- BOM
    total_sheets = len(sheets) + full_count
    screws = math.ceil(total_hf / hf["screw_pitch"]) * 4 if hf["screw_pitch"] else 0
    sx, sy = m["sheet"]
    # a bolt goes through the inside and outside piece together: 2 per pitch interval per edge
    cove_screws = (math.ceil(inside_run / hf["screw_pitch"]) * 2
                   if hf["screw_pitch"] and cove_pieces else 0)
    bom = [
        ("Hardboard panel, steel-clad both faces", f"{sx} x {sy} mm", "per surface thickness", total_sheets, "sheets"),
        ("  - used whole (full panels)", "", "", full_count, "sheets"),
        ("  - used for cut pieces", "", "", len(sheets), "sheets"),
        ("Hat section", f"{hf['hat_width']} wide x {hf['hat_depth']} deep", f"{stock} mm stock", len(bars), "bars"),
        ("Flat section", f"{hf['flat_width']} wide", f"{stock} mm stock", len(bars), "bars"),
        ("Hat + flat total run (each)", "", "", round(total_hf / 1000, 2), "m"),
        ("Fasteners (est. 4 per pitch interval: 2 hat, 2 flat)", f"pitch {hf['screw_pitch']} mm", "", screws, "pcs"),
    ]
    leg = cfg["corner_cove"]["leg"]
    bom += [
        ("Corner cove (90 degree connector), inside + outside", f"{leg:g} x {leg:g} leg", f"{stock} mm stock",
         len(cove_bars), "bars"),
        ("Corner cove total run (inside + outside)", "", "", round(total_cove / 1000, 2), "m"),
        ("Corner cap (where 3 cove pieces meet), inside + outside", "", "", 16, "pcs"),
        ("Bolts, corner cove (est. 2 per pitch interval, through inside + outside)",
         f"pitch {hf['screw_pitch']} mm", "", cove_screws, "pcs"),
    ]
    thickness_rows = [(n, m["board_t"][n], round(m["t"][n], 2)) for n in SURFACES]

    # ---- summary
    ext = (m["L"] + m["t"]["west"] + m["t"]["east"], m["W"] + m["t"]["south"] + m["t"]["north"],
           m["H"] + m["t"]["floor"] + m["t"]["ceiling"])
    d = cfg.get("door")
    warnings = []   # pieces still under min_panel: only door cut-outs can cause these
    min_panel = cfg["min_panel"]
    if min_panel > 0:
        for n in SURFACES:
            door = m["surfaces"][n]["door"]
            for k, ((x0, y0, x1, y1), _) in enumerate(m["surfaces"][n]["pieces"], 1):
                if min(x1 - x0, y1 - y0) < min_panel - 0.01:
                    near = door and not (x1 < door[0] - 0.5 or x0 > door[2] + 0.5
                                         or y1 < door[1] - 0.5 or y0 > door[3] + 0.5)
                    warnings.append(f"{panel_id(n, k)} is {x1 - x0:.0f} x {y1 - y0:.0f} mm, under the "
                                    f"{min_panel:g} mm minimum" + (" (next to the door opening)" if near else ""))
    lines = [f"Internal : {m['L']} x {m['W']} x {m['H']} mm",
             f"External : {ext[0]:.1f} x {ext[1]:.1f} x {ext[2]:.1f} mm",
             f"Door     : {m['door']['wall']} wall, {d['width']} x {d['height']}, offset {d['offset']}" if m["door"] else "Door     : none",
             f"Panels   : {full_count} full + {len(cut_items)} cut pieces from {len(sheets)} sheets = {total_sheets} sheets",
             f"Hat/flat : {total_hf/1000:.2f} m each, {len(bars)} x {stock} mm bars each"]
    lines.append(f"Corner cove: {total_cove/1000:.2f} m, {len(cove_bars)} x {stock} mm bars")
    lines += [f"Warning  : {w}" for w in warnings]

    return dict(
        panel_rows=panel_rows, hatflat_rows=hatflat_rows, bom=bom,
        thickness_rows=thickness_rows, seams=seams, sheets=sheets, bars=bars,
        bar_count=len(bars), bar_offcuts=bar_offcuts, stock=stock,
        full_count=full_count, cut_count=len(cut_items), sheets_for_cuts=len(sheets),
        total_sheets=total_sheets, total_hf=total_hf, fasteners=screws, external=ext,
        cove_rows=cove_rows, cove_bar_count=len(cove_bars), cove_offcuts=cove_offcuts,
        total_cove=total_cove, cove_fasteners=cove_screws,
        warnings=warnings, summary_lines=lines, summary="\n".join(lines) + "\n")


# ---------------------------------------------------------------- 3D
def solids(m, explode=0.0):
    """Return list of (layer, label, (x0,y0,z0,x1,y1,z1)) boxes in chamber coordinates (mm).
    explode pushes each surface outward by that many mm (0 = assembled)."""
    t, L, W, H = m["t"], m["L"], m["W"], m["H"]
    cfg = m["cfg"]
    hf = cfg["hat_flat"]
    hw, hd, fw = hf["hat_width"], hf["hat_depth"], hf["flat_width"]
    ft = hf["flat_thickness"]
    out = []

    def to3d(n, u0, v0, u1, v1, d0, d1):
        """Map surface-local rect (u,v) and depth range d0..d1 (distance from INTERNAL
        face, outward positive) to a world box."""
        if n == "floor":
            return (-t["west"] + u0, -t["south"] + v0, -d1, -t["west"] + u1, -t["south"] + v1, -d0)
        if n == "ceiling":
            return (-t["west"] + u0, -t["south"] + v0, H + d0, -t["west"] + u1, -t["south"] + v1, H + d1)
        if n == "north":
            return (-t["west"] + u0, W + d0, v0, -t["west"] + u1, W + d1, v1)
        if n == "south":
            return (-t["west"] + u0, -d1, v0, -t["west"] + u1, -d0, v1)
        if n == "east":
            return (L + d0, u0, v0, L + d1, u1, v1)
        return (-d1, u0, v0, -d0, u1, v1)  # west

    shift = {"floor": (0, 0, -1), "ceiling": (0, 0, 1), "north": (0, 1, 0),
             "south": (0, -1, 0), "east": (1, 0, 0), "west": (-1, 0, 0)}
    for n in SURFACES:
        s = m["surfaces"][n]
        tn = m["t"][n]
        sx, sy, sz = (c * explode for c in shift[n])
        k = 0
        for (x0, y0, x1, y1), full in s["pieces"]:
            k += 1
            b = to3d(n, x0, y0, x1, y1, 0, tn)
            out.append((f"PANEL_{n.upper()}", panel_id(n, k),
                        (b[0] + sx, b[1] + sy, b[2] + sz, b[3] + sx, b[4] + sy, b[5] + sz)))
        for seam in s["seams"]:
            o, pos = seam[0], seam[1]
            a, b_ = seam_span(m, n, seam)
            if o == "V":
                hat = (pos - hw / 2, a, tn, pos + hw / 2, b_, tn + hd)
                flat = (pos - fw / 2, a, -ft, pos + fw / 2, b_, 0)
            else:
                hat = (a, pos - hw / 2, tn, b_, pos + hw / 2, tn + hd)
                flat = (a, pos - fw / 2, -ft, b_, pos + fw / 2, 0)
            for layer, r in (("HAT", hat), ("FLAT", flat)):
                bx = to3d(n, r[0], r[1], r[3], r[4], r[2], r[5])
                out.append((layer, n, (bx[0] + sx, bx[1] + sy, bx[2] + sz,
                                       bx[3] + sx, bx[4] + sy, bx[5] + sz)))
    out += cove_solids(m, explode)
    return out


def cove_solids(m, explode=0.0):
    """The 90 degree corner cove as two boxes (an L section) per piece, a pair on each
    of the 12 edges: one inside the chamber and one outside, with the panels between.
    Each leg is labelled with, and exploded with, the surface it lies against."""
    t, L, W, H = m["t"], m["L"], m["W"], m["H"]
    leg = m["cfg"]["corner_cove"]["leg"]
    trim = cove_end_trim(m["cfg"])
    ft = m["cfg"]["hat_flat"]["flat_thickness"]
    shift = {"floor": (0, 0, -1), "ceiling": (0, 0, 1), "north": (0, 1, 0),
             "south": (0, -1, 0), "east": (1, 0, 0), "west": (-1, 0, 0)}
    out = []

    def edge(axis, pos, dirs, run, along, faces):
        """pos = the two fixed coordinates, dirs = their +1/-1 directions away from the
        panels (the way the thickness builds up), run = (start, end) along `axis`,
        along = +1 if a leg runs along its face in the same direction (inside, towards
        the room) or -1 if it runs back the other way (outside, over the panel),
        faces = the surface whose face each of the two fixed coordinates belongs to."""
        others = [i for i in range(3) if i != axis]
        for j in (0, 1):     # leg j lies on the face perpendicular to axis others[1-j]
            lo, hi = [0.0] * 3, [0.0] * 3
            lo[axis], hi[axis] = run
            for i, p, d in zip(others, pos, dirs):
                ext, sign = (leg, along * d) if i == others[j] else (ft, d)
                lo[i], hi[i] = sorted((p, p + sign * ext))
            surf = faces[1 - j]
            sh = [c * explode for c in shift[surf]]
            out.append(("COVE", surf, tuple(c + sh[k % 3] for k, c in enumerate(lo + hi))))

    # per side: (corner coordinate, direction away from the panels, surface) at each end
    xs = {"in": ((0, 1, "west"), (L, -1, "east")), "out": ((-t["west"], -1, "west"), (L + t["east"], 1, "east"))}
    ys = {"in": ((0, 1, "south"), (W, -1, "north")), "out": ((-t["south"], -1, "south"), (W + t["north"], 1, "north"))}
    zs = {"in": ((0, 1, "floor"), (H, -1, "ceiling")), "out": ((-t["floor"], -1, "floor"), (H + t["ceiling"], 1, "ceiling"))}
    runs = {"in": ((0, L), (0, W), (0, H)),
            "out": ((-t["west"], L + t["east"]), (-t["south"], W + t["north"]),
                    (-t["floor"], H + t["ceiling"]))}
    # stop short of the corner caps (which are not drawn)
    runs = {k: tuple((a + trim, b - trim) for a, b in v) for k, v in runs.items()}
    for side, along in (("in", 1), ("out", -1)):
        rx, ry, rz = runs[side]
        for z, dz, sz in zs[side]:
            for y, dy, sy in ys[side]:
                edge(0, (y, z), (dy, dz), rx, along, (sy, sz))
            for x, dx, sx in xs[side]:
                edge(1, (x, z), (dx, dz), ry, along, (sx, sz))
        for x, dx, sx in xs[side]:
            for y, dy, sy in ys[side]:
                edge(2, (x, y), (dx, dy), rz, along, (sx, sy))
    return out


def box_faces(b):
    x0, y0, z0, x1, y1, z1 = b
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    idx = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (3, 0, 4, 7)]
    return [[v[i] for i in f] for f in idx]
