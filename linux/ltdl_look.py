"""How the launcher looks (Settings > Look): the same looks, colours and moving pattern as the Windows launcher
(launcher/Look.cs and MenuBackground.cs), and the same .ltdllook files. No window in here, so it can be tested without one."""
import colorsys
import json
import math
from pathlib import Path

import cairo

DEFAULT = {"Theme": "Island yellow", "Backdrop": "#FFC300", "Backdrop2": "#FF8A3D", "Pattern": "#FFB300", "Buttons": "#FFD94D", "Panels": "#FFF3CE",
           "Text": "auto", "Fill": "colour", "Picture": None, "PictureDim": 0, "ShowPattern": True, "Animate": True, "Direction": "up-left", "Speed": 100,
           "PatternSize": 100, "PatternStrength": 100, "Tilt": 10, "Font": "game", "TextSize": 100, "GamePointer": True, "Logo": True}
FILLS = [("colour", "One colour"), ("two", "Two colours"), ("picture", "A picture")]
DIRECTIONS = [("up-left", "Up and left (the game's)", -1, -1), ("up", "Up", 0, -1), ("up-right", "Up and right", 1, -1), ("right", "Right", 1, 0),
              ("down-right", "Down and right", 1, 1), ("down", "Down", 0, 1), ("down-left", "Down and left", -1, 1), ("left", "Left", -1, 0)]
_theme = lambda name, back, pattern, buttons, panels, **more: dict(DEFAULT, Theme=name, Backdrop=back, Pattern=pattern, Buttons=buttons, Panels=panels, **more)
THEMES = [dict(DEFAULT),
          _theme("Night", "#1D2233", "#2A3149", "#F2B84B", "#2B3042"), _theme("Charcoal", "#1B1B1B", "#2B2B2B", "#BDBDBD", "#2A2A2A"),
          _theme("Snow", "#E9ECEF", "#D9DEE3", "#C9D3DD", "#FAFBFC"), _theme("Ocean", "#2FA8E0", "#2498D0", "#7FD6F7", "#E6F6FD"),
          _theme("Mint", "#4CC9A0", "#3FBA91", "#9BE8C9", "#E9FAF3"), _theme("Sakura", "#FFA9C6", "#FF98BA", "#FFC4D8", "#FFF0F5"),
          _theme("Grape", "#8C6BD8", "#7E5CCB", "#C9B4F7", "#F3EDFF"), _theme("Tomato", "#EE5A47", "#E04B38", "#FFB25C", "#FFF1E6"),
          _theme("Sunset", "#FFB347", "#FFC871", "#FFCB6B", "#FFF2E5", Fill="two", Backdrop2="#E2568F")]
RANGES = {"PictureDim": (0, 80), "Speed": (10, 500), "PatternSize": (40, 300), "PatternStrength": (5, 100), "Tilt": (-180, 180), "TextSize": (80, 140)}


def colour(text):
    """"#FFC300" or "fc3" -> (r, g, b) from 0 to 1, or None."""
    t = text.strip().lstrip("#") if isinstance(text, str) else ""
    if len(t) == 3:
        t = "".join(c * 2 for c in t)
    if len(t) != 6 or any(c not in "0123456789abcdefABCDEF" for c in t):
        return None
    return tuple(int(t[i:i + 2], 16) / 255 for i in (0, 2, 4))


def hexed(c):
    return "#%02X%02X%02X" % tuple(round(max(0, min(1, x)) * 255) for x in c[:3])


def checked(look):
    """Every value in its range, unknown ones dropped: a look file may come from anybody."""
    look = look if isinstance(look, dict) else {}
    s = dict(DEFAULT)
    for k, standard in DEFAULT.items():
        v = look.get(k, standard)
        if k in RANGES:
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                s[k] = max(RANGES[k][0], min(RANGES[k][1], int(v)))
        elif isinstance(standard, bool):
            s[k] = v if isinstance(v, bool) else standard
        elif k in ("Pattern", "Text"):
            s[k] = hexed(colour(v)) if colour(v) else "auto"
        elif isinstance(standard, str) and standard.startswith("#"):
            s[k] = hexed(colour(v)) if colour(v) else standard
        elif k == "Picture":
            s[k] = v if isinstance(v, str) and v else None
        elif isinstance(v, str) and v.strip() and len(v) <= 100:
            s[k] = v
    s["Theme"] = s["Theme"][:40]
    s["Fill"] = s["Fill"] if s["Fill"] in [k for k, _ in FILLS] else "colour"
    s["Direction"] = s["Direction"] if s["Direction"] in [d[0] for d in DIRECTIONS] else "up-left"
    return s


def read(path):
    try:
        p = Path(path)
        return checked(json.loads(p.read_text(encoding="utf-8-sig"))) if p.stat().st_size < 100_000 else dict(DEFAULT)
    except (OSError, ValueError):
        return dict(DEFAULT)


def text(look):
    return json.dumps({k: v for k, v in look.items() if v is not None}, indent=2)


# ---------------------------------------------------------------- colours: Look.cs, LookTheme
DRAWN = {"Paper": ("#FFF3CE", 1, "Panels"), "Cream": ("#FFFBEB", 1, "Panels"), "Card": ("#FFFAE7", 1, "Panels"), "CardSoft": ("#FFF4C6", 0xEF / 255, "Panels"),
         "CardNote": ("#FFF8DD", 0xEF / 255, "Panels"), "Bar": ("#FFF1BA", 0xDF / 255, "Panels"), "Badge": ("#FFF2C0", 0xD9 / 255, "Panels"),
         "LogoGlow": ("#FFEB93", 0xCF / 255, "Panels"), "ScrollTrack": ("#FFE6A3", 1, "Panels"),
         "Gold": ("#FFD94D", 1, "Buttons"), "GoldSoft": ("#FFDF65", 1, "Buttons"), "GoldNote": ("#FFDF72", 1, "Buttons"), "Picked": ("#FFF0AC", 1, "Buttons"),
         "Edge": ("#D6A448", 1, "Buttons"), "EdgeStrong": ("#D58D13", 1, "Buttons"), "ButtonSide": ("#D48B29", 1, "Buttons"), "ButtonEdge": ("#D49B3F", 1, "Buttons"),
         "FieldEdge": ("#C98A2A", 1, "Buttons"), "Rim": ("#9A4B02", 1, "Buttons"), "PickedEdge": ("#CF6C00", 1, "Buttons"), "ScrollThumb": ("#E9972A", 1, "Buttons"),
         "ScrollEdge": ("#A95B07", 1, "Buttons"), "ChipEdge": ("#A86912", 1, "Buttons"), "Shade": ("#774715", 0x85 / 255, "Buttons")}
DARK, LIGHT = colour("#082840"), colour("#FBFAF6")


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a[:3], b[:3]))


def luminance(c):
    return sum(k * (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4) for k, x in zip((0.2126, 0.7152, 0.0722), c))


def contrast(a, b):
    x, y = luminance(a), luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def best(on):
    return DARK if contrast(DARK, on) >= contrast(LIGHT, on) else LIGHT


def hsl(c):
    h, l, s = colorsys.rgb_to_hls(*c[:3])
    return h * 360, s, l


def from_hsl(h, s, l):
    return colorsys.hls_to_rgb(h % 360 / 360, max(0, min(1, l)), max(0, min(1, s)))


def _carry(c, was, now):
    (h, s, l), (h0, s0, l0), (h1, s1, l1) = hsl(c), hsl(was), hsl(now)
    light = l1 + l - l0
    if l < l0 and light < 0.12:                                 # an edge darker than a dark colour would vanish: lighter instead
        light = l1 - (l - l0) * 0.7
    return from_hsl(h1 + h - h0, s1 if s0 <= 0 else min(1, s1 * s / s0), light)


def pattern_colour(look):
    if look["Pattern"] != "auto":
        return colour(look["Pattern"])
    h, s, l = hsl(colour(look["Backdrop"]))
    return from_hsl(h, s, l + 0.06 if l < 0.3 else l - 0.05)


def ink(look):
    return best(colour(look["Panels"])) if look["Text"] == "auto" else colour(look["Text"])


def colours(look, under=None):
    """Every colour of the window by name -> (r, g, b, alpha). under: the average colour of the background picture."""
    out = {}
    for key, (drawn, alpha, base) in DRAWN.items():
        c = colour(drawn)
        out[key] = (*(c if look[base] == DEFAULT[base] else _carry(c, colour(DEFAULT[base]), colour(look[base]))), alpha)
    if look["Buttons"] != DEFAULT["Buttons"] or look["Panels"] != DEFAULT["Panels"]:
        for key in ("Picked", "GoldNote"):                      # these carry the panels' text: a tint of the panel, light or dark like it
            out[key] = (*mix(out["Card"], out["Gold"], 0.3), 1)
    panels = colour(look["Panels"])
    behind = under or (mix(colour(look["Backdrop"]), colour(look["Backdrop2"]), 0.35) if look["Fill"] == "two" else colour(look["Backdrop"]))
    out["Ink"] = (*ink(look), 1)
    out["Muted"] = (*(colour("#51482F") if look["Text"] == "auto" and look["Panels"] == DEFAULT["Panels"] else mix(ink(look), panels, 0.25)), 1)
    out["GoldInk"] = (*best(out["Gold"][:3]), 1)
    out["BackInk"] = (*best(behind), 1)
    out["Orange"] = (*colour("#FF9A55" if luminance(panels) < 0.25 else "#D64B00"), 1)
    out["Problem"] = (*colour("#FFA085" if luminance(panels) < 0.25 else "#B03A1E"), 1)
    out["Wave"] = (*colour("#FFF5AE"), 0x69 / 255) if look["Buttons"] == DEFAULT["Buttons"] else (1, 1, 1, 0x4C / 255)
    out["Marks"] = (*(colour("#EDC262") if look["Buttons"] == DEFAULT["Buttons"] else out["Edge"][:3]), 0x75 / 255 * 0.24)
    return out


def from_colour(look, c):
    """A whole look out of one colour: the background takes it, everything else follows."""
    h, s, l = hsl(c)
    dark = luminance(c) < 0.12
    b = 0.68 if dark else 0.76                                  # blue and violet need to be lighter for the same dark writing
    while b < 0.92 and contrast(from_hsl(h, min(s, 0.85), b), DARK) < 6.5:
        b += 0.02
    return dict(look, Theme="My own", Fill="colour", Backdrop=hexed(c), Pattern="auto", Text="auto", Buttons=hexed(from_hsl(h, min(s, 0.85), b)),
                Panels=hexed(from_hsl(h, s * 0.6, min(l + 0.07, 0.24)) if dark else from_hsl(h, min(s, 0.8), 0.94)))


# ---------------------------------------------------------------- drawing: the shapes of App.xaml and MenuBackground.cs
PUFF = "M 23,2 C 43,-1 58,3 79,3 C 96,3 117,0 133,2 C 148,3 160,9 162,22 C 166,40 154,49 139,50 C 118,52 103,48 82,48 C 61,48 44,52 24,50 C 9,49 0,42 0,26 C 0,10 10,4 23,2 Z"
WAVES = "M0,6 Q10,-2 20,6 T40,6 T60,6 T80,6 L80,16 Q70,24 60,16 T40,16 T20,16 T0,16 Z M0,27 Q10,19 20,27 T40,27 T60,27 T80,27 L80,37 Q70,45 60,37 T40,37 T20,37 T0,37 Z"
MARKS = ("M 20,34 Q 37,32 43,53 T 66,67 M 98,135 Q 117,98 141,118 T 165,144 M 172,26 L 192,56 L 155,62 Z M 26,121 L 48,106 M 179,137 L 216,101 "
         "M 95,36 A 13,13 0 1 1 94,36 Z M 218,67 A 7,7 0 1 1 217,67 Z")
RIBBONS = ["M 92,96 L 92,236", "M 214,60 C 244,20 290,34 296,84 S 340,166 388,140", "M 500,74 L 566,30", "M 640,150 C 668,118 700,122 712,154",
           "M 470,250 C 500,220 520,276 552,246 S 604,268 628,238", "M 160,362 L 236,310", "M 316,430 C 346,470 398,470 420,424 S 470,350 520,372", "M 690,330 L 716,452",
           "M 70,520 C 104,494 118,548 152,522 S 206,540 226,508", "M 600,560 C 640,540 676,566 670,612", "M 330,622 L 404,686", "M 520,700 C 548,672 574,684 580,716"]
RINGS = [(404, 290, 46), (404, 290, 22), (180, 680, 46), (180, 680, 22), (610, 440, 17), (30, 330, 17), (446, 560, 17)]
BITS = ["M 610,60 L 652,40 L 646,88 Z", "M 238,214 L 290,226 L 252,264 Z", "M 250,420 L 212,450 L 258,466 Z", "M 690,690 L 738,676 L 726,726 Z",
        "M 60,420 A 40,40 0 0 1 138,420 Q 100,430 60,420 Z", "M 520,480 A 40,40 0 0 1 560,556 Q 526,524 520,480 Z"]


def path(cr, d):
    """The path language of XAML and SVG (the capital letters used above) as a cairo path."""
    words, i = "".join(" %s " % c if c.isalpha() else " " if c == "," else c for c in d).split(), 0
    x = y = cx = cy = 0.0
    last = ""

    def take(n):
        nonlocal i
        got = [float(w) for w in words[i:i + n]]
        i += n
        return got

    def quadratic(qx, qy, ex, ey):
        cr.curve_to(x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y), ex + 2 / 3 * (qx - ex), ey + 2 / 3 * (qy - ey), ex, ey)
    while i < len(words):
        if words[i].isalpha():
            op = words[i]
            i += 1
        if op == "Z":
            cr.close_path()
        elif op in "ML":
            nx, ny = take(2)
            (cr.move_to if op == "M" else cr.line_to)(nx, ny)
            x, y = nx, ny
        elif op in "CS":
            ax, ay = take(2) if op == "C" else (2 * x - cx, 2 * y - cy) if last in ("C", "S") else (x, y)
            bx, by, nx, ny = take(4)
            cr.curve_to(ax, ay, bx, by, nx, ny)
            x, y, cx, cy = nx, ny, bx, by
        elif op in "QT":
            cx, cy = take(2) if op == "Q" else (2 * x - cx, 2 * y - cy) if last in ("Q", "T") else (x, y)
            nx, ny = take(2)
            quadratic(cx, cy, nx, ny)
            x, y = nx, ny
        elif op == "A":                                         # circles only: rx = ry, no rotation
            r, _, _, large, sweep, nx, ny = take(7)
            half = math.hypot(nx - x, ny - y) / 2
            r = max(r, half)
            off = math.sqrt(max(0, r * r - half * half)) * (1 if large != sweep else -1)
            mx, my = (x + nx) / 2 + off * (y - ny) / (2 * half), (y + ny) / 2 + off * (nx - x) / (2 * half)
            (cr.arc if sweep else cr.arc_negative)(mx, my, r, math.atan2(y - my, x - mx), math.atan2(ny - my, nx - mx))
            x, y = nx, ny
        last = op


def _round(cr, width):
    cr.set_line_width(width)
    cr.set_line_cap(cairo.LineCap.ROUND)
    cr.set_line_join(cairo.LineJoin.ROUND)


def own_pattern(n=768):
    """The launcher's own confetti as a mask (no game file in it): each line a wide stroke with a narrower gap inside."""
    mask = cairo.ImageSurface(cairo.FORMAT_A8, n, n)
    cr = cairo.Context(mask)
    cr.set_operator(cairo.OPERATOR_SOURCE)
    for dx in (-n, 0, n):                                       # every shape also beyond the edges: the tile joins up with itself
        for dy in (-n, 0, n):
            cr.save()
            cr.translate(dx, dy)
            for d in RIBBONS:
                for width, alpha in ((34, 1), (16, 0)):
                    path(cr, d)
                    _round(cr, width)
                    cr.set_source_rgba(0, 0, 0, alpha)
                    cr.stroke()
            cr.set_source_rgba(0, 0, 0, 1)
            _round(cr, 9)
            for x, y, r in RINGS:
                cr.new_sub_path()
                cr.arc(x, y, r, 0, 2 * math.pi)
                cr.stroke()
            for d in BITS:
                path(cr, d)
                cr.stroke()
            cr.restore()
    return mask


def game_pattern(png):
    """The game's own pattern (taken from the player's own files, never shipped) as a mask, or None."""
    try:
        if Path(png).stat().st_size > 3_000_000:
            return None
        s = cairo.ImageSurface.create_from_png(str(png))
    except (OSError, cairo.Error, MemoryError):
        return None
    n = s.get_width()
    if n != s.get_height() or not 64 <= n <= 2048 or s.get_format() not in (cairo.FORMAT_RGB24, cairo.FORMAT_ARGB32):
        return None
    data, row, to = bytes(s.get_data()), s.get_stride(), cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_A8, n)
    grey = bytearray().join(data[y * row + 1:y * row + n * 4:4].ljust(to, b"\0") for y in range(n))
    return cairo.ImageSurface.create_for_data(grey, cairo.FORMAT_A8, n, n, to)


def coloured(mask, shown, c, strength):
    """The mask in one colour, near the size it is shown."""
    n = mask.get_width()
    shown = max(32, min(1536, int(shown)))
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, shown, shown)
    cr = cairo.Context(out)
    cr.scale(shown / n, shown / n)
    p = cairo.SurfacePattern(mask)
    p.set_extend(cairo.EXTEND_REPEAT)
    p.set_filter(cairo.FILTER_GOOD)
    cr.set_source_rgba(*c[:3], strength)
    cr.mask(p)
    out.flush()
    return out


def _puff(cr, x, y, w, h):
    """The wobbly button shape, stretched into a rectangle."""
    cr.new_path()
    path(cr, PUFF)
    x0, y0, x1, y1 = cr.path_extents()
    cr.new_path()
    cr.save()
    cr.translate(x, y)
    cr.scale(w / (x1 - x0), h / (y1 - y0))
    cr.translate(-x0, -y0)
    path(cr, PUFF)
    cr.restore()


def draw_button(w, h, scale, c, face="Cream", wave=False, hover=False, focus=False, pressed=False, enabled=True):
    """One button of the launcher as a picture of w by h (App.xaml's Button)."""
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(w * scale), math.ceil(h * scale))
    cr = cairo.Context(out)
    cr.scale(scale, scale)
    _puff(cr, 1, 4, w - 2, h - 4)
    cr.set_source_rgba(*colour("#724426"), 0.22)
    cr.fill()
    _puff(cr, 1, 2, w - 2, h - 3)
    cr.set_source_rgba(*c["ButtonSide"])
    cr.fill()
    top, tall = (4, h - 5) if pressed else (0, h - 4)
    plate = lambda inset: _puff(cr, 1 + inset, top + inset, w - 2 - 2 * inset, tall - 2 * inset)
    plate(0.75)
    cr.set_source_rgba(*(c[face] if enabled else (*colour("#D3CEC4"), 1)))
    cr.fill_preserve()
    if enabled and (wave or hover or focus):
        cr.save()
        cr.clip()
        for x in range(3, int(w), 80):
            for y in range(2, int(h), 42):
                cr.save()
                cr.translate(x, y)
                path(cr, WAVES)
                cr.restore()
        cr.set_source_rgba(*c["Wave"])
        cr.fill()
        cr.restore()
        plate(0.75)
    cr.set_line_width(1.5)
    cr.set_source_rgba(*(c["ButtonEdge"] if enabled else (*colour("#A39C90"), 1)))
    cr.stroke()
    if enabled and (hover or focus):
        plate(1.5)
        cr.set_line_width(3)
        cr.set_source_rgba(*c["Ink" if focus else "Rim"])
        cr.stroke()
    out.flush()
    return out


def draw_light(size, scale, c, face, sign, hover=False, pressed=False):
    """macOS: one of the window's three buttons, as a wobbly drop. sign: "close", "minimise", "full" (shown while the mouse is there)."""
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(size * scale), math.ceil(size * scale))
    cr = cairo.Context(out)
    cr.scale(scale, scale)
    side = tuple(x * 0.62 for x in colour(face))
    top, wide = 1.5 if pressed else 0, size - 1

    def drop(x, y, w, h):                                       # round, with the wobble of the puffy buttons
        points = []
        for i in range(48):
            a = i * math.tau / 48
            r = 1 + 0.035 * math.sin(3 * a + 0.7) + 0.02 * math.sin(2 * a)
            points.append((x + w / 2 * (1 + 0.95 * r * math.cos(a)), y + h / 2 * (1 + 0.95 * r * math.sin(a))))
        cr.move_to(*points[0])
        for p in points[1:]:
            cr.line_to(*p)
        cr.close_path()
    drop(0.5, 2.5, wide, size - 3)
    cr.set_source_rgba(*c["ButtonSide"])
    cr.fill()
    drop(0.5, top, wide, size - 3)
    cr.set_source_rgba(*c["Cream"])
    cr.fill()
    drop(2.5, top + 2, wide - 4, size - 7)
    cr.set_source_rgba(*colour(face), 1)
    cr.fill_preserve()
    cr.set_source_rgba(*side, 1)
    cr.set_line_width(1.2)
    cr.stroke()
    x, y, r = 0.5 + wide / 2, top + (size - 3) / 2, size * 0.15
    cr.set_line_width(2.1)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_source_rgba(*(v * 0.35 for v in colour(face)), 1)
    if hover and sign == "close":
        cr.move_to(x - r, y - r), cr.line_to(x + r, y + r), cr.move_to(x + r, y - r), cr.line_to(x - r, y + r), cr.stroke()
    elif hover and sign == "minimise":
        cr.move_to(x - r * 1.25, y), cr.line_to(x + r * 1.25, y), cr.stroke()
    elif hover:
        for d in (-1, 1):                                       # two small corners, as on every Mac
            cr.move_to(x + d * r * 1.25, y + d * r * 1.25), cr.line_to(x + d * r * 1.25, y - d * r * 0.55), cr.line_to(x - d * r * 0.55, y + d * r * 1.25), cr.close_path(), cr.fill()
    out.flush()
    return out


def draw_marks(c):
    """The faint squiggles on the big panels, as one tile."""
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, 235, 180)
    cr = cairo.Context(out)
    path(cr, MARKS)
    _round(cr, 6)
    cr.set_source_rgba(*c["Marks"])
    cr.stroke()
    out.flush()
    return out
