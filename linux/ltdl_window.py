"""The launcher's window for Linux and macOS: the same pages, wobbly buttons, looks and moving background as the Windows launcher
(launcher/MainWindow.xaml), drawn with GTK 4. ltdlauncher.py opens it, or a plain window where GTK 4 is missing."""
import ctypes
import ctypes.util
import datetime
import math
import os
from pathlib import Path
import random
import re
import shutil
import string
import subprocess
import sys
import threading
import time

import cairo
import gi
if sys.platform == "darwin":
    os.environ["PANGOCAIRO_BACKEND"] = "fc"                     # fonts through fontconfig, as on Linux: the Mac's own way cannot take the game's font
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Graphene, Gtk, Pango  # noqa: E402

import ltdl_core as core  # noqa: E402
import ltdl_look as L  # noqa: E402
import ltdl_pads  # noqa: E402

LOOK_FILE = core.DATA / "look.json"
MII_FILES = ("Mii files", ["*.ltdmii", "*.ltd"])
SAVE_FILES = ("A save (.zip, or its Player.sav)", ["*.zip", "*.sav"])
TILE, LOOP = 390, 1000 / 60                                     # the pattern's size and the seconds for one whole tile, as in the game
START, CENTER, END, FILL = Gtk.Align.START, Gtk.Align.CENTER, Gtk.Align.END, Gtk.Align.FILL

CSS = string.Template("""
* { outline: none; } expander-widget:focus-visible > box > title, label:focus-visible, scale:focus-visible, switch:focus-visible, textview:focus-visible { outline: 3px solid $Ink; outline-offset: 3px; border-radius: 10px; }
window.ltdl { background-color: $Backdrop; background-image: $Behind; background-size: cover; background-position: center;
  color: $Ink; font-family: $Font; font-size: 16px; }
window.dialog { background: $Cream; }
.back { color: $BackInk; } .name { font-size: 25px; font-weight: bold; } .version { font-size: 12px; font-weight: bold; opacity: 0.8; }
.hint { font-size: 13px; color: $Muted; line-height: 1.3; } .note { font-size: 14px; color: $Muted; line-height: 1.3; } .bold { font-weight: bold; } .problem { color: $Problem; }
.words { line-height: 1.3; } .title { font-size: 28px; font-weight: bold; } .cardtitle { font-size: 19px; font-weight: bold; line-height: 1.3; } .label { font-size: 15px; font-weight: bold; line-height: 1.3; }
.big { font-size: 34px; font-weight: bold; } .middle { font-size: 23px; font-weight: bold; } .build { font-size: 21px; font-weight: bold; }
button.puff { background: none; border: none; box-shadow: none; padding: 0; min-width: 0; min-height: 42px; color: $Ink; font-size: 15px; font-weight: bold; }
button.puff.small { font-size: 13px; } button.puff.visit { font-size: 24px; min-height: 72px; } button.puff.nav { min-height: 45px; } button.puff.sub { min-height: 36px; font-size: 14px; }
button.puff.gold { color: $GoldInk; } button.puff:disabled { opacity: 0.7; } button.puff:disabled label { color: #6E675C; }
button.caption { background: $Cream; color: $Ink; border: 1.5px solid $ButtonEdge; border-radius: 14px; box-shadow: 0 2px 0 $ButtonSide; padding: 0;
  min-width: 41px; min-height: 27px; -gtk-icon-size: 13px; }
button.light { background: none; border: none; box-shadow: none; padding: 0; min-width: 0; min-height: 0; }
button.caption:hover { background: $Gold; color: $GoldInk; } button.caption.close:hover { background: #E8551A; color: white; border-color: #B23A08; }
.bar { background: $Bar; border: 1.5px solid $EdgeStrong; border-radius: 18px; padding: 5px 7px; }
.modicon { background: $Gold; color: $GoldInk; border: 1.5px solid $ButtonEdge; border-radius: 14px; min-width: 49px; min-height: 49px; font-size: 23px; font-weight: bold; } .modicon.picture { background: none; border: none; min-width: 52px; min-height: 52px; }
.soon { background: $Gold; color: $GoldInk; border: 1.5px solid $ButtonEdge; border-radius: 17px; padding: 6px 20px; font-size: 17px; font-weight: bold; }
.panel { background-color: $Paper; background-image: $MarksUrl; border: 2px solid $Edge; border-radius: 37px; padding: 21px 25px 25px 25px; box-shadow: 1px 5px 0 $Shade; }
.card { background: $Card; border: 1.5px solid $Edge; border-radius: 19px; padding: 11px 15px; } .card.picked { background: $Picked; border-color: $PickedEdge; }
.card.gold { background: $GoldNote; } .playcard { background: $CardSoft; border: 1.5px solid $Edge; border-radius: 23px; padding: 9px 15px; }
.last { background: $CardNote; border: 1.5px solid $Edge; border-radius: 19px; padding: 9px 14px; }
.badge { background: $Badge; border-radius: 16px; padding: 5px 15px; font-size: 14px; font-weight: bold; }
.chosen { background: $Gold; color: $GoldInk; border-radius: 14px; padding: 5px 13px; font-size: 14px; font-weight: bold; }
.avatar { background: $Gold; color: $GoldInk; border: 1.5px solid $ButtonEdge; border-radius: 22px; min-width: 41px; min-height: 41px; font-size: 20px; font-weight: bold; }
.glow { background: $LogoGlow; border-radius: 50%; min-width: 192px; min-height: 150px; }
.dot { border-radius: 7px; min-width: 13px; min-height: 13px; } .dot.good { background: #5E9A3C; } .dot.slow { background: #E3A008; } .dot.bad { background: #C0392B; }
.chip { border: 1.5px solid $FieldEdge; border-radius: 6px; min-width: 31px; min-height: 19px; }
.themedot { border-radius: 10px; min-width: 12px; min-height: 12px; }
button.keyrow { background: $Cream; color: $Ink; border: 1.5px solid $Edge; border-radius: 10px; box-shadow: none; min-height: 26px; padding: 0 10px; font-size: 13px; font-weight: normal; }
button.keyrow:hover { border-color: $PickedEdge; } button.keyrow:focus-visible { border-color: $Ink; } button.keyrow.asked { background: $Gold; color: $GoldInk; } .moved { color: $Orange; font-weight: bold; } .prompt { font-size: 17px; }
scrolledwindow, viewport, stack { background: transparent; }
scrollbar { background: transparent; border: none; } scrollbar trough { background: $ScrollTrack; border: none; border-radius: 7px; min-width: 13px; }
scrollbar slider { background: $ScrollThumb; border: 1px solid $ScrollEdge; border-radius: 6px; min-width: 9px; min-height: 30px; margin: 1px; }
check { background: $Card; border: 2px solid $ChipEdge; border-radius: 8px; min-width: 23px; min-height: 21px; color: $GoldInk; box-shadow: none; -gtk-icon-size: 15px; }
check:checked { background: $Gold; } check:hover { border-color: $PickedEdge; } checkbutton { font-weight: bold; } checkbutton:focus-visible check { border-color: $Ink; }
checkbutton > label { margin-left: 5px; }
dropdown > button, entry { background: $Cream; color: $Ink; border: 1.5px solid $FieldEdge; border-radius: 9px; box-shadow: none; min-height: 31px; padding: 0 9px; font-size: 14px; font-weight: bold; }
dropdown > button:hover, entry:hover { border-color: $PickedEdge; } dropdown > button:focus-visible, entry:focus-within { border-color: $Ink; }
popover > contents { background: $Cream; color: $Ink; border: 1.5px solid $FieldEdge; border-radius: 10px; padding: 4px; font-size: 14px; } popover listview { background: transparent; color: $Ink; }
popover listview > row { border-radius: 7px; padding: 6px 9px; } popover listview > row:hover, popover listview > row:selected { background: $Picked; color: $Ink; }
scale { padding: 0 4px; } scale trough { background: $ScrollTrack; border: 1px solid $Edge; border-radius: 4px; min-height: 6px; } scale highlight { background: $Gold; border-radius: 4px; }
scale slider { background: $Cream; border: 1.5px solid $ButtonSide; border-radius: 9px; min-width: 15px; min-height: 15px; margin: -6px; box-shadow: none; }
expander-widget > box > title { font-size: 15px; font-weight: bold; } list { background: $Card; color: $Ink; border-radius: 10px; } list > row { border-radius: 8px; } list > row:hover, list > row:selected { background: $Picked; color: $Ink; }
""")


def paint(c):
    return "rgba(%d,%d,%d,%.3f)" % (*(round(x * 255) for x in c[:3]), c[3] if len(c) > 3 else 1)


def texture(surface):
    surface.flush()
    return Gdk.MemoryTexture.new(surface.get_width(), surface.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED, GLib.Bytes.new(bytes(surface.get_data())), surface.get_stride())


def rect(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


class Look:
    """The look of now, shared by everything that draws."""
    now, colours, serial, buttons = dict(L.DEFAULT), L.colours(L.DEFAULT), 0, {}

    @classmethod
    def use(cls, look, under=None):
        cls.now, cls.colours = look, L.colours(look, under)
        cls.serial += 1
        cls.buttons.clear()


# ---------------------------------------------------------------- the pieces
class Backdrop(Gtk.Widget):
    """The menu pattern sliding along. It rests while the window is minimised or the game runs."""
    __gtype_name__ = "LtdlBackdrop"

    def __init__(self):
        super().__init__(can_target=False, hexpand=True, vexpand=True)
        self.mask, self.tile, self.done, self.last, self.at, self.resting = L.own_pattern(), None, 0.0, 0, 0, False
        self.add_tick_callback(self.tick)

    def show_look(self):
        s = Look.now
        size = TILE * s["PatternSize"] / 100
        dots = size * self.get_scale_factor()
        self.tile = texture(L.coloured(self.mask, 1024 if dots > 600 else 512 if dots > 300 else 256, L.pattern_colour(s), s["PatternStrength"] / 100)) if s["ShowPattern"] else None
        self.queue_draw()

    def tick(self, _widget, clock):
        now = clock.get_frame_time()
        s, top = Look.now, self.get_native()
        away = top and isinstance(top.get_surface(), Gdk.Toplevel) and top.get_surface().get_state() & Gdk.ToplevelState.MINIMIZED
        if s["Animate"] and self.tile and not self.resting and not away:
            slow = top and "Cairo" in type(top.get_renderer()).__name__                 # no graphics card: drawn by the processor
            if now - self.at >= (80_000 if slow else 32_000):
                self.done = (self.done + min(now - self.last, 200_000) / 1e6 * s["Speed"] / 100 / LOOP) % 1 if self.last else self.done
                self.at = self.last = now
                self.queue_draw()
        else:
            self.last = 0
        return True

    def do_snapshot(self, snapshot):
        if not self.tile:
            return
        w, h, s = self.get_width(), self.get_height(), Look.now
        size = TILE * s["PatternSize"] / 100
        _, _, x, y = next(d for d in L.DIRECTIONS if d[0] == s["Direction"])
        half = ((w * w + h * h) ** 0.5) / 2 + size
        snapshot.push_clip(rect(0, 0, w, h))
        snapshot.save()
        snapshot.translate(Graphene.Point().init(w / 2, h / 2))
        snapshot.rotate(s["Tilt"])
        snapshot.translate(Graphene.Point().init(x * self.done * size, y * self.done * size))
        snapshot.push_repeat(rect(-half - size, -half - size, 2 * (half + size), 2 * (half + size)), rect(0, 0, size, size))
        snapshot.append_texture(self.tile, rect(0, 0, size, size))
        snapshot.pop()
        snapshot.restore()
        snapshot.pop()


class Puff(Gtk.Button):
    """The wobbly button of the game's menus."""
    __gtype_name__ = "LtdlPuff"

    def __init__(self, text="", run=None, *classes, child=None, face="Cream", wave=False, tip=None, width=-1, side=15):
        super().__init__(valign=CENTER)
        self.face, self.wave = face, wave
        for c in ("puff", *classes, *(["gold"] if face != "Cream" else [])):
            self.add_css_class(c)
        self.words = child or Gtk.Label(label=text)
        self.words.set_margin_start(side)
        self.words.set_margin_end(side)
        self.words.set_margin_bottom(3)
        self.set_child(self.words)
        self.set_size_request(width, -1)
        self.set_tooltip_text(tip)
        self.connect("state-flags-changed", lambda *_: self.queue_draw())
        if run:
            self.connect("clicked", lambda _: run())

    def mark(self, on):
        """The chosen one of several: gold, with the wave."""
        self.face, self.wave = ("Gold", True) if on else ("Cream", False)
        (self.add_css_class if on else self.remove_css_class)("gold")
        self.queue_draw()

    def do_snapshot(self, snapshot):
        w, h, f, on, zoom = self.get_width(), self.get_height(), self.get_state_flags(), Gtk.StateFlags, self.get_scale_factor()
        look = (self.face, self.wave, bool(f & on.PRELIGHT), bool(f & on.FOCUS_VISIBLE and f & on.FOCUSED), bool(f & on.ACTIVE), not f & on.INSENSITIVE)
        key = (w, h, zoom, *look)
        if key not in Look.buttons:
            Look.buttons[key] = texture(L.draw_button(w, h, zoom, Look.colours, *look))
        snapshot.append_texture(Look.buttons[key], rect(0, 0, w, h))
        Gtk.Button.do_snapshot(self, snapshot)


class Paint(Gtk.Widget):
    """A small drawing: draw(cairo context, w, h), or a picture fitted into the size."""
    __gtype_name__ = "LtdlPaint"

    def __init__(self, w, h, draw=None):
        super().__init__(halign=CENTER, valign=CENTER, can_target=False)
        self.size, self.draw, self.picture = (w, h), draw, None

    def do_measure(self, way, _across):
        n = self.size[way == Gtk.Orientation.VERTICAL] * Look.now["TextSize"] // 100
        return n, n, -1, -1

    def do_snapshot(self, snapshot):
        w, h, zoom = self.get_width(), self.get_height(), self.get_scale_factor()
        if self.picture:
            k = min(w / self.picture.get_width(), h / self.picture.get_height())
            pw, ph = self.picture.get_width() * k, self.picture.get_height() * k
            snapshot.append_texture(self.picture, rect((w - pw) / 2, (h - ph) / 2, pw, ph))
        elif self.draw:
            s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * zoom, h * zoom)
            cr = cairo.Context(s)
            cr.scale(zoom, zoom)
            self.draw(cr, w, h)
            snapshot.append_texture(texture(s), rect(0, 0, w, h))


def draw_gear(cr, w, h):
    """The gear of a mod's settings."""
    cr.translate(w / 2, h / 2)
    cr.scale(w / 20, h / 20)
    cr.set_source_rgba(*Look.colours["Ink"])
    for i in range(8):
        cr.save()
        cr.rotate(i * math.pi / 4)
        cr.rectangle(-1.9, -9, 3.8, 5)
        cr.restore()
    cr.fill()
    cr.set_line_width(3.6)
    cr.arc(0, 0, 4.9, 0, 2 * math.pi)
    cr.stroke()


class Light(Gtk.Button):
    """macOS: one of the three buttons on the left. All three show their signs while the mouse is over one of them."""
    __gtype_name__ = "LtdlLight"
    SIZE = 25

    def __init__(self, face, sign, name, run):
        super().__init__(tooltip_text=name, valign=CENTER, focusable=False)
        self.face, self.sign, self.near = face, sign, False
        self.add_css_class("light")
        self.set_size_request(self.SIZE, self.SIZE)
        self.connect("state-flags-changed", lambda *_: self.queue_draw())
        self.connect("clicked", lambda _: run())

    def do_snapshot(self, snapshot):
        f, zoom = self.get_state_flags(), self.get_scale_factor()
        face = "#D3CEC4" if f & Gtk.StateFlags.BACKDROP and not self.near else self.face       # grey while another window is in front
        key = ("light", zoom, face, self.sign, self.near, bool(f & Gtk.StateFlags.ACTIVE))
        if key not in Look.buttons:
            Look.buttons[key] = texture(L.draw_light(self.SIZE, zoom, Look.colours, *key[2:]))
        snapshot.append_texture(Look.buttons[key], rect(0, 0, self.SIZE, self.SIZE))


class Clamp(Gtk.Widget):
    """Its child in the middle, never wider than so much."""
    __gtype_name__ = "LtdlClamp"

    def __init__(self, child, most, middle=False):
        super().__init__(hexpand=True)
        self.child, self.most, self.middle = child, most, middle
        child.set_parent(self)

    def limit(self):
        return self.most * Look.now["TextSize"] // 100

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, way, across):
        if way == Gtk.Orientation.VERTICAL:
            least = self.child.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            least, best, _, _ = self.child.measure(way, max(least, min(across, self.limit())) if across > 0 else -1)
        else:
            least, best, _, _ = self.child.measure(way, -1)
            best = max(least, min(best, self.limit()))
        return least, best, -1, -1

    def do_size_allocate(self, w, h, base):
        r = Gdk.Rectangle()
        r.width = max(min(w, self.limit()), self.child.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
        need = self.child.measure(Gtk.Orientation.VERTICAL, r.width)[1]
        r.height = min(h, need) if self.middle else h
        r.x, r.y = (w - r.width) // 2, (h - r.height) // 2
        self.child.size_allocate(r, base)

    def do_dispose(self):
        if self.child:
            self.child.unparent()
            self.child = None
        Gtk.Widget.do_dispose(self)


def label(text="", *classes, wrap=True, align=START, **more):
    t = Gtk.Label(label=text, wrap=wrap, xalign=0.5 if align == CENTER else 0, halign=align, **more)
    if wrap:
        t.add_css_class("words")
        t.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        t.set_natural_wrap_mode(Gtk.NaturalWrapMode.NONE) if hasattr(t, "set_natural_wrap_mode") else None
    if align == CENTER:
        t.set_justify(Gtk.Justification.CENTER)
    for c in classes:
        t.add_css_class(c)
    return t


def box(*children, across=False, gap=0, classes=(), **more):
    b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if across else Gtk.Orientation.VERTICAL, spacing=gap, **more)
    for c in children:
        b.append(c)
    for c in classes:
        b.add_css_class(c)
    return b


def flow(*children, gap=6, most=8):
    """Buttons that go on in the next line where there is no room."""
    f = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=gap, row_spacing=gap, max_children_per_line=most, homogeneous=False, halign=START)
    for c in children:
        f.append(c)
    child = f.get_first_child()
    while child:
        child.set_focusable(False)
        child = child.get_next_sibling()
    return f


def row(name, hint, control, wide=250):
    text = box(label(name, "label"), *([label(hint, "hint")] if hint else []), hexpand=True, valign=CENTER)
    control.set_valign(CENTER)
    control.set_hexpand(False)                                  # (or a stretching part inside it would widen the column)
    if wide:
        control.set_size_request(wide, -1)
    control.update_property([Gtk.AccessibleProperty.LABEL], [name])
    return box(text, control, across=True, gap=12, margin_top=8)


def empty(b):
    while b.get_first_child():
        b.remove(b.get_first_child())


def page(child, most, middle=False):
    s = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, overlay_scrolling=False)
    s.set_child(Clamp(child, most, middle))
    return s


# ---------------------------------------------------------------- the window
class Launcher:
    def __init__(self, first_file=None):
        self.loop, self.first_file, self.busy, self.visit, self.last, self.loading = GLib.MainLoop(), first_file, False, None, None, False
        self.log, self.rows, self.save_timer, self.mii_of, self.keep, self.session = [], [], 0, None, [], []
        self.game_font, self.pointer = None, None
        self.load_font()                                        # before the first letter is drawn
        self.css = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(display, self.css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        Gtk.IconTheme.get_for_display(display).add_search_path(str(core.ROOT / "assets"))
        self.win = Gtk.Window(title="LTDLauncher", default_width=1100, default_height=820, icon_name="logo")
        self.win.add_css_class("ltdl")
        self.win.set_titlebar(Gtk.Box(visible=False))           # the launcher draws its own; the edges still resize the window
        self.back = Backdrop()
        over = Gtk.Overlay(child=self.back)
        self.page = box(self.title_bar(), self.nav_bar(), margin_start=22, margin_end=22, margin_top=6, margin_bottom=13)
        over.add_overlay(self.page)
        over.set_measure_overlay(self.page, True)
        self.win.set_child(over)
        self.walk = ltdl_pads.Walk(self)                        # a controller works in the whole launcher
        self.stack = Gtk.Stack(vexpand=True)
        self.page.append(self.stack)
        for name, make in (("play", self.play_page), ("versions", self.versions_page), ("mods", self.mods_page), ("market", self.market_page), ("miis", self.miis_page), ("saves", self.saves_page), ("controls", self.controls_page), ("settings", self.settings_page)):
            self.stack.add_named(make(), name)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self.dropped)
        self.win.add_controller(drop)
        self.win.connect("close-request", self.closing)
        self.show_look(L.read(LOOK_FILE))
        self.use_theme()
        self.note("")
        self.session.clear()
        self.show_page("play")
        self.refresh()
        GLib.timeout_add(2000, self.watch)
        if not core.missing_parts():
            threading.Thread(target=self.fetch_theme, daemon=True).start()

    def run(self):
        self.win.present()
        if self.first_file:
            GLib.timeout_add(400, lambda: self.take_file(self.first_file) and False)
        self.loop.run()
        self.pads.close()
        self.walk.close()
        self.write_look()
        return 0

    # ---- the frame
    def mac_title_bar(self):
        """The three buttons where every Mac window has them."""
        full = lambda: self.win.unfullscreen() if self.win.is_fullscreen() else self.win.fullscreen()
        lights = [Light("#F2583E", "close", "Close", self.win.close), Light("#FFC62E", "minimise", "Minimise", self.win.minimize), Light("#6CC24A", "full", "Full screen", full)]
        group = box(*lights, across=True, gap=6, valign=CENTER, margin_end=9)

        def near(on):
            for b in lights:
                b.near = on
                b.queue_draw()
        mouse = Gtk.EventControllerMotion()
        mouse.connect("enter", lambda *_: near(True))
        mouse.connect("leave", lambda *_: near(False))
        group.add_controller(mouse)
        bar = box(group, label("LTDLauncher", "back", "name", wrap=False, hexpand=True), label("v" + core.VERSION, "back", "version", wrap=False, valign=CENTER), across=True, gap=7)
        bar.set_size_request(-1, 46)
        return Gtk.WindowHandle(child=bar)

    def title_bar(self):
        if core.MAC:
            return self.mac_title_bar()

        def caption(icon, name, run, *classes):
            b = Gtk.Button(icon_name=icon, tooltip_text=name, valign=CENTER, focusable=False)
            for c in ("caption", *classes):
                b.add_css_class(c)
            b.connect("clicked", lambda _: run())
            return b
        self.max_button = caption("window-maximize-symbolic", "Maximise", lambda: self.win.unmaximize() if self.win.is_maximized() else self.win.maximize())
        self.win.connect("notify::maximized", lambda *_: self.max_button.set_icon_name("window-restore-symbolic" if self.win.is_maximized() else "window-maximize-symbolic"))
        bar = box(label("LTDLauncher", "back", "name", wrap=False, hexpand=True), label("v" + core.VERSION, "back", "version", wrap=False, valign=CENTER, margin_end=6),
                  caption("window-minimize-symbolic", "Minimise", self.win.minimize), self.max_button, caption("window-close-symbolic", "Close", self.win.close, "close"), across=True, gap=7)
        bar.set_size_request(-1, 46)
        return Gtk.WindowHandle(child=bar)

    def nav_bar(self):
        """Four tabs; Miis and Saves share one, Controls and Versions are in Settings (the small switch below the bar)."""
        self.tabs, self.groups = {}, []                         # page: its button, in the order of a controller's L and R
        bar = box(across=True, gap=6, homogeneous=True, classes=["bar"])
        rows = box(Clamp(bar, 700), gap=8)
        for name, pages in (("Play", {"play": ""}), ("Mods", {"mods": "Installed", "market": "Marketplace"}), ("Island", {"miis": "Miis", "saves": "Saves"}), ("Settings", {"settings": "General", "controls": "Controls", "versions": "Versions"})):
            main = Puff(name, lambda n=next(iter(pages)): self.show_page(n), "nav", side=6)
            bar.append(main)
            if len(pages) == 1:
                self.tabs[next(iter(pages))] = main
                continue
            switch = box(across=True, gap=6, homogeneous=True, halign=CENTER, visible=False)
            for page, text in pages.items():
                self.tabs[page] = b = Puff(text, lambda n=page: self.show_page(n), "sub", width=134, side=6)
                switch.append(b)
            rows.append(switch)
            self.groups.append((main, switch, tuple(pages)))
        c = rows
        c.set_hexpand(True)
        c.set_margin_top(4)
        c.set_margin_bottom(5)
        return c

    def show_page(self, name):
        for n, b in self.tabs.items():
            b.mark(n == name)
        for main, switch, pages in self.groups:
            main.mark(name in pages)
            switch.set_visible(name in pages)
        self.stack.set_visible_child_name(name)
        (self.pads.open if name == "controls" else self.pads.close)()
        if name == "miis":
            self.load_miis()
        elif name == "saves":
            self.load_saves()
        elif name == "settings":
            self.load_settings()

    # ---- small services
    def note(self, text):
        """What happened, at the place the player looks at."""
        self.session.append(datetime.datetime.now().strftime("%H:%M  ") + text)
        self.activity.set_label("\n".join(self.session[-40:]))
        for t in (self.mod_status, self.mii_status, self.save_status, self.set_status):
            t.set_label(text)
            t.set_visible(bool(text))

    def work(self, fn, done=None, busy=None):
        """fn in the background, then done(its result) here; a problem is told in plain words."""
        if self.busy:
            return
        self.busy = True
        if busy:
            self.note(busy)
        self.lock()

        def finish(result, problem):
            self.busy = False
            if problem:
                self.note(problem)
                self.tell("That did not work", problem)
            elif done:
                done(result)
            self.lock()
            return False

        def run():
            result = problem = None
            try:
                result = fn()
            except core.Problem as e:
                problem = str(e)
            except subprocess.TimeoutExpired:
                problem = "That took too long and was stopped."
            except Exception as e:                              # noqa: BLE001 (shown to the player, never lost)
                problem = "%s: %s" % (type(e).__name__, e)
            ltdl_pads.soon(finish, result, problem)
        threading.Thread(target=run, daemon=True).start()

    def lock(self):
        playing = self.visit is not None or self.occupied()
        self.visit_button.set_sensitive(not self.busy and not playing)
        on = len(self.picked())
        self.visit_button.words.set_label("Island open..." if playing else "Set Up the Game" if core.missing_parts() else "Visit Island with Mods" if on else "Visit Island")
        self.back.resting = playing
        for w in (self.profile_box, *self.game_cards, self.defaults_button, self.file_button, self.mod_cards, self.clear_button, self.install_button):
            w.set_sensitive(not self.busy and not playing)
        self.clear_button.set_sensitive(on > 0 and not playing and not self.busy)

    def occupied(self):
        return self.visit is None and core.game_running()

    def watch(self):
        now = self.occupied()
        if now != getattr(self, "was_occupied", False) and not self.busy:
            self.was_occupied = now
            self.refresh()
        return True

    def closed_for(self, what):
        if self.visit is None and not core.game_running():
            return True
        self.note("Close the game first, then %s." % what)
        return False

    def dialog(self, title, *children, buttons, width=460):
        """buttons: [(text, what to do or None)]; the first is the golden one. What returns "stay" keeps it open."""
        d = Gtk.Window(title=title, transient_for=self.win, modal=True, resizable=False, default_width=width)
        for c in ("ltdl", "dialog"):
            d.add_css_class(c)
        d.set_titlebar(Gtk.Box(visible=False))
        foot = box(across=True, gap=8, halign=END, margin_top=14)
        for i, (text, run) in enumerate(buttons):
            b = Puff(text, lambda run=run: d.close() if not run or run() != "stay" else None, face="Cream" if i else "Gold", wave=not i, side=22)
            foot.append(b)
            if not i:
                first = b
        d.set_child(Gtk.WindowHandle(child=box(label(title, "cardtitle", margin_bottom=8), *children, foot, margin_top=18, margin_bottom=18, margin_start=22, margin_end=22)))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape and (d.close() or True))
        d.add_controller(keys)
        d.set_default_widget(first)
        d.set_cursor(self.win.get_cursor())
        self.open_dialog = d
        d.present()
        return d

    def tell(self, title, text):
        return self.dialog(title, label(text, max_width_chars=56), buttons=[("OK", None)])

    def ask(self, title, text, yes, run, no="Cancel"):
        return self.dialog(title, label(text, max_width_chars=56), buttons=[(yes, lambda: run() and None), (no, None)])

    def ask_name(self, title, text, name, run):
        entry = Gtk.Entry(text=name, max_length=32, activates_default=True, margin_top=10)
        wrong = label("", "hint", "problem")

        def go():
            try:
                run(entry.get_text().strip())
            except core.Problem as e:
                wrong.set_label(str(e))
                return "stay"
        self.dialog(title, label(text, max_width_chars=56), entry, wrong, buttons=[("OK", go), ("Cancel", None)])
        entry.grab_focus()

    def pick(self, title, kinds, run, save=None):
        c = Gtk.FileChooserNative.new(title, self.win, Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN, "Save" if save else "Open", "Cancel")
        for name, patterns in kinds:
            f = Gtk.FileFilter()
            f.set_name(name)
            for p in patterns:
                f.add_pattern(p)
            c.add_filter(f)
        if save:
            c.set_current_name(save)

        def answer(_c, code):
            self.keep.remove(c)
            if code == Gtk.ResponseType.ACCEPT and c.get_file() and c.get_file().get_path():
                run(c.get_file().get_path())
        c.connect("response", answer)
        self.keep.append(c)                                     # (GTK does not hold on to it)
        c.show()

    def open_path(self, path):
        path = Path(path)
        if not path.exists():
            if path.suffix:
                self.tell("Not there yet", "The game makes this file at its first start:\n%s" % path)
                return
            path.mkdir(parents=True)
        try:
            core.open_with_system(path)
        except OSError:
            self.tell("It is here", str(path))

    # ---- the game's own pictures and font (the player's files; without them the launcher's drawings stay)
    def fetch_theme(self):
        if core.take_theme():
            ltdl_pads.soon(lambda: self.use_theme() and False)

    def use_theme(self):
        mask = L.game_pattern(core.THEME / "pattern.png")
        self.back.mask = mask or self.back.mask
        try:
            self.logo.picture = Gdk.Texture.new_from_filename(str(core.THEME / "title-logo.png"))
            self.logo.set_visible(True)
            self.words_logo.set_visible(False)
        except GLib.Error:
            pass
        try:
            hand = cairo.ImageSurface.create_from_png(str(core.THEME / "pointer.png"))
            small = cairo.ImageSurface(cairo.FORMAT_ARGB32, 48, 48)
            cr = cairo.Context(small)
            cr.scale(48 / hand.get_width(), 48 / hand.get_height())
            cr.set_source_surface(hand)
            cr.paint()
            self.pointer = Gdk.Cursor.new_from_texture(texture(small), 17, 5, Gdk.Cursor.new_from_name("default"))
        except (OSError, cairo.Error, GLib.Error):
            pass
        if not self.game_font and self.load_font():
            try:                                                # the window already wrote with other fonts: have it look again
                gi.require_version("PangoFc", "1.0")
                from gi.repository import PangoFc
                PangoFc.FontMap.config_changed(self.win.get_pango_context().get_font_map())
            except (ImportError, ValueError, AttributeError, TypeError):
                pass                                            # (then the font is there at the next start)
        self.show_look(Look.now)

    def load_font(self):
        """The game's font for this window only; nothing is installed on the PC."""
        folder = core.THEME / "fonts"
        if (folder / core.FONT).is_file():
            try:
                fc = ctypes.CDLL(core.mac_library("fontconfig", 1) if core.MAC else "libfontconfig.so.1")
                fc.FcConfigAppFontAddDir.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
                if fc.FcConfigAppFontAddDir(None, os.fsencode(folder)):
                    self.game_font = Path(core.FONT).stem        # (fontconfig calls the family what the file is called)
            except (OSError, AttributeError):
                pass
        return self.game_font

    # ---- the look
    def picture_colour(self, look):
        """The average of the background picture with the colour laid over it: what the writing on it stands on."""
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        try:
            p = GdkPixbuf.Pixbuf.new_from_file_at_scale(look["Picture"], 8, 8, False)
        except GLib.Error:
            return None
        n, rs, data = p.get_n_channels(), p.get_rowstride(), p.get_pixels()
        dots = [data[y * rs + x * n:y * rs + x * n + 3] for y in range(8) for x in range(8)]
        return L.mix([sum(d[i] for d in dots) / 64 / 255 for i in range(3)], L.colour(look["Backdrop"]), look["PictureDim"] / 100)

    def show_look(self, look):
        look = L.checked(look)
        under = self.picture_colour(look) if look["Fill"] == "picture" and look["Picture"] else None
        if look["Fill"] == "picture" and not under:
            look["Fill"], look["Picture"] = "colour", None
        Look.use(look, under)
        c = {k: paint(v) for k, v in Look.colours.items()}
        c["Backdrop"], behind = look["Backdrop"], "none"
        if look["Fill"] == "two":
            behind = "linear-gradient(150deg, %s, %s)" % (look["Backdrop"], look["Backdrop2"])
        elif under:
            veil = paint((*L.colour(look["Backdrop"]), look["PictureDim"] / 100))
            behind = 'linear-gradient(%s, %s), url("%s")' % (veil, veil, Gio.File.new_for_path(look["Picture"]).get_uri())
        c["Behind"] = behind
        marks = core.DATA / "theme" / ("marks-%s.png" % L.hexed(Look.colours["Marks"])[1:])
        if not marks.is_file():
            marks.parent.mkdir(parents=True, exist_ok=True)
            for old in marks.parent.glob("marks-*.png"):
                old.unlink()
            L.draw_marks(Look.colours).write_to_png(str(marks))
        c["MarksUrl"] = 'url("%s")' % Gio.File.new_for_path(str(marks)).get_uri()
        have = {f.get_name() for f in self.win.get_pango_context().list_families()}
        own = next((f for f in ("Nunito", "Quicksand", "Varela Round", "Cantarell", "Ubuntu", "Noto Sans", "Avenir Next") if f in have), "sans-serif")
        font = self.game_font if look["Font"] == "game" else None if look["Font"] == "launcher" else look["Font"]
        c["Font"] = ", ".join('"%s"' % re.sub(r'["\\\n;{}]', "", f) for f in (font, own) if f) + ", sans-serif"
        css = CSS.substitute(c)
        if look["TextSize"] != 100:
            css = re.sub(r"([0-9.]+)px", lambda m: "%.2fpx" % (float(m[1]) * look["TextSize"] / 100), css)
        if hasattr(self.css, "load_from_string"):
            self.css.load_from_string(css)
        else:
            self.css.load_from_data(css.encode())
        hand = self.pointer if look["GamePointer"] else None
        self.win.set_cursor(hand)
        self.logo_area.set_visible(look["Logo"])
        self.back.show_look()
        self.loading = True
        for fill in self.rows:
            fill()
        self.loading = False
        self.win.queue_resize()

    def change_look(self, own=True, **values):
        if self.loading:
            return
        self.show_look({**Look.now, **({"Theme": "My own"} if own else {}), **values})
        if self.save_timer:
            GLib.source_remove(self.save_timer)
        self.save_timer = GLib.timeout_add(400, self.write_look)             # (a slider being dragged is one save, not fifty)

    def write_look(self):
        if self.save_timer:
            GLib.source_remove(self.save_timer)
            self.save_timer = 0
            try:
                core.write_text(LOOK_FILE, L.text(Look.now))
            except OSError as e:
                self.note("The look could not be saved: %s" % e)
        return False

    def look_card(self):
        card = box(label("Look", "cardtitle"), label("How the launcher looks. Everything here shows and is saved at once.", "hint"), classes=["card"])
        themes = Gtk.Grid(column_homogeneous=True, column_spacing=6, row_spacing=6, margin_top=9)
        for i, t in enumerate(L.THEMES):
            dot = Paint(20, 20, lambda cr, w, h, t=t: self.draw_dot(t, cr, w, h))
            b = Puff(None, lambda t=t: self.change_look(False, **{k: t[k] for k in ("Theme", "Fill", "Backdrop", "Backdrop2", "Pattern", "Buttons", "Panels", "Text")}), "small",
                     child=box(dot, Gtk.Label(label=t["Theme"]), across=True, gap=7, halign=CENTER), side=6)
            self.rows.append(lambda b=b, t=t: b.mark(Look.now["Theme"] == t["Theme"]))
            themes.attach(b, i % 4, i // 4, 1, 1)
        card.append(themes)

        def surprise():
            r = random.random
            light = 0.14 + r() * 0.06 if random.randrange(4) == 0 else 0.5 + r() * 0.22
            self.change_look(**L.from_colour(Look.now, L.from_hsl(random.randrange(360), 0.45 + r() * 0.5, light)))
        small = lambda text, run, tip: Puff(text, run, "small", tip=tip, side=13)
        actions = flow(small("One colour for all...", lambda: self.pick_colour("One colour for all", lambda: L.colour(Look.now["Backdrop"]), lambda s, c: L.from_colour(s, c)), "The background, buttons and panels follow it."),
                       small("Surprise me", surprise, "A new look at random."), small("Save look...", self.save_look_file, "Keep this look as a file, to share it or load it later."),
                       small("Load look...", lambda: self.pick("Load a look", [("LTDLauncher look", ["*.ltdllook"])], self.load_look_file), "A .ltdllook file."),
                       small("Reset", lambda: self.change_look(False, **L.DEFAULT), "The launcher's normal look."))
        actions.set_margin_top(6)
        card.append(actions)
        self.into = card
        self.colour_row("Background", "", "Backdrop", also=lambda s: {"Pattern": "auto"} if s["Pattern"] in [t["Pattern"] for t in L.THEMES] else {})
        second = self.colour_row("Second background colour", "", "Backdrop2")
        self.rows.append(lambda: second.set_visible(Look.now["Fill"] == "two"))
        self.colour_row("Pattern", "Automatic: a shade of the background.", "Pattern", L.pattern_colour)
        self.colour_row("Buttons", "", "Buttons")
        self.colour_row("Panels", "", "Panels")
        self.colour_row("Text", "Automatic: dark or light, whichever reads best.", "Text", L.ink)
        more = Gtk.Expander(label="Background, movement, font and more", margin_top=12)
        card.append(more)
        self.into = box()
        more.set_child(self.into)

        def fill(v):
            if v == "picture" and not Look.now["Picture"]:
                self.show_look(Look.now)
                self.pick_picture()
            else:
                self.change_look(Fill=v)
        self.choice_row("Background", "", L.FILLS, "Fill", fill)
        pictured = [self.add_row("Picture", "", Puff("Choose picture...", self.pick_picture, "small"))]
        pictured.append(self.number_row("Colour over the picture", "Lays the background colour over it, so text stays easy to read.", "PictureDim", 5, "%"))
        self.rows.append(lambda: [r.set_visible(Look.now["Fill"] == "picture") for r in pictured])
        self.toggle_row("Pattern", "The menu pattern of the game.", "ShowPattern")
        self.toggle_row("Moving", "The pattern slides along, as in the game. It rests while the game runs.", "Animate")
        self.choice_row("Direction", "", [(k, w) for k, w, _, _ in L.DIRECTIONS], "Direction")
        self.number_row("Speed", "100% is the game's.", "Speed", 10, "%")
        self.number_row("Pattern size", "", "PatternSize", 10, "%")
        self.number_row("Pattern strength", "", "PatternStrength", 5, "%")
        self.number_row("Pattern tilt", "", "Tilt", 5, "\u00B0")
        fonts = sorted((f.get_name() for f in self.win.get_pango_context().list_families()), key=str.lower)
        self.choice_row("Font", "", [("game", "The game's"), ("launcher", "The launcher's")] + [(f, f) for f in fonts], "Font")
        self.number_row("Size of everything", "", "TextSize", 5, "%")
        self.toggle_row("The game's pointer", "The pointing hand; off: your system's pointer.", "GamePointer")
        self.toggle_row("Logo on the Play page", "", "Logo")
        return card

    @staticmethod
    def draw_dot(t, cr, w, h):
        cr.arc(w / 2, h / 2, w / 2 - 2, 0, 2 * math.pi)
        back = L.colour(t["Backdrop"])
        if t["Fill"] == "two":
            g = cairo.LinearGradient(0, 0, 0, h)
            g.add_color_stop_rgb(0, *back)
            g.add_color_stop_rgb(1, *L.colour(t["Backdrop2"]))
            cr.set_source(g)
        else:
            cr.set_source_rgb(*back)
        cr.fill_preserve()
        cr.set_line_width(4)
        cr.set_source_rgb(*L.colour(t["Buttons"]))
        cr.stroke()

    def add_row(self, name, hint, control):
        r = row(name, hint, control)
        self.into.append(r)
        return r

    def colour_row(self, name, hint, key, auto=None, also=lambda s: {}):
        get = lambda: auto(Look.now) if auto else L.colour(Look.now[key])
        def draw(cr, w, h):
            cr.set_source_rgb(*get())
            cr.rectangle(1, 1, w - 2, h - 2)
            cr.fill_preserve()
            cr.set_line_width(1.5)
            cr.set_source_rgba(*Look.colours["FieldEdge"])
            cr.stroke()
        chip = Paint(34, 22, draw)
        code = Gtk.Label()
        pick = Puff(None, lambda: self.pick_colour(name, get, lambda s, c: {**s, "Theme": "My own", **also(s), key: L.hexed(c)}), "small", child=box(chip, code, across=True, gap=9, halign=CENTER), side=8)
        pick.set_hexpand(True)
        control = box(pick, across=True, gap=4)
        automatic = Puff("Automatic", lambda: self.change_look(**{key: "auto"}), "small", side=9) if auto else None
        if auto:
            control.append(automatic)

        def fill():
            chip.queue_draw()
            code.set_label(L.hexed(get()))
            if auto:
                automatic.set_sensitive(Look.now[key] != "auto")
        self.rows.append(fill)
        return self.add_row(name, hint, control)

    def toggle_row(self, name, hint, key):
        b = Gtk.CheckButton()
        b.connect("toggled", lambda _: self.change_look(**{key: b.get_active()}))
        self.rows.append(lambda: (b.set_active(Look.now[key]), b.set_label("On" if Look.now[key] else "Off")))
        return self.add_row(name, hint, b)

    def number_row(self, name, hint, key, step, unit):
        lo, hi = L.RANGES[key]
        value, control, s = self.slider(lo, hi, step, lambda v: self.change_look(**{key: v}))
        self.rows.append(lambda: (s.set_value(Look.now[key]), value.set_label("%d%s" % (Look.now[key], unit))))
        return self.add_row(name, hint, control)

    @staticmethod
    def slider(lo, hi, step, run):
        value = Gtk.Label(width_chars=5, xalign=1)
        value.add_css_class("bold")
        s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
        s.set_draw_value(False)
        s.set_hexpand(True)
        wheel = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)       # the wheel scrolls the page, not the value under it
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def scrolled(_c, _dx, dy):
            page = s.get_ancestor(Gtk.ScrolledWindow)
            if page:
                a = page.get_vadjustment()
                a.set_value(a.get_value() + dy * 60)
            return True
        wheel.connect("scroll", scrolled)
        s.add_controller(wheel)
        s.connect("value-changed", lambda _: run(int(round(s.get_value() / step) * step)))
        return value, box(s, value, across=True, gap=4), s

    def choice_row(self, name, hint, choices, key, run=None):
        keys = [k for k, _ in choices]
        d = self.drop_down([w for _, w in choices])
        d.connect("notify::selected", lambda *_: not self.loading and 0 <= d.get_selected() < len(keys) and keys[d.get_selected()] != Look.now[key]
                  and (run or (lambda v: self.change_look(**{key: v})))(keys[d.get_selected()]))
        self.rows.append(lambda: d.set_selected(keys.index(Look.now[key]) if Look.now[key] in keys else 0))
        return self.add_row(name, hint, d)

    @staticmethod
    def drop_down(words):
        d = Gtk.DropDown.new_from_strings(words)
        if len(words) > 30:
            d.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
            d.set_enable_search(True)
        return d

    def pick_colour(self, title, get, use):
        """Three sliders and a code; the launcher shows the colour while it is picked."""
        before, h, s, l = dict(Look.now), *L.hsl(get())
        state = {"loading": False, "hsl": [h, s * 100, l * 100]}
        entry, wrong = Gtk.Entry(max_length=7, width_chars=9), False

        def show(c, code=True):
            self.show_look(use(before, c))
            if code:
                state["loading"] = True
                entry.set_text(L.hexed(c))
                state["loading"] = False

        def moved(i, v):
            state["hsl"][i] = v
            if not state["loading"]:
                h, s, l = state["hsl"]
                show(L.from_hsl(h, s / 100, l / 100))

        def typed(_e):
            c = L.colour(entry.get_text())
            if state["loading"] or not c or len(entry.get_text().strip().lstrip("#")) != 6:
                return
            state["loading"], state["hsl"] = True, [L.hsl(c)[0], L.hsl(c)[1] * 100, L.hsl(c)[2] * 100]
            for (_, _, scale), v in zip(sliders, state["hsl"]):
                scale.set_value(v)
            state["loading"] = False
            show(c, code=False)
        sliders = [self.slider(0, 360, 1, lambda v: moved(0, v)), self.slider(0, 100, 1, lambda v: moved(1, v)), self.slider(0, 100, 1, lambda v: moved(2, v))]
        state["loading"] = True
        for (_, _, scale), v in zip(sliders, state["hsl"]):
            scale.set_value(v)
        entry.set_text(L.hexed(get()))
        state["loading"] = False
        entry.connect("changed", typed)
        done = {"ok": False}

        def ok():
            done["ok"] = True
            self.change_look(False, **Look.now)
        rows = [row(name, "", control) for name, (_, control, _) in zip(("Colour", "Strength", "Lightness"), sliders)]
        d = self.dialog(title, *rows, row("Code", "", entry), buttons=[("OK", ok), ("Cancel", None)])
        d.connect("close-request", lambda _: None if done["ok"] else self.show_look(before))

    def pick_picture(self):
        def use(file):
            to = core.DATA / ("background-%s%s" % (datetime.datetime.now().strftime("%Y%m%d-%H%M%S"), Path(file).suffix.lower()))
            old = Look.now["Picture"]
            try:                                                # the launcher keeps its own copy: the look survives the picture being moved
                shutil.copyfile(file, to)
            except OSError as e:
                self.note("That picture could not be used: %s" % e)
                return
            self.change_look(Fill="picture", Picture=str(to))
            if Look.now["Picture"] != str(to):
                to.unlink()
                self.note("That picture could not be read.")
            elif old and Path(old).parent == core.DATA and Path(old).name.startswith("background-"):
                Path(old).unlink(missing_ok=True)
        self.pick("A picture for the background", [("Pictures", ["*.png", "*.jpg", "*.jpeg", "*.bmp", "*.gif", "*.webp"])], use)

    def save_look_file(self):
        def write(file):                                        # (a picture stays on this PC: its path would mean nothing to anybody else, and shows the user's name)
            s = dict(Look.now, Picture=None, Fill="colour" if Look.now["Fill"] == "picture" else Look.now["Fill"], Theme=Path(file).stem[:40])
            try:
                core.write_text(Path(file), L.text(s))
                self.note("Saved the look to %s." % file)
            except OSError as e:
                self.note("The look could not be saved: %s" % e)
        self.pick("Save this look", [("LTDLauncher look", ["*.ltdllook"])], write, save=re.sub(r"[/\\\0]", "_", Look.now["Theme"]) + ".ltdllook")

    def load_look_file(self, file):
        try:
            text = Path(file).read_text(encoding="utf-8-sig") if Path(file).stat().st_size < 100_000 else ""
            loaded = L.json.loads(text)
            if not isinstance(loaded, dict):
                raise ValueError
        except (OSError, ValueError):
            self.note("That file is not a look of this launcher.")
            return
        s = L.checked(loaded)
        self.change_look(False, **dict(s, Picture=Look.now["Picture"], Fill="colour" if s["Fill"] == "picture" else s["Fill"]))
        self.note("Loaded the look %s." % Look.now["Theme"])

    # ---- Play
    def play_page(self):
        self.logo = Paint(210, 159)
        self.logo.set_visible(False)
        self.words_logo = box(label("Tomodachi Life", "big", align=CENTER, wrap=False), label("Living the Dream", "middle", align=CENTER, wrap=False), valign=CENTER)
        self.logo_area = Gtk.Overlay(child=box(classes=["glow"], halign=CENTER, valign=CENTER), margin_bottom=5)
        self.logo_area.set_size_request(-1, 170)
        for w in (self.logo, self.words_logo):
            self.logo_area.add_overlay(w)
            self.logo_area.set_measure_overlay(w, True)
        self.build_name = label("Project build", "build", align=CENTER, hexpand=True)
        self.build_state = label("", "note", align=CENTER, hexpand=True)
        self.profile_box = box(hexpand=True)
        self.profile_row = box(label("Profile", "label", wrap=False, valign=CENTER), self.profile_box, Puff("Manage...", lambda: self.show_page("saves"), tip="New or imported profiles, and each profile's backups."),
                               across=True, gap=8, margin_start=11, margin_end=11, margin_bottom=10)
        self.visit_button = Puff("Visit Island", self.start_visit, "visit", face="Gold", wave=True)
        self.badge = label("Mods off", "badge", align=CENTER, wrap=False)
        self.last_dot = box(classes=["dot"], valign=CENTER)
        self.last_title, self.last_details = label("", "label"), label("", "hint", margin_start=21)
        self.last_card = box(box(self.last_dot, self.last_title, across=True, gap=8), self.last_details,
                             flow(Puff("Open log", lambda: self.last and self.open_path(self.last[3]), "small"), Puff("Logs folder", lambda: self.open_path(core.DATA / "logs"), "small")),
                             classes=["last"], visible=False, margin_start=11, margin_end=11, margin_top=8)
        self.play_card = box(self.build_name, self.build_state, classes=["playcard"], margin_start=11, margin_end=11, margin_bottom=14)
        middle = box(self.logo_area, self.play_card, self.profile_row, self.visit_button,
                     box(self.badge, halign=CENTER, margin_top=8, margin_bottom=4), self.last_card, margin_top=5, margin_bottom=7)
        return page(middle, 420, middle=True)

    def refresh(self):
        gone = core.missing_parts()
        playing = self.visit is not None or self.occupied()
        self.build_state.set_label("Game running" if playing else "Game %s - Native Vulkan - %s" % (core.GAME_VERSION, "Not built yet" if gone else "Ready"))
        self.play_card.set_visible(bool(gone or playing))       # (a build that is ready needs no words)
        self.version_info.set_label("Active - Game %s, %s\n%s" % (core.GAME_VERSION, "missing: " + ", ".join(gone) if gone else "ready", core.BUILD))
        names, active = core.profiles(), core.active_profile()
        empty(self.profile_box)
        d = self.drop_down(names or ["Island"])
        d.set_hexpand(True)
        d.set_selected(names.index(active) if active in names else 0)
        d.connect("notify::selected", lambda *_: self.choose_profile(names[d.get_selected()]) if names else None)
        self.profile_choice = d
        self.profile_box.append(d)
        self.load_mods()

    def choose_profile(self, name):
        if name in core.profiles() and name != core.active_profile() and self.closed_for("choose another profile"):
            core.set_active(name)
            self.refresh()
            self.load_saves()

    def picked(self):
        on = {i.lower() for i in core.ticked()}
        return [m for m in getattr(self, "mods", []) if m.id.lower() in on]

    def start_visit(self):
        if core.missing_parts():
            self.tell("The game is not built yet", "Open a terminal in the LTDLauncher folder and run:\n\n%s <your game file> <your prod.keys>\n\nIt goes on where it stopped if it ran before." % core.INSTALL)
            return
        name = core.active_profile()
        missing = core.missing_all(name, self.picked(), self.mods) if name and not core.no_mods(name) else []
        if missing:
            self.ask_missing(name, missing)
        else:
            self.check_code()

    def ask_missing(self, name, missing):
        """A mod of an earlier visit is off: visit with it, without it, or not at all."""
        here = {m.id.lower(): m.id for m in self.mods}
        back = [here[x["id"].lower()] for x in missing if x["id"].lower() in here]
        quiet = Gtk.CheckButton(label="Don't ask again about these on this island", margin_top=10)

        def answer(with_them):
            if with_them:
                core.set_ticked(core.ticked() + back)
                self.load_mods()
            if quiet.get_active():
                core.forget_mods(name, [x["id"] for x in missing])
            self.check_code()
        buttons = [("With the mod" if len(missing) == 1 else "With the mods", lambda: answer(True))] if back else []
        self.dialog("Visit without this mod?" if len(missing) == 1 else "Visit without these mods?", label(core.missing_text(name, missing, here), max_width_chars=56), quiet,
                    buttons=buttons + [("Without", lambda: answer(False)), ("Cancel", None)])

    def check_code(self):
        code = [m.name for m in self.picked() if m.has_code]
        if code:
            self.ask("Mods with code", "These mods run code on your %s, with the same rights as the game:\n\n%s\n\nVisit with them?" % (core.MACHINE, "\n".join(code)), "Visit", self.go)
        else:
            self.go()

    def go(self):
        if not core.profiles():
            core.new_profile("Island")
            self.refresh()
        name, mods = core.active_profile(), self.picked()
        if self.pads.link is None:
            self.walk.close()                                    # the controller belongs to the game now

        def play():
            v = core.Visit(name, mods, say=lambda t: ltdl_pads.soon(lambda: self.note(t) and False))
            ltdl_pads.soon(opened, v)
            v.wait()
            return v

        def opened(v):
            self.visit = v
            self.note("%s is open.%s" % (name, "  " + "  ".join(v.notes) if v.notes else ""))
            self.lock()
            self.build_state.set_label("Game running")
            self.win.minimize()                                 # out of the way while the island is open; back when it closes
            return False

        def back(v):
            self.visit = None
            how, title, details = v.report()
            self.last = (how, title, details, v.log)
            for c in ("good", "slow", "bad"):
                (self.last_dot.add_css_class if c == how else self.last_dot.remove_css_class)(c)
            self.last_title.set_label("Last session: " + title)
            self.last_details.set_label("\n".join(details))
            self.last_card.set_visible(True)
            self.diagnostics.set_label("Last session: %s. %s" % (title, ", ".join(details)))
            self.note(title)
            self.win.unminimize()
            self.win.present()
            self.refresh()
        self.work(play, back, "Starting the game")
        self.visit_button.words.set_label("Opening...")

    # ---- Versions
    def versions_page(self):
        self.version_info = label("", "hint")
        return page(box(label("Versions", "title", align=CENTER, hexpand=True), label("The native build on this %s." % core.MACHINE, "note", align=CENTER, hexpand=True, margin_bottom=13),
                        box(label("Project build", "cardtitle"), self.version_info, classes=["card"]),
                        box(label("Build again", "cardtitle"), label("After an update of the launcher or " + ("macOS" if core.MAC else "your graphics driver") + " nothing has to be built again. If parts are missing, run this in a terminal; it goes on where it stopped:\n" +
                                                                     core.INSTALL + " <your game file> <your prod.keys>", "hint", selectable=True), classes=["card"], margin_top=8),
                        label("Game files and updates are not included.", "hint", margin_top=9), classes=["panel"], margin_top=10, margin_bottom=14, margin_start=12, margin_end=12), 730, middle=True)

    # ---- Controls
    def controls_page(self):
        self.pads = ltdl_pads.Controls(self, sys.modules[__name__])
        return self.pads.view

    # ---- Mods
    def mods_page(self):
        self.install_button = Puff("Install", lambda: self.pick("Choose a mod", [("LTDLauncher mods", ["*.ltdlmod", "*.zip"])], self.install_mod), tip="Install a .ltdlmod file (you can also drop one on this window)")
        head = Gtk.CenterBox(start_widget=self.install_button, center_widget=label("Mods", "title", align=CENTER, wrap=False), end_widget=Puff("Refresh", lambda: (self.load_mods(), self.note("Looked for mods again."))))
        self.clear_button = Puff("Clear all", lambda: (core.set_ticked([]), self.load_mods()))
        self.pick_summary = label("No mods enabled", "label")
        self.mod_status, self.mod_cards = label("", "hint", margin_top=2, margin_bottom=2), box(gap=5)
        return page(box(head, label("Made for game %s. Install a .ltdlmod with Install, or drop it on this window." % core.GAME_VERSION, "note", align=CENTER, hexpand=True, margin_top=6, margin_bottom=12),
                        box(box(self.pick_summary, label("Tick a mod below to enable it. Mods that run code still ask before the start.", "hint"), hexpand=True, valign=CENTER), self.clear_button, across=True, gap=10, classes=["card", "gold"]),
                        self.mod_status, self.mod_cards, box(Puff("Mods folder", lambda: self.open_path(core.MODS), "small"), halign=START, margin_top=10),
                        classes=["panel"], margin_top=10, margin_bottom=14, margin_start=13, margin_end=13), 730, middle=True)

    def market_page(self):
        soon = label("Coming soon", "soon", align=CENTER, wrap=False, margin_top=14, margin_bottom=14)
        return page(box(label("Marketplace", "title", align=CENTER, wrap=False), soon, label("A place to find, install and share mods, right here in the launcher.", align=CENTER, hexpand=True),
                        label("Until it opens: get a mod's .ltdlmod file, then use Install on the Installed page.", "note", align=CENTER, hexpand=True, margin_top=8),
                        classes=["panel"], margin_top=10, margin_bottom=14, margin_start=13, margin_end=13), 560, middle=True)

    def mod_icon(self, m):
        """The mod's icon.png (up to 1 MB), or the first letter of its name."""
        f = m.folder / "icon.png"
        try:
            if f.is_file() and not f.is_symlink() and f.stat().st_size <= 1 << 20:
                p = Paint(52, 52)
                p.picture = Gdk.Texture.new_from_filename(str(f))
                return box(p, classes=["modicon", "picture"], valign=Gtk.Align.START, overflow=Gtk.Overflow.HIDDEN)
        except (GLib.Error, OSError):
            pass                                                # not a picture
        return label(m.name.strip()[:1].upper(), "modicon", align=CENTER, wrap=False, valign=Gtk.Align.START)

    def load_mods(self):
        self.mods, bad = core.scan_mods()
        on = {m.id.lower() for m in self.picked()}
        empty(self.mod_cards)
        if not self.mods and not bad:
            self.mod_cards.append(label("No mods yet.", "note", margin_top=8))
        for m in self.mods:
            tick = Gtk.CheckButton(label="Enabled" if m.id.lower() in on else "Enable", active=m.id.lower() in on, valign=CENTER)
            tick.connect("toggled", self.tick_mod, m)
            what = ("Native code + assets" if m.has_assets else "Native code") if m.has_code else "Asset files"
            words = box(label(m.name, "label"), label("v%s%s  /  %s" % (m.version, "  by " + m.author if m.author else "", what), "hint"), hexpand=True, valign=CENTER)
            if m.description:
                words.append(label(m.description, "note", margin_top=3))
            gear = []
            if core.mod_settings(m)[0]:
                b = Puff(None, lambda m=m: self.mod_gear(m), "small", child=Paint(20, 20, draw_gear), tip="Settings of this mod", side=13)
                b.set_valign(CENTER)
                b.update_property([Gtk.AccessibleProperty.LABEL], ["Settings of " + m.name])
                gear = [b]
            self.mod_cards.append(box(self.mod_icon(m), words, *gear, tick, across=True, gap=10, classes=["card"] + (["picked"] if m.id.lower() in on else [])))
        for name, why in bad:
            self.mod_cards.append(box(label(name, "label"), label("Skipped: " + why, "hint", "problem"), classes=["card"]))
        n, name = len(on), core.active_profile() or "Island"
        self.pick_summary.set_label("%d mod%s enabled" % (n, "" if n == 1 else "s") if n else "No mods enabled")
        self.badge.set_label("%d mod%s on - Profile %s" % (n, "" if n == 1 else "s", name) if n else "Mods off - Profile %s" % name)
        self.lock()

    def mod_gear(self, m):
        """The settings the mod's author made for it."""
        rows, now = core.mod_settings(m)
        chosen, list_ = dict(now), box(gap=2)
        for s in rows:
            list_.append(row(s["name"], s["hint"], self.mod_setting(s, chosen), 230))
        inside = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=480, overlay_scrolling=False)
        inside.set_child(list_)

        def save(values):
            try:
                core.save_mod_settings(m, values)
                self.note("Saved the settings of %s." % m.name)
            except OSError as e:
                self.note("Could not save the settings: %s" % e)
        note = "The game is running: changes count from the next visit." if self.visit is not None else "Settings of this mod, for all your islands."
        self.dialog(m.name, label(note, "hint"), inside, width=560,
                    buttons=[("Save", lambda: save(chosen)), ("Cancel", None), ("Reset to default", lambda: save({s["id"]: s["default"] for s in rows}))])

    def mod_setting(self, s, chosen):
        """The control of one setting; it writes the player's choice into chosen."""
        key, kind = s["id"], s["type"]
        now = chosen[key]

        def use(value):
            chosen[key] = value
        if kind == "toggle":
            b = Gtk.CheckButton(label="On" if now == "on" else "Off", active=now == "on")
            b.connect("toggled", lambda _: (b.set_label("On" if b.get_active() else "Off"), use("on" if b.get_active() else "off")))
            return b
        if kind == "choice":
            d = self.drop_down(s["options"])
            d.set_selected(s["options"].index(now))
            d.connect("notify::selected", lambda *_: use(s["options"][d.get_selected()]) if d.get_selected() < len(s["options"]) else None)
            return d
        if kind == "multi":
            ticks = [Gtk.CheckButton(label=o, active=o in now.split("|")) for o in s["options"]]
            for t in ticks:
                t.connect("toggled", lambda _: use("|".join(o for o, t in zip(s["options"], ticks) if t.get_active())))
            return box(*ticks, gap=4)
        if kind == "slider":
            value, control, scale = self.slider(s["min"], s["max"], s["step"], lambda v: None)
            fit = lambda v: core.sdk("modsettings").clean(s, str(int(round(v))))
            scale.connect("value-changed", lambda _: (value.set_label(fit(scale.get_value())), use(fit(scale.get_value()))))
            scale.set_value(int(now))
            value.set_label(now)
            use(now)
            return control
        if kind == "color":
            entry = Gtk.Entry(text=now, max_length=7, width_chars=9, hexpand=True)

            def draw(cr, w, h):
                cr.set_source_rgb(*L.colour(chosen[key]))
                cr.rectangle(1, 1, w - 2, h - 2)
                cr.fill_preserve()
                cr.set_line_width(1.5)
                cr.set_source_rgba(*Look.colours["FieldEdge"])
                cr.stroke()
            chip = Paint(34, 22, draw)

            def typed(_e):
                code = "#" + entry.get_text().strip().lstrip("#").upper()
                if core.sdk("modsettings").COLOR.fullmatch(code):
                    use(code)
                    chip.queue_draw()
            entry.connect("changed", typed)
            return box(chip, entry, across=True, gap=8)
        entry = Gtk.Entry(text=now, max_length=s["max"], hexpand=True)
        entry.connect("changed", lambda _: use(entry.get_text()))
        return entry

    def tick_mod(self, tick, m):
        ids = {i for i in core.ticked() if i.lower() != m.id.lower()} | ({m.id} if tick.get_active() else set())
        try:
            core.set_ticked(ids)
        except core.Problem as e:
            self.note(str(e))
        ltdl_pads.soon(lambda: self.load_mods() and False)       # (not while the tick itself is still being handled)

    def install_mod(self, file):
        try:
            info = core.mod_file_info(file)
        except core.Problem as e:
            self.tell("Not a mod", str(e))
            return
        parts = ["Version %s, for game %s" % (info["version"], info["gameVersion"]) + (", by " + info["author"] if info["author"] else ""), info["description"], "What it does: " + ", ".join(info["steps"]),
                 "THIS MOD CONTAINS CODE. Code runs on your %s with the same rights as the game. Install it only if you trust the person who made it." % core.MACHINE if info["code"] else "",
                 "Installing builds it from your own game files."]

        def done(_):
            self.load_mods()
            self.note("%s is installed. Tick it to use it." % info["name"])
        self.show_page("mods")
        self.ask("Install %s?" % info["name"], "\n\n".join(p for p in parts if p), "Install", lambda: self.work(lambda: core.install_mod_file(file), done, "Building %s... (this can take a minute)" % info["name"]))

    # ---- Miis
    def miis_page(self):
        self.mii_status, self.mii_choice, self.mii_cards = label("", "hint", margin_top=8), box(hexpand=True, valign=CENTER), box(gap=10)
        folder = lambda: self.mii_of and self.open_path(core.PROFILES / self.mii_of / "save-backups")
        head = box(label("Miis", "cardtitle"), label("The residents of an island save. Export a Mii to a file, or put a Mii file (.ltdmii, or ShareMii's .ltd) over a resident: home, friends and level stay. "
                                                     "You can also drop the file on this window. The save is backed up before every change.", "hint"),
                   box(self.mii_choice, Puff("Refresh", lambda: self.load_miis()), Puff("Import Mii\u2026", lambda: self.closed_for("import a Mii") and self.pick("Import a Mii", [MII_FILES], self.import_mii)),
                       Puff("Open backups", folder), across=True, gap=8, margin_top=10), self.mii_status, classes=["card"])
        return page(box(head, self.mii_cards, gap=10, margin_top=6, margin_bottom=8), 880)

    def mii_says(self, text):
        self.mii_status.set_label(text)
        self.mii_status.set_visible(True)

    def load_miis(self, say=None):
        names = [n for n in core.profiles() if core.last_saved(n)]
        self.mii_of = self.mii_of if self.mii_of in names else core.active_profile() if core.active_profile() in names else names[0] if names else None
        empty(self.mii_choice)
        d = self.drop_down(names or ["No island yet"])
        d.set_selected(names.index(self.mii_of) if self.mii_of else 0)

        def chosen(*_):
            self.mii_of = names[d.get_selected()]
            ltdl_pads.soon(lambda: self.load_miis() and False)
        d.connect("notify::selected", chosen)
        self.mii_choice.append(d)
        if not self.mii_of or core.missing_parts():
            empty(self.mii_cards)
            self.mii_says("No Miis yet: play once to make an island.")
            return
        name = self.mii_of
        self.mii_says("Reading %s..." % name)
        self.work(lambda: core.miis(name), lambda found: self.show_miis(name, found, say))

    def show_miis(self, name, found, say):
        self.residents = found
        empty(self.mii_cards)
        for slot, who in found:
            shown = who or "(no name)"
            self.mii_cards.append(box(label((who or "?")[0], "avatar", align=CENTER, wrap=False, valign=CENTER), label(shown, "cardtitle", hexpand=True, valign=CENTER),
                                      Puff("Edit\u2026", lambda s=slot, w=shown: self.edit(name, s, w), tip="Name, birthday, personality and voice"),
                                      Puff("Replace\u2026", lambda s=slot, w=shown: self.closed_for("replace a Mii") and self.pick("The Mii that replaces %s" % w, [MII_FILES], lambda f: self.replace_mii(s, w, f)), tip="Put a Mii file over this resident"),
                                      Puff("Export\u2026", lambda s=slot, w=shown: self.pick("Export %s" % w, [("LTDLauncher Mii", ["*.ltdmii"]), ("ShareMii file", ["*.ltd"])],
                                                                                             lambda f: self.work(lambda: core.export_mii(name, s, f), lambda _: self.note("Exported %s to %s" % (w, f))), save=re.sub(r"[/\\\0]", "_", w) + ".ltdmii")),
                                      across=True, gap=8, classes=["card"]))
        self.mii_says(say or "%d Mii%s live on %s." % (len(found), "" if len(found) == 1 else "s", name))

    def import_mii(self, file):
        name = self.mii_of
        if not name or not self.closed_for("import a Mii"):
            return

        def choose(got):
            new, found = got
            if not found:
                self.tell("No Mii here yet", "There is no Mii on this island yet: make one in the game first.")
                return
            names = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
            for _, who in found:
                names.append(label(who or "(no name)", margin_top=5, margin_bottom=5, margin_start=8))
            names.select_row(names.get_row_at_index(0))
            s = Gtk.ScrolledWindow(child=names, min_content_height=300, margin_top=10, hscrollbar_policy=Gtk.PolicyType.NEVER)

            def replace():
                slot, who = found[names.get_selected_row().get_index()]
                self.do_replace(name, slot, who or "(no name)", new, file)
            self.dialog("Who becomes %s?" % new, label("The Mii you choose is replaced. Its home, friends and level stay, and go to the new Mii.", max_width_chars=50), s, buttons=[("Replace", replace), ("Cancel", None)])
        self.work(lambda: (core.mii_file_name(file), core.miis(name)), choose)

    def replace_mii(self, slot, who, file):
        name = self.mii_of
        self.work(lambda: core.mii_file_name(file), lambda new: self.ask("Replace a Mii", "Replace %s with %s?\n\nHome, friends and level stay. The save is backed up first." % (who, new), "Replace",
                                                                         lambda: self.do_replace(name, slot, who, new, file)))

    def do_replace(self, name, slot, who, new, file):
        self.work(lambda: core.replace_mii(name, slot, file), lambda _: ltdl_pads.soon(lambda: self.load_miis("%s is now %s. The save from before is under Open backups." % (who, new)) and False))

    # ---- Saves
    def saves_page(self):
        self.save_status, self.save_cards = label("", "hint", margin_top=6), box(gap=10)
        head = box(label("Saves", "cardtitle"), label("Every profile is an island of its own. Import takes a .zip or a save folder (choose its Player.sav); you can also drop the .zip on this window. "
                                                      "Whatever a change replaces is kept under Backups.", "hint"),
                   flow(Puff("Import as a new profile\u2026", lambda: self.pick("Choose a save: a .zip, or the Player.sav in a save folder", [SAVE_FILES], self.import_save)), Puff("New island\u2026", self.new_island)), self.save_status, classes=["card"])
        head.get_first_child().get_next_sibling().get_next_sibling().set_margin_top(10)
        return page(box(head, self.save_cards, gap=10, margin_top=6, margin_bottom=8), 880)

    def load_saves(self):
        empty(self.save_cards)
        for n in core.profiles():
            when, chosen = core.last_saved(n), n == core.active_profile()
            detail = datetime.datetime.fromtimestamp(when).strftime("Island last saved %-d %B %Y, %H:%M") if when else "No island yet: the game starts a new one"
            right = label("Playing on this", "chosen", wrap=False, valign=CENTER) if chosen else Puff("Play on this", lambda n=n: self.choose_profile(n))
            small = lambda text, run, tip=None, on=True: Puff(text, run, tip=tip) if on else self.off(text)
            self.save_cards.append(box(box(box(label(n, "cardtitle"), label(detail + ("  /  no mods" if core.no_mods(n) else ""), "hint"), hexpand=True), right, across=True, gap=10),
                                       flow(small("Edit save\u2026", lambda n=n: self.edit(n), "Money, island name, your name, hemisphere", bool(when)),
                                            small("Import\u2026", lambda n=n, w=when: self.import_into(n, w), "Put another save into this profile"),
                                            small("Export\u2026", lambda n=n: self.export_save(n), "This save as a .zip", bool(when)),
                                            small("Open folder", lambda n=n: self.open_path(core.PROFILES / n)), small("Backups\u2026", lambda n=n: self.backups(n), "Restore a backup, or refuse mods on this profile"),
                                            small("Shortcut", lambda n=n: self.shortcut(n), "Opens this island without the launcher")),
                                       gap=8, classes=["card"]))
        if core.game_running():
            self.save_status.set_label("The game is open: close it to import, edit or restore a save.")
            self.save_status.set_visible(True)

    @staticmethod
    def off(text):
        b = Puff(text)
        b.set_sensitive(False)
        return b

    def shortcut(self, name):
        try:
            where = core.make_shortcut(name)
        except (core.Problem, OSError) as e:
            self.note("No shortcut made: %s" % e)
            return
        self.tell("Shortcut made", "%s opens %s without the launcher, with the mods that are ticked then.\n\n%s" % (where, name,
                  "Drag it to the Dock if you like." if core.MAC else "For the Steam Deck: in Steam, choose \"Add a Non-Steam Game\" and tick it. Then it starts in Game Mode too."))

    def saves_changed(self, say):
        self.refresh()
        self.load_saves()
        self.note(say)

    def new_island(self):
        def make(name):
            core.new_profile(name)
            core.set_active(name)
            self.saves_changed("%s is ready." % name)
        self.ask_name("New island", "A name for the new profile: letters, digits and spaces.", "", make)

    def import_save(self, file):
        f = Path(file)
        name = f.stem if f.suffix.lower() == ".zip" else f.parent.parent.name if f.parent.name.lower() == "save" else f.parent.name

        def make(name):
            core.new_profile(name, file)
            core.set_active(name)
            self.saves_changed("%s holds the save you picked." % name)
        self.show_page("saves")
        self.ask_name("Import a save", "A name for the new profile. It gets a copy of the save; the file you picked stays as it is.", name if core.PROFILE.match(name) else "", make)

    def import_into(self, name, full):
        def put(file):
            go = lambda: self.work(lambda: core.replace_save(name, file), lambda _: self.saves_changed("%s now holds the save you picked.%s" % (name, " The one from before is under Backups." if full else "")))
            if full:
                self.ask("Import a save", "Put this save into the profile %s?\n\n%s\n\nThe island it has now is kept as a backup (Backups)." % (name, file), "Import", go)
            else:
                go()
        if self.closed_for("import"):
            self.pick("Choose the save to put into %s" % name, [SAVE_FILES], put)

    def export_save(self, name):
        if self.closed_for("export"):
            self.pick("Export the save of %s" % name, [("Zip file", ["*.zip"])], lambda f: self.work(lambda: core.export_save(name, f), lambda _: self.note("Exported %s to %s" % (name, f)), "Exporting..."),
                      save="%s %s.zip" % (name, datetime.date.today()))

    def backups(self, name):
        kept = core.backups(name)
        rows = box(gap=6, margin_top=8)
        mods = Gtk.CheckButton(label="No mods on this profile", active=core.no_mods(name), margin_top=10)
        mods.connect("toggled", lambda _: (core.set_no_mods(name, mods.get_active()), self.load_saves()))
        d = self.dialog("Backups of %s" % name, label("Kept before every visit with mods, import, edit and restore. Restoring keeps the save of now as a backup too.", "hint", max_width_chars=60),
                        Gtk.ScrolledWindow(child=rows, min_content_height=min(300, 54 * max(1, len(kept))), hscrollbar_policy=Gtk.PolicyType.NEVER), mods, buttons=[("Close", None)], width=560)

        def restore(b):
            d.close()
            if self.closed_for("restore"):
                self.work(lambda: core.restore(name, b), lambda _: self.saves_changed("Restored %s." % name))
        for b in kept:
            m = re.match(r"(.+)-(\d{8})-(\d{6})", b.name)
            what = "%s, %s" % (m[1].replace("-", " ").capitalize(), datetime.datetime.strptime(m[2] + m[3], "%Y%m%d%H%M%S").strftime("%-d %B %Y, %H:%M")) if m else b.name
            rows.append(box(label(what, "label", hexpand=True, valign=CENTER), Puff("Restore", lambda b=b: restore(b), "small"), across=True, gap=8))
        if not kept:
            rows.append(label("No backups yet.", "note"))

    def edit(self, name, slot=None, who=None):
        """The save editor: an island's values, or one Mii's."""
        if not self.closed_for("edit the save" if slot is None else "edit a Mii"):
            return

        def show(values):
            read, was, rows = {}, {}, []
            for v in values:
                was[v["key"]] = str(v["value"])
                if v["kind"] == "enum":
                    keys, words = [k for k, _ in v["choices"]], [w for _, w in v["choices"]]
                    if v["value"] not in keys:
                        keys, words = [v["value"]] + keys, ["(not set)"] + words
                    c = self.drop_down(words)
                    c.set_selected(keys.index(v["value"]))
                    read[v["key"]] = lambda c=c, keys=keys: str(keys[c.get_selected()])
                    hint = ""
                else:
                    c = Gtk.Entry(text=str(v["value"]), activates_default=True)
                    read[v["key"]] = c.get_text
                    hint = "up to %d letters" % v["max"] if v["kind"] == "text" else "%d to %d" % (v["min"], v["max"])
                rows.append(row(v["label"], hint, c, 230))
            wrong = label("", "hint", "problem", margin_top=6)

            def save():
                changes = {k: get() for k, get in read.items() if get() != was[k]}
                if not changes:
                    return None

                def run():
                    try:
                        core.edit_values(name, changes, slot)
                        ltdl_pads.soon(done)
                    except core.Problem as e:
                        ltdl_pads.soon(lambda m=str(e): wrong.set_label(m) and False)
                threading.Thread(target=run, daemon=True).start()
                return "stay"

            def done():
                d.close()
                say = "Saved %s. The save from before is under Backups." % (who or name)
                self.saves_changed(say)
                if slot is not None:
                    self.load_miis(say)
                return False
            d = self.dialog("Edit %s" % (who or name), label("The save is backed up before anything is written." + ("" if slot is not None else " Miis are edited on the Miis page."), "hint"),
                            Gtk.ScrolledWindow(child=box(*rows, margin_end=8), min_content_height=min(520, 58 * len(rows)), hscrollbar_policy=Gtk.PolicyType.NEVER), wrong, buttons=[("Save", save), ("Cancel", None)], width=560)
        self.work(lambda: core.values(name, slot), show)

    # ---- Settings
    def settings_page(self):
        self.set_status, self.controls, self.sections, self.jump = label("", "hint", align=CENTER, hexpand=True), {}, {}, Gtk.Grid(column_homogeneous=True, column_spacing=6, row_spacing=6)
        look = self.look_card()
        self.file_button = Puff("Open file", lambda: self.open_path(core.INI), "small", side=13)
        self.defaults_button = Puff("Restore defaults", lambda: self.ask("Restore defaults", "Put every game setting back to its default?", "Restore", lambda: (core.restore_defaults(), self.load_settings(), self.note("The game settings are back to their defaults."))), "small", side=13)
        game = box(box(label("Game settings", "cardtitle"), label("The game's %s settings. They are saved at once and apply the next time the game starts." % core.MACHINE, "hint"), hexpand=True), self.file_button, self.defaults_button, across=True, gap=6, classes=["card"])
        sections, cards = {"Look": [look]}, {}                  # one section at a time: its cards
        for key, section, name, hint, default, choices in core.SETTINGS:
            if section not in cards:
                cards[section] = box(label(section, "cardtitle"), classes=["card"])
                sections[section] = [game, cards[section]]
            cards[section].append(row(name, hint, self.setting(key, default, choices)))
        fixes = Gtk.CheckButton(label="Use LTDLauncher's renderer fixes", active=core.options().get("renderer_fixes", True), margin_top=8)
        fixes.connect("toggled", lambda _: core.set_option("renderer_fixes", fixes.get_active()))
        fix_card = box(label("Renderer fixes", "cardtitle"), label("Empty Mii portraits, freezes and black flashes%s. Leave them on, unless the picture is wrong." % ("" if core.MAC else ", mostly on AMD graphics"), "hint"), fixes, classes=["card"])
        sections["Renderer fixes"] = [fix_card]
        self.diagnostics, self.activity = label("No session yet in this launcher window.", "hint"), label("", "hint", selectable=True)
        about = box(label("Launcher", "cardtitle"), label("Everything is in one folder:\n%s" % core.ROOT, "hint", selectable=True), classes=["card"])
        diagnose = box(box(label("Diagnostics", "cardtitle", hexpand=True, valign=CENTER), Puff("Logs folder", lambda: self.open_path(core.DATA / "logs"), "small"), across=True), self.diagnostics,
                       Gtk.Expander(label="Session activity", child=self.activity, margin_top=8), classes=["card"])
        self.game_cards = list(cards.values())
        sections["Launcher"] = [about, diagnose]
        for i, (name, shown) in enumerate(sections.items()):
            b = Puff(name, lambda n=name: self.show_section(n), "small", side=6)
            self.sections[name] = b, shown
            self.jump.attach(b, i % 4, i // 4, 1, 1)
        self.settings_view = page(box(label("Settings", "title", align=CENTER, hexpand=True), self.jump, self.set_status, look, game, *cards.values(), fix_card, about, diagnose,
                                      gap=10, classes=["panel"], margin_top=10, margin_bottom=14, margin_start=13, margin_end=13), 730)
        self.show_section("Look")
        return self.settings_view

    def show_section(self, name):
        for n, (button, cards) in self.sections.items():
            button.mark(n == name)
            for c in cards:
                c.set_visible(c in self.sections[name][1])
        self.settings_view.get_vadjustment().set_value(0)

    def setting(self, key, default, choices):
        """One game setting as the Windows launcher shows it: a tick, a slider, a text or a list."""
        def save(value):
            if self.loading or value == core.get_setting(key):
                return
            try:
                core.set_setting(key, value)
                self.note("Saved.")
            except (core.Problem, OSError) as e:
                self.note(str(e))
        if choices is None:
            entry = Gtk.Entry(max_length=64, hexpand=True, width_chars=8)
            use = lambda *_: save(entry.get_text().strip() or default)
            entry.connect("activate", use)
            self.controls[key] = entry.set_text
            return box(entry, Puff("Apply", use, "small", side=12), across=True, gap=6)
        values = [v for v, _ in choices]
        if set(values) == {"on", "off"}:
            b = Gtk.CheckButton()
            b.connect("toggled", lambda _: (b.set_label("On" if b.get_active() else "Off"), save("on" if b.get_active() else "off")))
            self.controls[key] = lambda v: (b.set_active(v == "on"), b.set_label("On" if v == "on" else "Off"))
            return b
        if key == "volume":
            value, control, s = self.slider(0, 100, 10, lambda v: (value.set_label("%d" % v), save(str(v))))
            self.controls[key] = lambda v: (s.set_value(float(v) if v.isdigit() else 100), value.set_label(v))
            return control
        d = self.drop_down([w for _, w in choices])
        d.connect("notify::selected", lambda *_: save(values[d.get_selected()]) if d.get_selected() < len(values) else None)
        self.controls[key] = lambda v: d.set_selected(next((i for i, x in enumerate(values) if x.lower() == v.lower()), Gtk.INVALID_LIST_POSITION))
        return d

    def load_settings(self):
        self.loading = True
        for key, show in self.controls.items():
            show(str(core.get_setting(key)))
        self.loading = False

    # ---- files dropped on the window or opened with it
    def dropped(self, _target, files, _x, _y):
        for f in files.get_files():
            if f.get_path():
                self.take_file(f.get_path())
                return True
        return False

    def take_file(self, file):
        kind = Path(file).suffix.lower()
        if kind == ".ltdlmod":
            self.install_mod(file)
        elif kind == ".ltdllook":
            self.load_look_file(file)
        elif kind == ".zip":
            self.install_mod(file) if core.holds_mod(file) else self.import_save(file)
        elif kind in (".ltdmii", ".ltd"):
            self.show_page("miis")
            GLib.timeout_add(300, self.when_idle, lambda: self.import_mii(file))
        else:
            self.note("This launcher does not know that kind of file.")

    def when_idle(self, run):
        if self.busy:
            return True
        run()
        return False

    def closing(self, _win):
        if self.visit is not None:
            self.ask("The game is still open", "Close the launcher anyway? The game keeps running.", "Close", self.loop.quit)
            return True
        self.loop.quit()
        return False


def run(file=None):
    GLib.set_prgname("ltdlauncher")                             # the name of the menu entry: the task bar shows its icon
    GLib.set_application_name("LTDLauncher")
    if not Gtk.init_check():
        raise RuntimeError("no display")
    return Launcher(file).run()
