# kiln-edge: the test prints, made as G-code here (no slicer needed).
#
# Every file starts and ends the way Kiln OS's own slicer profiles do
# (kiln-orca "(Kiln)", Kiln Fire): the IFS tool map (IFS_MAP_TOOL, public),
# PRINT_START BED= EXTRUDER= TOOL=0 (heats, homes, levels as the printer is
# set up, loads the slot, purges at the purge box); with Happy Hare driving
# the IFS, PRINT_START without TOOL= (the slot is loaded before the print
# starts, service.load_first); on a printer with one filament and no
# changer, PRINT_START with the names its own macro takes for the two
# temperatures (service.start_names); with a strand whose spool has run out the
# slot's own tool (Job strand), the layer count for the
# screen, and PRINT_END. Before PRINT_END the slot's own pressure advance is
# put back (_KILN_EDGE_APPLY), since the pressure advance test changes it.
#
# Retractions are plain E moves. Only the retraction test prints with G10,
# G11 and SET_RETRACTION RETRACT_LENGTH= when the printer sets the saved
# retraction (the page's switch): then it tests what those prints will do,
# the printer's own retraction speeds with it.
#
# Each generator returns (gcode, layout): layout tells the page what is
# where on the bed, so it can draw the print and turn the pick (a line, a
# tile, a band) into the value.
#
# The AD5X's bed is 220 x 220 mm (X 0-220, Y 0-220 printable); every move
# here stays inside MARGIN of its edge, and of a round bed's edge.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import math
import re

from . import VERSION
from .materials import (FLOW_COARSE, FLOW_FINE_SPAN, FLOW_FINE_STEP,
                        RETRACT_FINE_SPAN, RETRACT_FINE_STEP, profile, steps,
                        temp_range)

# The tests are laid out on a 220 mm square; Job centre puts its middle on
# the middle of the printer's own bed (service.bed_centre).
BED = 220.0
BED_ROOM = 5       # °C kept under the bed's max_temp
MARGIN = 15.0
FILAMENT_AREA = math.pi * 0.875 * 0.875   # 1.75 mm filament
TRAVEL = 150.0                             # mm/s
Z_HOP = 0.4


class GcodeError(ValueError):
    pass


def line_width(nozzle):
    return round(nozzle * 1.125, 3)


def layer_height(nozzle):
    return round(min(max(nozzle * 0.5, 0.1), 0.5), 3)


def section(width, height):
    """A line's section in mm², as OrcaSlicer counts it: a rectangle with
    round ends. Orca's volumetric speed is this times the speed."""
    return (width - height) * height + math.pi * (height / 2.0) ** 2


def extrusion(length, width, height, flow=1.0):
    """E (mm of filament) for a line of section()."""
    return section(width, height) * length / FILAMENT_AREA * flow


def line_spacing(width, height):
    """How far apart OrcaSlicer lays side-by-side lines of this width and
    height (Flow::spacing): the round sides overlap, so the pitch is
    width - height * (1 - pi/4). At this pitch the section above times the
    line length fills exactly pitch x height, so a solid area gets one
    layer height of plastic per mm² at flow 1.0, as Orca's do; lines a
    full width apart would fill only spacing/width of it (about 90 % for
    a 0.4 mm nozzle)."""
    return width - height * (1.0 - math.pi / 4.0)


def material_word(material):
    """The material as a macro parameter: what would end or split the
    G-code line (quotes, # ; *) left out."""
    return re.sub(r"[^A-Za-z0-9+._/ -]+", "", str(material)).strip()


class Job:
    """What the test prints with. slot 1-4; material the slot's type;
    temp/bed °C (0: the family's); nozzle mm; values the results so far
    (pa, flow (1.0 = 100 %), retract, max_flow, temp); max_temp the hot
    end's; max_velocity the printer's (mm/s); title for the file's note;
    engine what drives the IFS ("ifs" Kiln's, "mmu" Happy Hare's), or
    "one": no changer, one filament; start: what that printer's PRINT_START
    calls the bed's and the nozzle's temperature;
    firmware_retraction: the retraction test uses G10/G11; strand: the
    slot is in the nozzle but empty at the IFS, print with what is left;
    radius: of a round bed (0: the 220 mm square)."""

    def __init__(self, slot, material, nozzle=0.4, temp=0, bed=0, values=None,
                 max_temp=300.0, max_velocity=600.0, title="", engine="ifs",
                 firmware_retraction=False, strand=False,
                 centre=(BED / 2, BED / 2), bed_max=0.0, start=("BED", "EXTRUDER"),
                 radius=0.0):
        if slot not in (1, 2, 3, 4):
            raise GcodeError("slot must be 1-4")
        if not 0.1 <= float(nozzle) <= 1.2:
            raise GcodeError("nozzle size %s mm is not one Kiln OS knows" % nozzle)
        self.slot = slot
        self.material = material or "PLA"
        self.prof = profile(self.material)
        self.nozzle = float(nozzle)
        self.values = dict(values or {})
        self.max_temp = float(max_temp)
        self.dx, self.dy = centre[0] - BED / 2, centre[1] - BED / 2
        self.radius = float(radius)
        self.max_velocity = float(max_velocity)
        t = self.values.get("temp") or temp or self.prof["temp"][0]
        self.temp = self.clamp_temp(t)
        self.bed = int(bed or self.prof["bed"])
        if bed_max:     # never at the bed's own limit: Klipper would stop
            self.bed = int(min(self.bed, float(bed_max) - BED_ROOM))
        self.title = title or self.material
        self.engine = engine
        self.start = start
        self.firmware_retraction = bool(firmware_retraction)
        self.strand = bool(strand)

    def clamp_temp(self, t):
        return int(min(max(float(t), 170.0), self.max_temp - 10))

    def safe_flow(self):
        """mm³/s the tests stay under: the tuned melt limit when there is
        one, else a third of the way up the family's sweep."""
        if self.values.get("max_flow"):
            return float(self.values["max_flow"]) * 0.8
        lo, hi, _ = self.prof["max_flow"]
        return lo + (hi - lo) / 3.0

    def retract(self):
        r = self.values.get("retract")
        if r is None:
            r = 1.0 if self.prof["family"] != "TPU" else 0.4
        return float(r)


class Writer:
    def __init__(self, job, test, layers):
        self.job = job
        self.out = []
        self.x = self.y = None
        self.z = 0.0
        self.retracted = False
        self.layer = 0
        self.hop = True   # off for the stringing towers: a hop hides strings
        self.g10 = False  # retract with G10/G11 (the retraction test)
        j = job
        self.add("; Kiln Edge %s: %s test, %s, %snozzle %s mm"
                 % (VERSION, test, j.title,
                    "" if j.engine == "one" else "slot %d, " % j.slot, j.nozzle))
        self.add("; kiln_edge: test=%s slot=%d material=%s" % (test, j.slot, j.material))
        # Kiln OS keeps the part fan off after the print for ABS and the like
        # (KILN_END_FAN); a PRINT_START that doesn't read it ignores it
        mat = ' MATERIAL="%s"' % material_word(j.material)
        if j.engine == "mmu":
            # Happy Hare: the page loaded the slot's gate before the start
            # (MMU_CHANGE_TOOL GATE=); no TOOL=, so the start loads nothing
            # and the user's tool map is left as it is
            self.add("PRINT_START BED=%d EXTRUDER=%d%s" % (j.bed, j.temp, mat))
        elif j.engine == "one":
            self.add("PRINT_START %s=%d %s=%d%s" % (j.start[0], j.bed, j.start[1], j.temp, mat))
        else:
            # IFS_MAP_TOOL refuses a slot that is empty at the IFS, except
            # for the tool whose own slot it is (T2 for slot 3); that slot
            # is in the nozzle, so PRINT_START loads nothing
            tool = j.slot - 1 if j.strand else 0
            self.add("IFS_MAP_TOOL TOOL=%d SLOT=%d" % (tool, j.slot))
            self.add("PRINT_START BED=%d EXTRUDER=%d TOOL=%d%s" % (j.bed, j.temp, tool, mat))
        self.add("SET_PRINT_STATS_INFO TOTAL_LAYER=%d" % layers)
        self.add("G90")
        self.add("M83")
        self.add("M106 S0")
        pa = j.values.get("pa")
        if pa is not None:
            self.add("SET_PRESSURE_ADVANCE ADVANCE=%.4f" % float(pa))

    def add(self, s):
        self.out.append(s)

    def check_xy(self, x, y):
        if not (MARGIN <= x <= BED - MARGIN and MARGIN <= y <= BED - MARGIN):
            raise GcodeError("move outside the bed: X%.2f Y%.2f" % (x, y))
        r = self.job.radius
        if r and math.hypot(x - BED / 2, y - BED / 2) > r - MARGIN:
            raise GcodeError("This test is too big for the printer's round bed (%.0f mm across)"
                             % (2 * r))

    def new_layer(self, z):
        self.layer += 1
        self.add("SET_PRINT_STATS_INFO CURRENT_LAYER=%d" % self.layer)
        self.z = round(z, 3)
        self.add("G1 Z%.3f F600" % self.z)

    def do_retract(self):
        r = self.job.retract()
        if self.g10 and not self.retracted:
            self.add("G10")
        elif not self.retracted and r > 0:
            self.add("G1 E-%.3f F%d" % (r, self.job.prof["retract_speed"] * 60))
        self.retracted = True

    def unretract(self):
        r = self.job.retract()
        if self.g10 and self.retracted:
            self.add("G11")
        elif self.retracted and r > 0:
            self.add("G1 E%.3f F%d" % (r, self.job.prof["retract_speed"] * 60))
        self.retracted = False

    def travel(self, x, y, retract=True):
        self.check_xy(x, y)
        if self.x is not None and math.hypot(x - self.x, y - self.y) < 0.01:
            return
        far = self.x is None or math.hypot(x - self.x, y - self.y) > 2.0
        if retract and far:
            self.do_retract()
            if self.hop:
                self.add("G1 Z%.3f F600" % (self.z + Z_HOP))
        self.add("G1 X%.3f Y%.3f F%d" % (x + self.job.dx, y + self.job.dy, TRAVEL * 60))
        if retract and far and self.hop:
            self.add("G1 Z%.3f F600" % self.z)
        self.x, self.y = x, y

    def extrude(self, x, y, width, height, speed, flow=1.0):
        self.check_xy(x, y)
        self.unretract()
        length = math.hypot(x - self.x, y - self.y)
        e = extrusion(length, width, height, flow)
        self.add("G1 X%.3f Y%.3f E%.5f F%d" % (x + self.job.dx, y + self.job.dy, e,
                                               int(speed * 60)))
        self.x, self.y = x, y

    def finish(self):
        if self.g10:
            # Klipper must not think the next print starts retracted
            self.unretract()
            self.g10 = False
        self.do_retract()
        self.add("M106 S0")
        # RESET=1: the lengths the retraction test set are not "by hand"
        self.add("_KILN_EDGE_APPLY CHANNEL=%d RESET=1" % self.job.slot)
        self.add("PRINT_END")
        return "\n".join(self.out) + "\n"


def capped_speed(job, width, height, wanted):
    """A speed no faster than the safe melt rate and the printer allow."""
    limit = job.safe_flow() / (width * height)
    return max(5.0, min(wanted, limit, job.max_velocity))


def rect_loop(w, x0, y0, x1, y1, width, height, speed, flow=1.0):
    w.travel(x0, y0)
    for x, y in ((x1, y0), (x1, y1), (x0, y1), (x0, y0)):
        w.extrude(x, y, width, height, speed, flow)


def fill_pitch(span, width, height):
    """(lines - 1, pitch) for a zigzag across span mm: Orca's line spacing,
    evened out so the first and last lines sit on the edges (as Orca's
    solid infill adjusts its spacing to the area)."""
    s = line_spacing(width, height)
    n = max(1, round(span / s))
    return n, span / n


def looped_fill(w, x0, y0, x1, y1, width, height, loop_speed, speed, flow,
                horizontal):
    """A solid square as Orca prints one: a loop on the outline, then
    zigzag fill one line spacing inside it."""
    rect_loop(w, x0, y0, x1, y1, width, height, loop_speed, flow)
    inset = line_spacing(width, height)
    solid_fill(w, x0 + inset, y0 + inset, x1 - inset, y1 - inset,
               width, height, speed, flow, horizontal)


def solid_fill(w, x0, y0, x1, y1, width, height, speed, flow, horizontal):
    """Zigzag lines one Orca line spacing apart (fill_pitch), from edge to
    edge of the rectangle."""
    if horizontal:
        n, pitch = fill_pitch(y1 - y0, width, height)
        for i in range(n + 1):
            y = y1 if i == n else y0 + i * pitch
            a, b = (x0, x1) if i % 2 == 0 else (x1, x0)
            if i == 0:
                w.travel(a, y)
            else:
                w.extrude(a, y, width, height, speed, flow)
            w.extrude(b, y, width, height, speed, flow)
    else:
        n, pitch = fill_pitch(x1 - x0, width, height)
        for i in range(n + 1):
            x = x1 if i == n else x0 + i * pitch
            a, b = (y0, y1) if i % 2 == 0 else (y1, y0)
            if i == 0:
                w.travel(x, a)
            else:
                w.extrude(x, a, width, height, speed, flow)
            w.extrude(x, b, width, height, speed, flow)


# ---------- pressure advance: lines, slow - fast - slow ----------

PA_EDGE = 2.0   # mm: the strip that joins the lines' right ends


def pa_edge(x1, width, height):
    """The centres (X) of the strip's lines, side by side, about PA_EDGE
    wide together. The first is half a line past the test lines' ends: they
    fuse with it, and nothing of it lies on them. The last is the frame's
    right side."""
    s = line_spacing(width, height)
    n = max(2, int(round((PA_EDGE - width) / s)) + 1)
    return [round(x1 + width / 2.0 + i * s, 3) for i in range(n)]


def pa_values(job, start=None, end=None, step=None):
    s, e, st = job.prof["pa"]
    s = s if start is None else start
    e = e if end is None else end
    st = st if step is None else step
    vals = steps(max(0.0, s), e, st)
    # never more lines than fit: a coarser step then
    while len(vals) > 31:
        st *= 2
        vals = steps(max(0.0, s), e, st)
    return vals


def pressure_advance(job, start=None, end=None, step=None):
    ks = pa_values(job, start, end, step)
    width = line_width(job.nozzle)
    height = layer_height(job.nozzle)
    # lines far enough apart to tell, all on the bed (with the frame)
    gap = round(min(max(4.0, width * 8), 160.0 / (len(ks) + 1)), 2)
    slow_v, fast_v = job.prof["pa_speed"]
    fast_v = capped_speed(job, width, height, fast_v)
    slow_v = min(slow_v, fast_v)
    x0, x1 = 60.0, 160.0
    slow_len = 20.0
    y_first = BED / 2 - gap * (len(ks) - 1) / 2.0
    w = Writer(job, "pressure_advance", 1)
    w.new_layer(height)
    w.add("SET_PRESSURE_ADVANCE ADVANCE=%.4f" % ks[0])
    # a frame first: primes the nozzle. Its right side is a strip that joins
    # the ends of all lines, so the test comes off the bed in one piece
    fy0, fy1 = y_first - gap, y_first + gap * len(ks)
    edge = pa_edge(x1, width, height)
    fx0, fx1 = x0 - 12, edge[-1]
    rect_loop(w, fx0, fy0, fx1, fy1, width, height, slow_v)
    inset = line_spacing(width, height)
    ends = (fy0 + inset, fy1 - inset)
    for i, x in enumerate(reversed(edge[:-1])):
        a, b = ends if i % 2 == 0 else ends[::-1]
        if i == 0:
            w.travel(x, a)
        else:
            w.extrude(x, a, width, height, slow_v)
        w.extrude(x, b, width, height, slow_v)
    w.add("M106 S%d" % job.prof["fan"])
    items = []
    for i, k in enumerate(ks):
        y = round(y_first + i * gap, 3)
        w.add("SET_PRESSURE_ADVANCE ADVANCE=%.4f" % k)
        w.travel(x0, y)
        w.extrude(x0 + slow_len, y, width, height, slow_v)
        w.extrude(x1 - slow_len, y, width, height, fast_v)
        w.extrude(x1, y, width, height, slow_v)
        if (i + 1) % 5 == 0:
            # a tick left of every fifth line, to count by; it starts at
            # the frame, so it comes off with it
            w.travel(fx0 + width / 2.0, y)
            w.extrude(x0 - 3, y, width, height, slow_v)
        items.append({"n": i + 1, "value": k, "y": y})
    layout = {"test": "pressure_advance", "kind": "lines", "items": items,
              "x": [x0, x1], "slow": [x0 + slow_len, x1 - slow_len],
              "speeds": [slow_v, fast_v], "frame": [fx0, fy0, fx1, fy1],
              "edge": [edge[0], edge[-1]], "ticks_every": 5}
    return w.finish(), layout


# ---------- flow: nine tiles ----------

def flow_values(centre=None):
    if centre is None:
        return steps(*FLOW_COARSE)
    c = float(centre)
    return steps(c - FLOW_FINE_SPAN, c + FLOW_FINE_SPAN, FLOW_FINE_STEP)


def flow(job, centre=None):
    vals = flow_values(centre)
    width = line_width(job.nozzle)
    height = layer_height(job.nozzle)
    layers = max(4, int(round(1.0 / height)))
    tile, gap = 22.0, 8.0
    cols = 3
    rows = int(math.ceil(len(vals) / float(cols)))
    total_w = cols * tile + (cols - 1) * gap
    total_h = rows * tile + (rows - 1) * gap
    ox, oy = BED / 2 - total_w / 2, BED / 2 - total_h / 2
    speed = capped_speed(job, width, height, 60.0)
    tiles = []
    for i, v in enumerate(vals):
        r, c = divmod(i, cols)
        # tile 1 front left, numbered left to right, front to back
        x0 = ox + c * (tile + gap)
        y0 = oy + r * (tile + gap)
        tiles.append({"n": i + 1, "value": v, "x": round(x0, 2), "y": round(y0, 2),
                      "size": tile})
    w = Writer(job, "flow", layers)
    for layer in range(layers):
        w.new_layer(height * (layer + 1))
        if layer == 1:
            w.add("M106 S%d" % job.prof["fan"])
        sp = min(speed, 30.0) if layer == 0 else speed
        for t in tiles:
            f = t["value"] / 100.0
            x0, y0 = t["x"], t["y"]
            x1, y1 = x0 + tile, y0 + tile
            looped_fill(w, x0, y0, x1, y1, width, height, sp * 0.7, sp, f,
                        horizontal=(layer % 2 == 0))
        if layer == 0:
            # a dot in front of tile 1 shows which corner is the start
            t = tiles[0]
            w.travel(t["x"], t["y"] - 4)
            w.extrude(t["x"] + 3, t["y"] - 4, width, height, sp * 0.7)
    layout = {"test": "flow", "kind": "tiles", "items": tiles, "cols": cols,
              "marker": "a short line in front of tile 1 (front left)"}
    return w.finish(), layout


# ---------- towers: temperature and retraction ----------

def _pillars(w, job, z_from, layers, height, width, speed, per_layer=None):
    """Two hollow square pillars 30 mm apart, two walls each; the travel
    between them shows stringing."""
    side = 10.0
    centres = ((BED / 2 - 15, BED / 2), (BED / 2 + 15, BED / 2))
    for i in range(layers):
        z = z_from + height * (i + 1)
        w.new_layer(z)
        if per_layer:
            per_layer(i, z)
        for cx, cy in centres:
            for ring in range(2):
                # side by side as Orca lays two walls: one line spacing
                h = side / 2 - ring * line_spacing(width, height)
                rect_loop(w, cx - h, cy - h, cx + h, cy + h, width, height, speed)


def _base(w, job, width, height, speed):
    """A solid base plate under both pillars (one layer)."""
    w.new_layer(height)
    x0, x1 = BED / 2 - 24, BED / 2 + 24
    y0, y1 = BED / 2 - 9, BED / 2 + 9
    looped_fill(w, x0, y0, x1, y1, width, height, min(speed, 25.0),
                min(speed, 30.0), 1.0, horizontal=True)
    return height


# The temperature tower, seen from the front (mm, X from the bed's centre):
#
#    ____                 ______________
#    \\  |                |    |====|    |   two solid layers: the lip's top,
#     \\ |                |    |    |    |   and the bridge from B to C
#      | |                |    |    |    |
#     A  -15      20      5  B  15 12 27 C 32
#
# A leans out to the left (45, then 55 degrees from upright) and starts
# again at its own width with every band; between A and B are the strings;
# B and C stand a short bridge apart. All of it prints without supports.
T_DEPTH = 10.0
T_A = (-25.0, -15.0)
T_B = (5.0, 15.0)
T_C = (27.0, 32.0)
T_LEAN = ((1.5, 45.0), (3.5, 55.0))  # (up to this height in the band, degrees)
T_MARK = 2.0             # how far every fifth band's mark on C stands out
T_LAYER_TIME = 6.0       # seconds: slower rather than hotter on small layers
T_OVERHANG_SPEED = 20.0
T_BRIDGE_SPEED = 25.0
T_BRIDGE_FAN = 204       # at least this while the bridge is laid


def lean(z):
    """How far A's left side stands out, z mm above the band's first layer."""
    out, below = 0.0, 0.0
    for top, angle in T_LEAN:
        out += max(0.0, min(z, top) - below) * math.tan(math.radians(angle))
        below = top
    return out


def _walls(w, box, width, height, speed, right=False, slow=()):
    """Two walls round box (x0, y0, x1, y1), the inner one first, so an
    overhanging outer one has something to hold on to. Each starts at the
    front left corner, or the front right one; slow: the sides ("left",
    "right") printed at T_OVERHANG_SPEED at most."""
    for ring in (1, 0):
        d = ring * line_spacing(width, height)
        x0, y0, x1, y1 = box[0] + d, box[1] + d, box[2] - d, box[3] - d
        path = [(x1, y0, ""), (x1, y1, "right"), (x0, y1, ""), (x0, y0, "left")]
        if right:
            w.travel(x1, y0)
            path = path[1:] + path[:1]
        else:
            w.travel(x0, y0)
        for x, y, side in path:
            w.extrude(x, y, width, height,
                      min(speed, T_OVERHANG_SPEED) if side and side in slow else speed)


def temperature(job, centre=None):
    temps = temp_range(job.material, job.max_temp, centre,
                       own=job.values.get("temp") or None)
    width = line_width(job.nozzle)
    height = layer_height(job.nozzle)
    band = 5.0
    per_band = int(round(band / height))
    job.temp = temps[0]
    speed = capped_speed(job, width, height, 40.0)
    fan = job.prof["fan"]
    mid = BED / 2
    y0, y1 = mid - T_DEPTH / 2, mid + T_DEPTH / 2
    ax0, ax1, bx0, bx1, cx0, cx1 = (mid + x for x in T_A + T_B + T_C)
    # walls no faster than T_LAYER_TIME a layer
    around = 2 * sum(2 * (b - a + T_DEPTH) for a, b in (T_A, T_B, T_C))
    speed = max(min(speed, around / T_LAYER_TIME), 5.0)
    w = Writer(job, "temperature", 1 + per_band * len(temps))
    w.new_layer(height)
    looped_fill(w, ax0 - lean(band) - 4, y0 - 4, cx1 + 4, y1 + 4, width, height,
                min(speed, 25.0), min(speed, 30.0), 1.0, horizontal=True)
    z = height
    w.hop = False
    w.add("M106 S%d" % fan)
    items = []
    for b, t in enumerate(temps):
        w.add("M104 S%d" % t)
        mark = (b + 1) % 5 == 0
        for i in range(per_band):
            w.new_layer(z + height * (i + 1))
            out = lean(i * height)
            left = ax0 - out
            right = cx1 + (min(T_MARK, i * height) if mark else 0.0)
            if i < per_band - 2:
                _walls(w, (left, y0, ax1, y1), width, height, speed, right=True,
                       slow=("left",))
                # (from B's right corner, so the way to C isn't along its wall)
                _walls(w, (bx0, y0, bx1, y1), width, height, speed, right=True)
                _walls(w, (cx0, y0, right, y1), width, height, speed,
                       slow=("right",) if mark else ())
                continue
            # two solid layers end the band: A's next one starts on them
            # further in; from B to C the first is the bridge
            v = min(speed, T_BRIDGE_SPEED)
            first = i == per_band - 2
            w.hop = True   # these travels end or start inside a solid layer
            if first and fan < T_BRIDGE_FAN:
                w.add("M106 S%d" % T_BRIDGE_FAN)
            looped_fill(w, left, y0, ax1, y1, width, height, v, v, 1.0,
                        horizontal=False)
            looped_fill(w, bx0, y0, right, y1, width, height, v, v, 1.0,
                        horizontal=True)
            if first and fan < T_BRIDGE_FAN:
                w.add("M106 S%d" % fan)
            w.hop = False
        items.append({"n": b + 1, "value": t, "z": [round(z, 2), round(z + per_band * height, 2)]})
        z += per_band * height
    layout = {"test": "temperature", "kind": "bands", "items": items,
              "band_mm": band, "base_mm": height, "order": "hottest at the bottom",
              "marks_every": 5}
    return w.finish(), layout


def retract_values(job, centre=None, start=None, end=None, step=None):
    """The bands' lengths: the family's sweep, or with centre= the finer
    pass around it (never below 0)."""
    if centre is not None:
        c = round(float(centre), 3)
        if not 0 <= c <= 10:
            raise GcodeError("retraction %s mm is outside 0-10" % centre)
        k = min(int(round(RETRACT_FINE_SPAN / RETRACT_FINE_STEP)),
                int((c + 1e-6) / RETRACT_FINE_STEP))
        return steps(c - k * RETRACT_FINE_STEP, c + RETRACT_FINE_SPAN, RETRACT_FINE_STEP)
    s, e, st = job.prof["retract"]
    return steps(s if start is None else start, e if end is None else end,
                 st if step is None else step)


def retraction(job, start=None, end=None, step=None, centre=None):
    vals = retract_values(job, centre, start, end, step)
    width = line_width(job.nozzle)
    height = layer_height(job.nozzle)
    band = 4.0
    per_band = int(round(band / height))
    speed = capped_speed(job, width, height, 40.0)
    w = Writer(job, "retraction", 1 + per_band * len(vals))
    z = _base(w, job, width, height, speed)
    w.hop = False
    w.g10 = job.firmware_retraction and not w.retracted
    w.add("M106 S%d" % job.prof["fan"])
    items = []
    for b, r in enumerate(vals):
        job.values["retract"] = r
        w.add("; retraction %.2f mm" % r)
        if w.g10:
            # only while not retracted: SET_RETRACTION makes Klipper forget
            # a G10, and the G11 after it would do nothing
            w.unretract()
            w.add("SET_RETRACTION RETRACT_LENGTH=%.3f" % r)
        _pillars(w, job, z, per_band, height, width, speed)
        items.append({"n": b + 1, "value": r, "z": [round(z, 2), round(z + per_band * height, 2)]})
        z += per_band * height
    w_g10 = w.g10
    layout = {"test": "retraction", "kind": "bands", "items": items,
              "band_mm": band, "base_mm": height, "order": "shortest at the bottom",
              "firmware": w_g10}
    return w.finish(), layout


# ---------- max volumetric speed: a single wall, faster each band ----------

def max_flow(job, start=None, end=None, step=None):
    s, e, st = job.prof["max_flow"]
    vals = steps(s if start is None else start, e if end is None else end,
                 st if step is None else step)
    width = round(job.nozzle * 1.2, 3)
    height = round(min(job.nozzle * 0.75, 0.6), 3)
    band = 3.0
    per_band = int(round(band / height))
    side = 50.0
    x0, y0 = BED / 2 - side / 2, BED / 2 - side / 2
    w = Writer(job, "max_flow", 1 + per_band * len(vals))
    base_h = layer_height(job.nozzle)
    bw = line_width(job.nozzle)
    w.new_layer(base_h)
    looped_fill(w, x0, y0, x0 + side, y0 + side, bw, base_h, 25.0, 35.0, 1.0,
                horizontal=True)
    w.add("M106 S%d" % job.prof["fan"])
    z = base_h
    items = []
    for b, q in enumerate(vals):
        # mm³/s as Orca counts it (section x speed), so the value saved
        # is the one Orca's max volumetric speed means
        v = q / section(width, height)
        capped = v > job.max_velocity
        v = min(v, job.max_velocity)
        w.add("; %.1f mm3/s: %.0f mm/s" % (q, v))
        for i in range(per_band):
            z += height
            w.new_layer(z)
            w.travel(x0, y0, retract=False)
            for x, y in ((x0 + side, y0), (x0 + side, y0 + side), (x0, y0 + side), (x0, y0)):
                w.extrude(x, y, width, height, v)
        items.append({"n": b + 1, "value": q, "speed": round(v), "capped": capped,
                      "z": [round(z - per_band * height, 2), round(z, 2)]})
    layout = {"test": "max_flow", "kind": "bands", "items": items, "band_mm": band,
              "base_mm": base_h, "order": "slowest at the bottom"}
    return w.finish(), layout


# ---------- first layer: one-layer tiles, each at its own Z offset ----------

# Offsets tried, added to the Z offset the print starts with (mm), the
# furthest from the bed first: + is further, - is closer.
Z_STEP = 0.0125
Z_DELTAS = tuple(round(i * Z_STEP, 4) for i in range(10, -7, -1))
Z_CLOSEST = 0.4   # never closer than this share of the first layer's height


def z_deltas(height):
    """The tried offsets for a first layer of height mm: Z_DELTAS, the
    closer ones clamped at -Z_CLOSEST x height (a thin first layer would
    have the nozzle scrape the bed), repeats dropped. (deltas, clamp or
    None). A value less than half a step from the clamp gives way to it."""
    floor = -round(Z_CLOSEST * height, 3)
    out, clamped = [], None
    for d in Z_DELTAS:
        if d < floor:
            d, clamped = floor, floor
            if out and out[-1] != d and out[-1] - d < Z_STEP / 2:
                out.pop()
        if d not in out:
            out.append(d)
    return out, clamped


def first_layer(job):
    """Seventeen 12 x 25 mm tiles, one layer each. Each is printed at the print's
    own Z offset (the saved one, as PRINT_START applied it: recorded with
    _KILN_EDGE_Z RECORD=1 before the first) plus its delta, set with
    SET_GCODE_OFFSET Z= MOVE=0 through _KILN_EDGE_Z (in a print, Kiln
    applies a Z= for that print only, never saves it; PRINT_END puts the
    saved one back)."""
    width = line_width(job.nozzle)
    height = layer_height(job.nozzle)
    deltas, clamped = z_deltas(height)
    wide, tile, gap = 12.0, 25.0, 8.0
    cols = 6
    rows = int(math.ceil(len(deltas) / float(cols)))
    total_w = cols * wide + (cols - 1) * gap
    total_h = rows * tile + (rows - 1) * gap
    ox, oy = BED / 2 - total_w / 2, BED / 2 - total_h / 2
    speed = capped_speed(job, width, height, 30.0)
    tiles = []
    for i, d in enumerate(deltas):
        r, c = divmod(i, cols)
        # tile 1 front left, numbered left to right, front to back
        tiles.append({"n": i + 1, "value": d, "x": round(ox + c * (wide + gap), 2),
                      "y": round(oy + r * (tile + gap), 2), "size": tile,
                      "width": wide})
    w = Writer(job, "first_layer", 1)
    w.new_layer(height)
    w.add("_KILN_EDGE_Z RECORD=1")
    for t in tiles:
        x0, y0 = t["x"], t["y"]
        x1, y1 = x0 + wide, y0 + tile
        w.add("; tile %d: Z offset %+.4f mm" % (t["n"], t["value"]))
        w.add('RESPOND MSG="Kiln Edge first layer: tile %d of %d, Z offset %+.4f mm"'
              % (t["n"], len(tiles), t["value"]))
        w.add("_KILN_EDGE_Z DELTA=%.4f" % t["value"])
        # a far travel (tiles are 8 mm apart): up, across, down to the
        # layer; its Z moves are the ones that apply the new offset
        w.travel(x0, y0)
        looped_fill(w, x0, y0, x1, y1, width, height, speed * 0.7, speed, 1.0,
                    horizontal=False)
        if t["n"] == 1:
            # a short line in front of tile 1 shows which corner is the start
            w.travel(x0, y0 - 4)
            w.extrude(x0 + 3, y0 - 4, width, height, speed * 0.7)
    layout = {"test": "first_layer", "kind": "tiles", "items": tiles, "cols": cols,
              "layer_height": height, "order": "furthest from the bed first",
              "marker": "a short line in front of tile 1 (front left)",
              "clamped": clamped,
              "note": ("The closest tile is held at %.3f mm: %d %% of the %.2f mm "
                       "first layer." % (clamped, Z_CLOSEST * 100, height))
              if clamped is not None else ""}
    return w.finish(), layout


GENERATORS = {
    "first_layer": first_layer,
    "temperature": temperature,
    "pressure_advance": pressure_advance,
    "flow": flow,
    "retraction": retraction,
    "max_flow": max_flow,
}


START_MM = 40.0   # the print start's prime line and pull-backs, rounded up


def filament_used(text):
    """The filament a test needs (mm): what its lines push out, and the
    print start."""
    return START_MM + sum(float(e) for e in re.findall(
        r"^G1 X\S+ Y\S+ E([\d.]+)", text, re.M))


def make(test, job, **kw):
    if test not in GENERATORS:
        raise GcodeError("unknown test %r" % test)
    return GENERATORS[test](job, **kw)
