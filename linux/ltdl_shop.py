"""The Marketplace page for Linux and macOS: the shop, a page for every mod, signing in, uploading, one's own mods and (for admins) the
mods that wait for a yes. The same as launcher/MainWindow.Market.cs and MainWindow.MarketDesk.cs; the web side is ltdl_market.py."""
import hashlib
import math
import os
from pathlib import Path
import queue
import re
import threading
import time

import cairo
import gi
gi.require_version("Gsk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

import ltdl_core as core  # noqa: E402
import ltdl_look as L  # noqa: E402
import ltdl_market as market  # noqa: E402
from ltdl_pads import soon  # noqa: E402

START, CENTER, END, FILL = Gtk.Align.START, Gtk.Align.CENTER, Gtk.Align.END, Gtk.Align.FILL
MONTHS = "January February March April May June July August September October November December".split()
MOD_FILES, PICTURES = ("LTDLauncher mods", ["*.ltdlmod"]), ("Pictures", ["*.png", "*.jpg", "*.jpeg", "*.PNG", "*.JPG", "*.JPEG"])
INK = L.colour("#082840")

# a colour and a small shape for each category (24 x 24, filled). The shapes are our own.
KINDS = {
    "All": ("#FFE9A8", "M5,3 H9 A2,2 0 0 1 11,5 V9 A2,2 0 0 1 9,11 H5 A2,2 0 0 1 3,9 V5 A2,2 0 0 1 5,3 Z M15,3 H19 A2,2 0 0 1 21,5 V9 A2,2 0 0 1 19,11 H15 A2,2 0 0 1 13,9 V5 A2,2 0 0 1 15,3 Z M5,13 H9 A2,2 0 0 1 11,15 V19 A2,2 0 0 1 9,21 H5 A2,2 0 0 1 3,19 V15 A2,2 0 0 1 5,13 Z M15,13 H19 A2,2 0 0 1 21,15 V19 A2,2 0 0 1 19,21 H15 A2,2 0 0 1 13,19 V15 A2,2 0 0 1 15,13 Z"),
    "Miis": ("#FFA3BE", "M12,2.5 A5,5 0 1 1 11.99,2.5 Z M3.5,21.5 C3.5,15.5 7.5,13.8 12,13.8 C16.5,13.8 20.5,15.5 20.5,21.5 Z"),
    "Clothes": ("#C3B0F7", "M8.2,3 L2.5,6 L4.6,11.4 L7,10.4 V20 A1.2,1.2 0 0 0 8.2,21.2 H15.8 A1.2,1.2 0 0 0 17,20 V10.4 L19.4,11.4 L21.5,6 L15.8,3 C15,6.3 9,6.3 8.2,3 Z"),
    "Island": ("#8FDB9D", "M1.5,20.5 C4,13.5 9.5,12.5 12.5,16 C15,13 20,14 22.5,20.5 Z M12.2,13.2 C12.6,10.5 12.2,9 11.4,7.6 C9.4,6.8 7.4,7.4 6.4,9.6 C5.6,6.4 8,4.6 10.6,5.2 C10.2,3.4 11.6,2.2 13.6,2.6 C12.8,3.4 12.6,4.2 12.9,4.9 C15.4,3.4 18.2,4.8 18.4,8 C16.8,6.4 15,6.2 13.4,7.2 C14.4,9 14.6,11 14.2,13.4 Z"),
    "Items": ("#FF9E8A", "M3,7.5 H21 V11.8 H3 Z M4.5,13 H11.2 V21.5 H6 A1.5,1.5 0 0 1 4.5,20 Z M12.8,13 H19.5 V20 A1.5,1.5 0 0 1 18,21.5 H12.8 Z M12,7.2 C7,7.4 5.4,2.4 8.4,2.2 C10.8,2 11.8,5 12,7.2 C12.2,5 13.2,2 15.6,2.2 C18.6,2.4 17,7.4 12,7.2 Z"),
    "Buildings": ("#E8C39A", "M12,2.5 L22.5,11.5 H19.5 V20 A1.5,1.5 0 0 1 18,21.5 H14.2 V15 H9.8 V21.5 H6 A1.5,1.5 0 0 1 4.5,20 V11.5 H1.5 Z"),
    "Gameplay": ("#FFBB63", "M12,2 L14.9,8.4 L21.9,9.2 L16.7,13.9 L18.1,20.8 L12,17.3 L5.9,20.8 L7.3,13.9 L2.1,9.2 L9.1,8.4 Z"),
    "Sounds": ("#86D2F2", "M9,4.6 L20.5,2.4 V15.6 A3.2,2.8 0 1 1 18,12.9 V7.4 L11.5,8.7 V18.4 A3.2,2.8 0 1 1 9,15.7 Z"),
    "Menus & text": ("#FFE27A", "M4.5,3 H19.5 A2.5,2.5 0 0 1 22,5.5 V13.5 A2.5,2.5 0 0 1 19.5,16 H12.5 L7,21 V16 H4.5 A2.5,2.5 0 0 1 2,13.5 V5.5 A2.5,2.5 0 0 1 4.5,3 Z"),
    "Whole game": ("#9FD8CC", "M10,2 C10.6,7.4 12.6,9.4 18,10 C12.6,10.6 10.6,12.6 10,18 C9.4,12.6 7.4,10.6 2,10 C7.4,9.4 9.4,7.4 10,2 Z M18.5,13.5 C18.8,16.4 19.6,17.2 22.5,17.5 C19.6,17.8 18.8,18.6 18.5,21.5 C18.2,18.6 17.4,17.8 14.5,17.5 C17.4,17.2 18.2,16.4 18.5,13.5 Z"),
    "Other": ("#D8D0BC", "M5,9.5 A2.5,2.5 0 1 1 4.99,9.5 Z M12,9.5 A2.5,2.5 0 1 1 11.99,9.5 Z M19,9.5 A2.5,2.5 0 1 1 18.99,9.5 Z")}
NUMBER = {k: i for i, k in enumerate(KINDS)}

CSS = """
.panel.shop { border-radius: 0 0 34px 34px; padding-top: 49px; }
button.modcard { background: $Card; color: $Ink; border: 1.5px solid $Edge; border-radius: 18px; padding: 0; box-shadow: 0 3px 0 $Shade; font-weight: normal; }
button.modcard:hover { background: $Picked; border-color: $PickedEdge; } button.modcard:focus-visible, button.thumb:focus-visible, button.shelf:focus-visible { outline: 3px solid $Ink; outline-offset: 1px; }
button.thumb { background: none; border: 3px solid $Edge; border-radius: 13px; padding: 0; min-height: 0; min-width: 0; box-shadow: none; } button.thumb.on { border-color: $PickedEdge; }
button.shelf { background: $Cream; color: $Ink; border: 1.5px solid $Edge; border-radius: 17px; padding: 3px 8px; min-height: 28px; box-shadow: none; font-size: 14px; font-weight: bold; } button.shelf:hover, button.shelf.on { border-color: $PickedEdge; } button.shelf.on { color: #082840; }
.kind { color: #082840; font-size: 12px; font-weight: bold; padding: 4px 10px 3px 9px; } .kind.onpicture { border-radius: 0 11px 0 0; } .kind.alone { border-radius: 12px; font-size: 13px; padding: 5px 11px; }
.ai { background: $Cream; color: $Ink; font-size: 12px; font-weight: bold; padding: 4px 9px 3px 11px; border-radius: 11px 0 0 0; } .ai.alone { border: 1.2px solid $Edge; border-radius: 12px; font-size: 13px; padding: 4px 10px; }
.featured { background: $Gold; color: $GoldInk; border: 1.5px solid $ButtonEdge; border-radius: 13px; padding: 4px 13px; font-size: 14px; font-weight: bold; }
.field { background: $Cream; border: 1.5px solid $FieldEdge; border-radius: 9px; } .field:focus-within { border-color: $Ink; } textview, textview text { background: transparent; color: $Ink; font-size: 15px; } .field textview:focus-visible { outline: none; }
""" + "".join(".kind%d, button.shelf.kind%d { background: %s; }\n" % (NUMBER[k], NUMBER[k], c) for k, (c, _) in KINDS.items())


# ---------------------------------------------------------------- drawing
def arc(cr, x1, y1, rx, ry, large, sweep, x2, y2):
    """An upright arc from one point to another, as SVG writes it (A rx,ry 0 large sweep x,y)."""
    dx, dy = (x1 - x2) / 2 / rx, (y1 - y2) / 2 / ry
    d = math.hypot(dx, dy)
    if d > 1:
        rx, ry, dx, dy, d = rx * d, ry * d, dx / d, dy / d, 1
    k = (math.sqrt(max(0, 1 / (d * d) - 1)) if d else 0) * (-1 if large == sweep else 1)
    cx, cy = k * dy, -k * dx                                    # the middle, on a circle of size 1 around the middle of both points
    a, b = math.atan2(dy - cy, dx - cx), math.atan2(-dy - cy, -dx - cx)
    cr.save()
    cr.translate((x1 + x2) / 2 + cx * rx, (y1 + y2) / 2 + cy * ry)
    cr.scale(rx, ry)
    (cr.arc if sweep else cr.arc_negative)(0, 0, 1, a, b)
    cr.restore()


def shape(cr, kind, w, h, colour, alpha=1):
    """A category's shape, filled, in the middle of w x h."""
    size = min(w, h)
    cr.save()
    cr.translate((w - size) / 2, (h - size) / 2)
    cr.scale(size / 24, size / 24)
    x = y = 0
    for op, numbers in re.findall(r"([A-Z])([^A-Z]*)", KINDS[kind][1]):
        n = [float(v) for v in re.findall(r"-?[0-9.]+", numbers)]
        if op == "M":
            cr.move_to(*n)
        elif op == "Z":
            cr.close_path()
            continue
        elif op == "C":
            for i in range(0, len(n), 6):
                cr.curve_to(*n[i:i + 6])
        elif op == "A":
            arc(cr, x, y, n[0], n[1], n[3] > 0, n[4] > 0, n[5], n[6])
        else:
            n = [n[0], y] if op == "H" else [x, n[0]] if op == "V" else n
            cr.line_to(*n)
        x, y = n[-2:]
    cr.set_source_rgba(*colour[:3], alpha)
    cr.fill()
    cr.restore()


def read_picture(data, wide):
    """A picture as a texture, never wider than that; None when it is none, or so big that it would fill the memory."""
    size = market.picture_size(data or b"")
    if not size or not 0 < size[0] * size[1] <= 40_000_000:
        return None
    try:
        p = GdkPixbuf.Pixbuf.new_from_stream_at_scale(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)), min(wide, size[0]), -1, True, None)
        alpha, kind = p.get_has_alpha(), Gdk.MemoryFormat
        return Gdk.MemoryTexture.new(p.get_width(), p.get_height(), kind.R8G8B8A8 if alpha else kind.R8G8B8, p.read_pixel_bytes(), p.get_rowstride())
    except GLib.Error:
        return None


class Shot(Gtk.Widget):
    """A mod's picture, always 16:9 with round corners. Without a picture: its category's colour and shape."""
    __gtype_name__ = "LtdlShot"

    def __init__(self, kind, wide=320, corners=(14, 14, 14, 14), fixed=False):
        super().__init__(can_target=False, hexpand=not fixed)
        self.kind, self.wide, self.corners, self.fixed, self.picture = kind, wide, corners, fixed, None

    def show_picture(self, texture):
        self.picture = texture
        self.queue_draw()

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, way, across):
        if way == Gtk.Orientation.HORIZONTAL:
            return self.wide if self.fixed else 120, self.wide, -1, -1
        h = (across if across > 0 else self.wide) * 9 // 16
        return h, h, -1, -1

    def do_snapshot(self, snapshot):
        w, h, zoom = self.get_width(), self.get_height(), self.get_scale_factor()
        if w < 8 or h < 8:
            return
        space = Graphene.Rect().init(0, 0, w, h)
        box = Gsk.RoundedRect()
        box.init(space, *(Graphene.Size().init(c, c) for c in self.corners))
        snapshot.push_rounded_clip(box)
        back = Gdk.RGBA()
        back.parse(KINDS[self.kind][0])
        snapshot.append_color(back, space)
        p = self.picture
        if p:
            k = max(w / p.get_width(), h / p.get_height())
            pw, ph = p.get_width() * k, p.get_height() * k
            snapshot.append_texture(p, Graphene.Rect().init((w - pw) / 2, (h - ph) / 2, pw, ph))
        else:
            size = h // 2
            s = cairo.ImageSurface(cairo.FORMAT_ARGB32, size * zoom, size * zoom)
            cr = cairo.Context(s)
            cr.scale(zoom, zoom)
            shape(cr, self.kind, size, size, (1, 1, 1), .55)
            snapshot.append_texture(Shop.ui.texture(s), Graphene.Rect().init((w - size) / 2, (h - size) / 2, size, size))
        snapshot.pop()


class Awning(Gtk.Widget):
    """The shop's striped awning in the look's own colours. Always an odd number of stripes, so both ends match."""
    __gtype_name__ = "LtdlAwning"

    def __init__(self):
        super().__init__(can_target=False, hexpand=True, valign=START)

    def do_measure(self, way, _across):
        return (56, 56, -1, -1) if way == Gtk.Orientation.VERTICAL else (40, 40, -1, -1)

    def do_snapshot(self, snapshot):
        w, h, zoom, c = self.get_width(), self.get_height(), self.get_scale_factor(), Shop.ui.Look.colours
        if w < 40:
            return
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * zoom, h * zoom)
        cr = cairo.Context(s)
        cr.scale(zoom, zoom)
        count = max(3, round(w / 46)) | 1
        each, slant = w / count, 13
        drop = min(each / 2, h * .4)
        top = lambda x: slant + x * (w - 2 * slant) / w         # the cloth leans towards you: narrower at the top than at the hem
        for shadow in (True, False):
            for i in range(count):
                left, right, y = i * each + 1, (i + 1) * each - 1, 5 if shadow else 1
                cr.move_to(top(left), y)
                cr.line_to(top(right), y)
                cr.line_to(right, y + h - 6 - drop)
                cr.save()
                cr.translate((left + right) / 2, y + h - 6 - drop)
                cr.scale((right - left) / 2, drop)
                cr.arc(0, 0, 1, 0, math.pi)
                cr.restore()
                cr.close_path()
                cr.set_source_rgba(*((64 / 255, 34 / 255, 8 / 255, .19) if shadow else c["Cream" if i % 2 else "ScrollThumb"]))
                if shadow:
                    cr.fill()
                    continue
                cr.fill_preserve()
                cr.set_line_width(1.5)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.set_source_rgba(*c["ButtonEdge"])
                cr.stroke()
        snapshot.append_texture(Shop.ui.texture(s), Graphene.Rect().init(0, 0, w, h))


# ---------------------------------------------------------------- the page
class Shop:
    ui = None                                                   # ltdl_window, with its buttons, boxes and labels

    def __init__(self, launcher, ui):
        Shop.ui, self.l = ui, launcher
        site, folder = market.find()
        self.server = market.Server(site, folder) if site.list else None
        self.list, self.read, self.reading, self.at, self.page, self.stop = None, 0, False, "front", 0, threading.Event()
        self.shelf, self.search, self.order, self.was = market.ALL, "", 0, (None, 0)
        self.admin, self.likes, self.draft = False, None, market.Offer()
        self.pictures, self.asked = {}, queue.LifoQueue()       # the newest wish first: that is the page being looked at
        self.body = ui.box(margin_top=10, margin_bottom=14, margin_start=6, margin_end=12)
        self.view = ui.page(self.body, 1040)
        self.say_soon()
        if self.server:
            for _ in range(3):
                threading.Thread(target=self.fetch, daemon=True).start()

    def say_soon(self, title="Coming soon", words="A place to find, install and share mods, right here in the launcher.", more="Until it opens: get a mod's .ltdlmod file, then use Install on the Installed page."):
        u = self.ui
        u.empty(self.body)
        self.body.append(u.Clamp(u.box(u.label("Marketplace", "title", align=CENTER, wrap=False), u.label(title, "soon", align=CENTER, wrap=False, margin_top=14, margin_bottom=14), u.label(words, align=CENTER, hexpand=True),
                                       *([u.label(more, "note", align=CENTER, hexpand=True, margin_top=8)] if more else []), classes=["panel"], margin_top=90), 560))

    def open(self):
        """Every time the page is shown; a new look at the list every two minutes."""
        if not self.server:
            return
        if self.list:
            self.front()
        if self.reading or time.monotonic() - self.read < 120 and self.list:
            return
        self.reading = True
        if not self.list:
            self.say_soon("One moment...", "", "")

        def done(news):
            self.reading = False
            if news and not (self.list and self.at != "front"):     # (somebody who looks at a mod or writes an upload is not pulled away from it)
                changed = not self.list or news.mods != self.list.mods or news.featured != self.list.featured
                self.list, self.read = news, time.monotonic()
                if self.shelf not in news.shelves():
                    self.shelf = market.ALL
                if changed:
                    self.front()
            elif not self.list:
                self.say_soon("No connection", "The marketplace cannot be reached right now. Check your internet and open this page again.", "")
        self.later(self.server.read_list, done, always=True)

    def later(self, fn, done, failed=None, always=False):
        """fn in a thread, then done(its result) here, unless another page is open by then."""
        now = self.page

        def finish(result, problem):
            if always or now == self.page:
                if problem and failed:
                    failed(problem)
                elif not problem:
                    done(result)
            return False

        def run():
            result = problem = None
            try:
                result = fn()
            except (core.Problem, market.Stopped) as e:
                problem = e
            except Exception as e:                              # noqa: BLE001 (shown to the player, never lost)
                problem = core.Problem("%s: %s" % (type(e).__name__, e))
            soon(finish, result, problem)
        threading.Thread(target=run, daemon=True).start()

    # ---- pictures
    def fetch(self):
        while True:
            name, wide, show = self.asked.get()
            p = self.pictures.get((name, wide)) or read_picture(self.server.picture(name), wide)
            if p:                                               # (without internet it is asked for again the next time)
                self.pictures[name, wide] = p
                soon(lambda show=show, p=p: show(p) and False)

    def want(self, name, wide, show):
        if (name, wide) in self.pictures:
            show(self.pictures[name, wide])
        else:
            self.asked.put((name, wide, show))

    def first_picture(self, m, shot, wide=900):
        if m.pictures:
            self.want(m.pictures[0], wide, shot.show_picture)
        return shot

    # ---- small pieces
    def kind_tag(self, kind, where):
        u = self.ui
        return u.box(u.Paint(13, 13, lambda cr, w, h: shape(cr, kind, w, h, INK)), u.label(kind, wrap=False, valign=CENTER), across=True, gap=6, classes=["kind", "kind%d" % NUMBER[kind], where], halign=START, valign=END)

    def framed(self, m, shot):
        """The picture with its category and, when its maker said so, "Made with AI" in the corners."""
        over = Gtk.Overlay(child=shot)
        over.add_overlay(self.kind_tag(m.category, "onpicture"))
        if m.ai:
            tag = self.ui.label("Made with AI", "ai", wrap=False, valign=END)
            tag.set_halign(END)
            over.add_overlay(tag)
        return over

    def installed(self, m):
        return next((x for x in getattr(self.l, "mods", []) if x.id.lower() == m.id.lower()), None)

    def card(self, m):
        u = self.ui
        words = u.box(u.label(m.name, "label", max_width_chars=22), *([u.label("by " + m.author, "hint", wrap=False, max_width_chars=26, ellipsize=Pango.EllipsizeMode.END)] if m.author else []),
                      u.label(m.short, "note", max_width_chars=26, lines=3, ellipsize=Pango.EllipsizeMode.END, margin_top=5), vexpand=True, margin_start=14, margin_end=14, margin_top=9)
        foot = u.box(u.label(market.downloads_text(m.downloads), "hint", wrap=False, hexpand=True), *([u.label("\u2713 Installed", "hint", "bold", wrap=False)] if self.installed(m) else []), across=True, margin_start=14, margin_end=14, margin_top=5, margin_bottom=10)
        b = Gtk.Button(child=u.box(self.framed(m, self.first_picture(m, Shot(m.category, 250, (16, 16, 0, 0)))), words, foot))
        b.add_css_class("modcard")
        b.update_property([Gtk.AccessibleProperty.LABEL], ["%s, %s%s" % (m.name, m.category, ", made with AI" if m.ai else "")])
        b.connect("clicked", lambda _: self.show_mod(m))
        b.mod = m.id
        return b

    def turn(self, at):
        """Another page: what was on its way for the old one does not count any more."""
        self.page += 1
        self.at = at
        self.stop.set()
        self.stop = threading.Event()
        self.ui.empty(self.body)

    def paper(self, title, back, under="", at="desk"):
        """An empty page with a way back. Returns the box for what is on it."""
        u = self.ui
        self.turn(at)
        b = u.Puff("Back", back, width=96)
        inside = u.box(u.box(b, u.box(u.label(title, "title"), *([u.label(under, "hint")] if under else []), hexpand=True, valign=CENTER), across=True, gap=12), gap=11, classes=["panel"])
        self.body.append(inside)
        self.view.get_vadjustment().set_value(0)
        b.grab_focus()
        return inside

    def field(self, name, text, longest, changed, lines=1):
        """A box to write in. Returns (the widget to show, a way to read it, a way to fill it)."""
        if lines == 1:
            e = Gtk.Entry(text=text, max_length=longest, hexpand=True)
            e.update_property([Gtk.AccessibleProperty.LABEL], [name])
            e.connect("changed", lambda _: changed())
            return e, e.get_text, e.set_text
        v = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, left_margin=9, right_margin=9, top_margin=7, bottom_margin=7)
        v.update_property([Gtk.AccessibleProperty.LABEL], [name])
        t = v.get_buffer()
        t.set_text(text)
        t.connect("changed", lambda _: changed())
        s = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=lines * 22, hexpand=True, overflow=Gtk.Overflow.HIDDEN)
        s.set_child(v)
        s.add_css_class("field")
        return s, lambda: t.get_text(*t.get_bounds(), False), t.set_text

    # ---- the shop
    def front(self):
        u = self.ui
        self.turn("front")
        find = Gtk.Entry(text=self.search, placeholder_text="Search mods", max_length=60, hexpand=True, valign=CENTER)
        find.update_property([Gtk.AccessibleProperty.LABEL], ["Search mods"])
        order = self.l.drop_down(market.ORDERS)
        order.set_selected(self.order)
        order.set_valign(CENTER)
        order.update_property([Gtk.AccessibleProperty.LABEL], ["Order"])
        inside = u.box(u.box(u.label("Marketplace", "title", wrap=False), find, order, across=True, gap=14), gap=11, classes=["panel", "shop"], margin_top=20, margin_start=14, margin_end=14)
        if self.server.site.accounts:
            inside.append(u.box(u.Puff("Upload a mod", self.upload), u.Puff("My mods" if self.server.login else "Sign in", self.mine), across=True, gap=8, halign=END))
        self.shelves, kinds = {}, self.list.shelves()
        if len(kinds) > 1:
            f = Gtk.Grid(column_spacing=7, row_spacing=7, column_homogeneous=True)
            for i, k in enumerate(kinds):
                on = lambda k=k: k == self.shelf
                icon = u.Paint(18, 18, lambda cr, w, h, k=k, on=on: shape(cr, k, w, h, INK if on() else u.Look.colours["Ink"]))
                self.shelves[k] = b = Gtk.Button(child=u.box(icon, u.label(k, wrap=False, valign=CENTER), across=True, gap=8, halign=CENTER))
                b.add_css_class("shelf")
                b.connect("clicked", lambda _, k=k: self.choose(k))
                b.set_hexpand(True)
                f.attach(b, i % 5, i // 5, 1, 1)
            inside.append(f)
        self.goods = u.box(gap=14)
        inside.append(self.goods)
        over = Gtk.Overlay(child=inside)
        over.add_overlay(Awning())
        self.body.append(over)

        def changed(*_):
            self.search, self.order = find.get_text().strip(), order.get_selected()
            self.show_goods()
        find.connect("changed", changed)
        order.connect("notify::selected", changed)
        self.show_goods()
        name, place = self.was
        self.was = (None, 0)
        if name:                                                # the keyboard and the controller go on from the card they came from
            soon(lambda: self.at == "front" and (self.view.get_vadjustment().set_value(place), [b.grab_focus() for b in self.cards if b.mod == name]) and False)

    @staticmethod
    def unfocus(f):
        """The places of a FlowBox are no buttons themselves."""
        child = f.get_first_child()
        while child:
            child.set_focusable(False)
            child = child.get_next_sibling()

    def choose(self, kind):
        self.shelf = kind
        self.show_goods()

    def show_goods(self):
        u = self.ui
        for k, b in self.shelves.items():
            for c in ("on", "kind%d" % NUMBER[k]):
                (b.add_css_class if k == self.shelf else b.remove_css_class)(c)
            b.get_child().get_first_child().queue_draw()
        u.empty(self.goods)
        found = self.list.find(self.shelf, self.search, market.ORDERS[self.order])
        first = self.list.window() if self.shelf == market.ALL and not self.search else None
        self.cards = []
        if first:
            big = Gtk.Overlay(child=self.first_picture(first, Shot(first.category, 480)))
            tag = u.label("Featured", "featured", wrap=False, margin_start=12, margin_top=12)
            tag.set_valign(START)
            big.add_overlay(tag)
            look = u.Puff("Take a look", lambda: self.show_mod(first), face="Gold", wave=True, width=190)
            look.set_halign(START)
            look.set_margin_top(14)
            look.mod = first.id
            self.cards.append(look)
            text = u.box(u.label(first.name, "title"), *([u.label("by " + first.author, "hint")] if first.author else []), u.label(first.short, margin_top=10), u.label(market.downloads_text(first.downloads), "hint", margin_top=8), look, valign=CENTER)
            text.set_size_request(260, -1)
            self.goods.append(u.box(big, text, across=True, gap=20, classes=["card"]))
        shown = [m for m in found if m is not first]
        if shown:
            f = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=12, homogeneous=True, min_children_per_line=2, max_children_per_line=3)
            for m in shown:
                self.cards.append(self.card(m))
                f.append(self.cards[-1])
            self.unfocus(f)
            self.goods.append(f)
            if len(shown) < 3:                                  # a lonely card keeps its size
                for _ in range(3 - len(shown)):
                    f.append(Gtk.Box(can_target=False))
                self.unfocus(f)
        elif not first:
            self.goods.append(u.label("No mods here yet." if not self.search else 'No mods found for "%s"%s' % (self.search, ". Try a shorter word." if self.shelf == market.ALL else " in %s. Look in All, or try a shorter word." % self.shelf),
                                      align=CENTER, hexpand=True, margin_top=30, margin_bottom=34))

    # ---- a mod's own page
    def show_mod(self, m):
        u = self.ui
        if self.at == "front":
            self.was = (m.id, self.view.get_vadjustment().get_value())
        inside = self.paper(m.name, self.front, "by " + m.author if m.author else "", at="mod")
        big = Shot(m.category, 640, (16,) * 4)
        left, thumbs = u.box(big, gap=9, hexpand=True, valign=START), []
        if len(m.pictures) > 1:
            def pick(name, b):
                for t in thumbs:
                    (t.add_css_class if t is b else t.remove_css_class)("on")
                self.chosen = name
                self.want(name, 1280, lambda p: big.show_picture(p) if self.chosen == name and p else None)
            for i, name in enumerate(m.pictures, 1):
                small = Shot(m.category, 100, (9,) * 4, fixed=True)
                self.want(name, 220, small.show_picture)
                b = Gtk.Button(child=small, halign=START)
                b.add_css_class("thumb")
                b.update_property([Gtk.AccessibleProperty.LABEL], ["Picture %d" % i])
                b.connect("clicked", lambda _, name=name, b=b: pick(name, b))
                thumbs.append(b)
            for i in range(0, len(thumbs), 5):
                left.append(u.box(*thumbs[i:i + 5], across=True, gap=6))
            pick(m.pictures[0], thumbs[0])
        elif m.pictures:
            self.want(m.pictures[0], 1280, big.show_picture)
        get, note = u.Puff("Get", lambda: self.get(m, get, note), "visit", face="Gold", wave=True), u.label("", "hint", align=CENTER, hexpand=True, visible=False)
        right = u.box(get, note, gap=8, valign=START, hexpand=False)
        right.set_size_request(280, -1)
        if self.server.site.accounts:
            like = u.Puff("Like", lambda: self.like(m, like, note))
            right.append(u.box(like, u.Puff("Report", lambda: self.report(m)), across=True, gap=8, homogeneous=True))
            self.show_like(m, like)
        facts = u.box(u.box(self.kind_tag(m.category, "alone"), across=True), gap=6, classes=["card"])
        if m.ai:
            facts.append(u.label("Made with AI", "ai", "alone", wrap=False))
        day = "%d %s %d" % (m.updated.day, MONTHS[m.updated.month - 1], m.updated.year) if m.updated else ""
        for what, value in (("Version", m.version), ("Updated", day), ("Size", market.size_text(m.size)), ("Downloads", "{:,}".format(m.downloads))):
            if value:
                facts.append(u.box(u.label(what, "note", wrap=False, hexpand=True), u.label(value, "note", "bold", wrap=False, ellipsize=Pango.EllipsizeMode.END), across=True, gap=10))
        right.append(facts)
        if m.code:
            right.append(u.box(u.label("This mod contains code. The launcher asks you before it runs.", "hint", max_width_chars=34), classes=["card", "gold"]))
        side = u.Clamp(right, 290)
        side.set_hexpand(False)
        inside.append(u.box(left, side, across=True, gap=16))
        inside.append(u.label("About this mod", "cardtitle", margin_top=4))
        inside.append(u.label(m.about or m.short))
        self.show_get(m, get, note)

    @staticmethod
    def tell(note, text):
        note.set_label(text)
        note.set_visible(bool(text))

    def show_get(self, m, get, note):
        here = self.installed(m)
        same = here and here.version == m.version
        get.words.set_label("Get" if not here else "Installed" if same else "Update")
        get.set_sensitive(not same)
        self.tell(note, "" if not here else "Tick it on the Installed page to switch it on." if same else "You have version %s." % here.version)

    def get(self, m, get, note):
        if core.missing_parts():
            return self.tell(note, "Set up the game first (Play). Mods are built from your own game files.")
        if self.l.visit is not None or core.game_running():
            return self.tell(note, "Close the game first, then get the mod.")
        if self.l.busy:
            return self.tell(note, "The launcher is still busy with something else. Try again in a moment.")
        get.set_sensitive(False)
        last = [-1]

        def progress(part):
            if int(part * 100) != last[0]:
                last[0] = int(part * 100)
                soon(lambda text="%d%%" % last[0]: get.words.set_label(text) if not get.get_sensitive() else None)

        def done(file):
            self.show_get(m, get, note)
            self.l.install_mod(str(file), ours=True)

        def failed(e):
            self.show_get(m, get, note)
            self.tell(note, str(e))
            if not get.get_mapped():
                self.l.note(str(e))
        self.later(lambda: self.server.download(m, progress), done, failed, always=True)

    def show_like(self, m, like):
        say = lambda: like.words.set_label("Liked" if self.likes and m.id.lower() in self.likes else "Like")
        say()
        if self.server.login and self.likes is None:
            def done(got):
                self.likes = got
                say()
            self.later(self.server.my_likes, done, lambda e: None)

    def like(self, m, like, note):
        if not self.server.login:
            return self.desk(lambda: self.show_mod(m), lambda: self.show_mod(m))
        like.set_sensitive(False)

        def go():
            likes = self.server.my_likes() if self.likes is None else self.likes
            on = m.id.lower() not in likes
            self.server.like(m.id, on)
            return likes | {m.id.lower()} if on else likes - {m.id.lower()}

        def done(likes):
            self.likes = likes
            like.words.set_label("Liked" if m.id.lower() in likes else "Like")
            like.set_sensitive(True)

        def failed(e):
            self.tell(note, str(e))
            like.set_sensitive(True)
        self.later(go, done, failed)

    def report(self, m):
        def page():
            u = self.ui
            inside = self.paper("Report %s" % m.name, lambda: self.show_mod(m))
            why, read, _ = self.field("What is wrong", "", 500, lambda: None, 4)
            say = u.label("", "note")

            def send():
                text = read().strip()
                if not 3 <= len(text) <= 500:
                    return say.set_label("Write a few words about what is wrong." if len(text) < 3 else "That is a bit long (up to 500 letters).")
                b.set_sensitive(False)

                def done(_):
                    why.set_sensitive(False)
                    say.set_label("Thank you. Somebody will look at it.")

                def failed(e):
                    say.set_label(str(e))
                    b.set_sensitive(True)
                self.later(lambda: self.server.report(m.id, text), done, failed)
            b = u.Puff("Send", send, face="Gold", wave=True, width=140)
            b.set_halign(START)
            inside.append(u.box(u.label("What is wrong with this mod?", "label"), why, say, b, gap=8, classes=["card"]))
        self.desk(page, lambda: self.show_mod(m))

    # ---- signing in
    def desk(self, page, back=None, why=""):
        """Opens a page that needs an account; whoever is not signed in gets there by the sign-in page."""
        if self.server.login and not why:
            return page()
        u = self.ui
        inside = self.paper("Sign in", back or self.front)
        text = u.label(why or "You only need an account to upload, like or report mods. Getting mods works without one.")

        def start():
            go.set_sensitive(False)
            stop.set_visible(True)
            text.set_label("Waiting for your browser...")
            mine = self.stop

            def done(_):
                self.likes = None
                self.l.win.present()
                page()

            def failed(e):
                text.set_label("Cancelled." if isinstance(e, market.Stopped) else str(e))
                go.set_sensitive(True)
                stop.set_visible(False)
                self.stop = threading.Event()
            self.later(lambda: self.server.sign_in(core.open_with_system, mine), done, failed)
        go, stop = u.Puff("Sign in with Discord", start, face="Gold", wave=True, width=250), u.Puff("Cancel", lambda: self.stop.set(), width=120)
        stop.set_visible(False)
        inside.append(u.box(text, u.box(go, stop, across=True, gap=8), u.label("Your browser opens, and Discord asks if that is okay. LTDLauncher never sees your password. Discord gives the marketplace your name, picture and email address. "
                            "Other people only see your display name, next to mods you upload.", "hint"), gap=9, classes=["card"]))

    def trouble(self, inside, page):
        """What a page of the desk does when its question to the server went wrong."""
        def failed(e):
            if isinstance(e, market.SignedOut):
                return self.desk(page, why=str(e))
            b = self.ui.Puff("Try again", page, face="Gold", wave=True, width=150)
            b.set_halign(START)
            inside.append(self.ui.box(self.ui.label(str(e)), b, gap=9))
        return failed

    # ---- uploading
    def upload(self):
        self.desk(self.upload_page)

    def upload_page(self):
        u, d = self.ui, self.draft
        inside = self.paper("Upload a mod", self.front)

        def keep():
            d.name, d.short, d.about, d.ai = name(), text(), about(), ai.get_active()
            d.category = market.CATEGORIES[kind.get_selected() - 1] if 0 < kind.get_selected() <= len(market.CATEGORIES) else ""

        def show_file():
            size = os.path.getsize(d.file) if d.file and os.path.isfile(d.file) else 0
            file.set_label("%s (%s)" % (Path(d.file).name, market.size_text(size)) if d.file else "The .ltdlmod file that LTDSDK makes, up to 50 MB.")

        def chosen(path):
            d.file = path
            show_file()
            try:
                info = core.read_mod_file(path)
            except core.Problem as e:
                return say.set_label(str(e))
            say.set_label("")
            if not name():
                fill_name(info["name"])
            if not text() and len(info["description"]) <= 140:
                fill_text(info["description"])
            elif not about():
                fill_about(info["description"])

        def add(paths):
            d.pictures = list(dict.fromkeys([*d.pictures, *paths]))[:8]
            show_pictures()

        def show_pictures():
            u.empty(shots)
            buttons = []
            for p in d.pictures:
                shot = Shot(d.category or market.OTHER, 150, (9,) * 4, fixed=True)
                self.later(lambda p=p: read_picture(Path(p).read_bytes() if os.path.getsize(p) <= market.LARGEST_PICTURE else b"", 300), shot.show_picture)
                b = Gtk.Button(child=shot, tooltip_text="Take this picture out", halign=START)
                b.add_css_class("thumb")
                b.update_property([Gtk.AccessibleProperty.LABEL], ["Take out " + Path(p).name])
                b.connect("clicked", lambda _, p=p: soon(lambda: (d.pictures.remove(p) if p in d.pictures else None, show_pictures(), more.grab_focus()) and False))
                buttons.append(b)
            if buttons:
                shots.append(u.flow(*buttons, gap=6, most=5))

        def send():
            keep()
            if not mine.get_active():
                return say.set_label("Tick the box above first.")
            try:
                market.check(d)
            except core.Problem as e:
                return say.set_label(str(e))
            form.set_sensitive(False)
            now = self.page

            def done(_):
                if self.draft is d:
                    self.draft = market.Offer()
                self.l.note("%s was sent in." % d.name.strip())
                if now == self.page:
                    self.mine()

            def failed(e):
                form.set_sensitive(True)
                say.set_label(str(e))
                if now != self.page:
                    self.l.note("%s was not sent: %s" % (d.name.strip(), e))
            self.later(lambda: self.server.upload(d, lambda t: soon(lambda: say.set_label(t))), done, failed, always=True)

        file, say, shots = u.label("", "note"), u.label("", "bold"), u.box()
        name_box, name, fill_name = self.field("Name", d.name, 60, lambda: keep())
        text_box, text, fill_text = self.field("Short sentence", d.short, 140, lambda: keep())
        about_box, about, fill_about = self.field("Description", d.about, 4000, lambda: keep(), 6)
        kind = self.l.drop_down(["Choose..."] + market.CATEGORIES)
        kind.set_selected(market.CATEGORIES.index(d.category) + 1 if d.category in market.CATEGORIES else 0)
        kind.set_halign(START)
        kind.update_property([Gtk.AccessibleProperty.LABEL], ["Category"])
        ai, mine = Gtk.CheckButton(label="Made with AI", active=d.ai), Gtk.CheckButton(valign=START)
        kind.connect("notify::selected", lambda *_: keep())
        ai.connect("toggled", lambda _: keep())
        promise = "I made this mod, or its maker said I may share it. It has no game files in it."
        mine.update_property([Gtk.AccessibleProperty.LABEL], [promise])
        choose = u.Puff("Choose mod file", lambda: self.l.pick("Choose your mod", [MOD_FILES], chosen), width=180)
        more = u.Puff("Add pictures", lambda: self.l.pick("Pictures of your mod", [PICTURES], add, many=True), width=160)
        go = u.Puff("Send it in", send, face="Gold", wave=True, width=190)
        for b in (choose, more, go):
            b.set_halign(START)
        form = u.box(u.box(u.label("Mod file", "label"), file, choose, gap=7, classes=["card"]),
                     u.box(u.label("Name", "label"), name_box, u.label("What it does, in one short sentence", "label"), text_box, u.label("Description", "label"), about_box, u.label("What in the game it changes", "label"), kind, ai,
                           u.label("Switch this on if AI helped with the code, pictures, sounds or texts. The mod then gets a small tag.", "hint"), gap=7, classes=["card"]),
                     u.box(u.label("Pictures", "label"), u.label("One to eight, PNG or JPG. The first one is shown in the shop. Click a picture to take it out.", "note"), shots, more, gap=7, classes=["card"]),
                     u.box(mine, u.label(promise, "note", hexpand=True), across=True, gap=7), go, gap=11)
        inside.append(form)
        inside.append(say)
        inside.append(u.label("Somebody looks at every mod before it appears in the marketplace. You can see how it is going in My mods.", "hint"))
        show_file()
        show_pictures()

    # ---- my mods
    def mine(self):
        self.desk(self.mine_page)

    def mine_page(self):
        u = self.ui
        inside = self.paper("My mods", self.front)
        wait = u.label("One moment...", "note")
        inside.append(wait)

        def ask():
            mods = self.server.my_uploads()
            try:
                return mods, self.server.is_admin()
            except market.SignedOut:
                raise
            except core.Problem:
                return mods, False

        def done(got):
            mods, self.admin = got
            inside.remove(wait)
            inside.append(u.label("Signed in as %s." % self.server.login["name"] if self.server.login else "", "note"))
            out = u.Puff("Sign out", lambda: (out.set_sensitive(False), self.later(self.server.sign_out, gone)), width=120)
            inside.append(u.flow(u.Puff("Upload a mod", self.upload, face="Gold", wave=True, width=180), *([u.Puff("Mods waiting", self.waiting, width=160)] if self.admin else []), out, gap=8))
            if not mods:
                inside.append(u.label("You have not uploaded a mod yet."))
            for m in mods:
                state = u.label({"waiting": "Waiting for somebody to look at it.", "approved": "Approved! It appears in the marketplace in a few minutes.", "published": "In the marketplace."}
                                .get(m["status"], "Not accepted" + (": " + m["note"] if m["note"] else ".")), "note")
                card = u.box(u.label("%s  %s" % (m["name"], m["version"]), "cardtitle"), state, gap=4, classes=["card"])
                if m["status"] in ("waiting", "rejected"):
                    def back(m=m, state=state):
                        self.later(lambda: self.server.take_back(m), lambda _: self.mine(), lambda e: state.set_label(str(e)))
                    b = u.Puff("Take it back" if m["status"] == "waiting" else "Remove from list", back, width=170)
                    b.set_halign(START)
                    card.append(b)
                inside.append(card)

        def gone(_):
            self.likes, self.admin = None, False
            self.front()

        def failed(e):
            inside.remove(wait)
            self.trouble(inside, self.mine)(e)
        self.later(ask, done, failed)

    # ---- for admins: yes or no
    def waiting(self):
        self.desk(self.waiting_page)

    def waiting_page(self):
        u = self.ui
        inside = self.paper("Mods waiting", self.mine)
        wait = u.label("One moment...", "note")
        inside.append(wait)

        def done(mods):
            inside.remove(wait)
            if not mods:
                inside.append(u.label("Nothing is waiting."))
            for m in mods:
                inside.append(self.waiting_card(m))

        def failed(e):
            inside.remove(wait)
            self.trouble(inside, self.waiting)(e)
        self.later(self.server.waiting, done, failed)

    def waiting_card(self, m):
        u = self.ui
        known = any(x.id.lower() == m["mod_id"].lower() for x in self.list.mods)
        kind = m["category"] if m["category"] in KINDS else market.OTHER
        say = u.label("This mod contains code. Code can do anything on a computer, so only say yes if you trust its maker or looked at the code." if m["code"] else "This mod says it has no code.", "note")
        why, read, _ = self.field("Reason", "", 500, lambda: None)
        shots = []
        for name in m["pictures"][:8]:
            shot = Shot(kind, 250, (12,) * 4, fixed=True)
            self.later(lambda name=name: read_picture(self.server.waiting_file(name), 560), shot.show_picture)
            shots.append(shot)

        def do(what, over):
            buttons.set_sensitive(False)
            no.set_sensitive(False)

            def done(_):
                if over:
                    return self.waiting()
                say.set_label("Saved. Look inside or install it from there before you say yes.")
                buttons.set_sensitive(True)
                no.set_sensitive(True)

            def failed(e):
                say.set_label(str(e))
                buttons.set_sensitive(True)
                no.set_sensitive(True)
            self.later(what, done, failed)

        def refuse():
            reason = read().strip()
            if not reason:
                say.set_label("Write a short reason below first, so its maker knows what to change.")
                return why.grab_focus()
            do(lambda: self.server.decide(m, False, reason), True)

        def save(path):
            def go():
                data = self.server.waiting_file(m["file"])
                if hashlib.sha256(data).hexdigest() != m["sha256"].lower():
                    raise core.Problem("The file is not the one that was announced. Say no to this one.")
                try:
                    Path(path).write_bytes(data)
                except OSError as e:
                    raise core.Problem("The file could not be saved: %s" % e.strerror)
            do(go, False)
        file = re.sub(r"[^A-Za-z0-9._-]", "_", "%s-%s.ltdlmod" % (m["mod_id"], m["version"]))
        buttons = u.box(u.Puff("Approve", lambda: do(lambda: self.server.decide(m, True, ""), True), face="Gold", wave=True, width=140), u.Puff("Save the file", lambda: self.l.pick("Save the mod to look at it", [MOD_FILES], save, save=file), width=150), across=True, gap=8)
        no = u.Puff("Say no", refuse, width=120)
        no.set_halign(START)
        facts = "by %s, %s, %s%s%s. Id: %s" % (m["author"] or "somebody", m["category"], market.size_text(m["size"]), ", an update" if known else ", new", ", made with AI" if m["ai"] else "", m["mod_id"])
        return u.box(u.label("%s  %s" % (m["name"], m["version"]), "cardtitle"), u.label(facts, "hint"), *([u.flow(*shots, gap=6, most=3)] if shots else []), u.label(m["short"], "label"), u.label(m["about"], "note"),
                     say, buttons, u.label("Or a no, with the reason:", "note"), why, no, gap=7, classes=["card"])
