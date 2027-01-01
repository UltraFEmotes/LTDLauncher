"""The Controls page of the Linux launcher: click a button on the picture, press the one you want.
It talks to the game's own controller code (tomodachi_pads --pad-serve, renderer/changed/runtime/nnpad_serve.c), so what it
shows and changes is exactly what the game will do."""
import math
import os
from pathlib import Path
import shutil
import subprocess
import threading

from gi.repository import Gdk, GLib, Graphene, Gtk

import ltdl_core as core
import ltdl_look as L

TARGETS = ("A", "B", "X", "Y", "Left stick press", "Right stick press", "L", "R", "ZL", "ZR", "Plus", "Minus", "Left", "Up", "Right", "Down",
           "Left stick left", "Left stick up", "Left stick right", "Left stick down", "Right stick left", "Right stick up", "Right stick right", "Right stick down")
LEFT, RIGHT = (8, 6, 11, 17, 19, 16, 18, 4, 13, 15, 12, 14), (9, 7, 10, 2, 0, 1, 3, 21, 23, 20, 22, 5)
KEYBOARD = -1


# ---------------------------------------------------------------- the line to the game's controller code
def soon(fn, *args):
    """Runs fn in the window's loop. Not as an idle job: on a slow computer the moving background keeps those waiting forever."""
    GLib.idle_add(fn, *args, priority=GLib.PRIORITY_DEFAULT)


class Link:
    """What the controller part says, taken in line by line; `said(what, parts)` after each whole message."""
    def __init__(self, said=None, command=None, env=None, cwd=None):
        self.pads, self.maps, self.keys, self.states, self.said = [], {}, [""] * 24, {}, said
        self.reading, self.left, self.closed, self.process = None, 0, False, None
        if command:
            self.process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", bufsize=1)
            threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        for line in self.process.stdout:
            if line.startswith("@"):
                soon(self.tell, line)
        self.process.wait()
        soon(self.tell, "@gone")

    def tell(self, line):
        if not self.closed:
            found = self.take(line)
            if found and self.said:
                self.said(*found)
        return False

    def say(self, line):
        try:
            if self.process and not self.closed:
                self.process.stdin.write(line + "\n")
                self.process.stdin.flush()
        except (OSError, ValueError):
            pass

    def take(self, line):
        """(name, parts) of a whole message, or None."""
        if not line.startswith("@"):
            return None
        w = line[1:].rstrip("\r\n").split("\t")

        def n(i, base=10):
            try:
                return int(w[i], base)
            except (IndexError, ValueError):
                return -1

        def s(i):
            return w[i] if i < len(w) else ""

        if w[0] == "pads":
            self.reading, self.left = [], n(1)
        elif w[0] == "pad":
            if self.reading is None:
                return None
            self.reading.append((n(1), n(2), s(3), s(4)))
            self.left -= 1
        elif w[0] == "map":
            if 0 <= n(2) < 24:
                self.maps.setdefault(n(1), [("", False)] * 24)[n(2)] = (s(4), n(3) > 0)
            return None
        elif w[0] == "key":
            if 0 <= n(1) < 24:
                self.keys[n(1)] = s(2)
            return None
        elif w[0] == "state":
            self.states[n(1)] = (max(0, n(2, 16)), *(max(-1.0, min(1.0, n(i) / 32767 if i < len(w) else 0)) for i in (3, 4, 5, 6)))
        if w[0] in ("pads", "pad"):
            if self.left > 0:
                return None
            self.pads, self.reading = self.reading, None
            here = {p[0] for p in self.pads}
            self.maps, self.states = ({k: v for k, v in d.items() if k in here} for d in (self.maps, self.states))
            return "pads", w[1:]
        return {"mapend": "map", "keyend": "keys"}.get(w[0], w[0]), w[1:]

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.process:
            try:
                self.process.stdin.close()                      # it ends when its input ends
            except OSError:
                pass


def command():
    """The controller part: the game's own program under another name."""
    if core.missing_parts():
        raise core.Problem("Finish the setup first, then your controls show up here.")
    game, own = core.WORK / "tomodachi_native", core.WORK / "tomodachi_pads"
    if not own.exists() or (own.stat().st_size, int(own.stat().st_mtime)) != (game.stat().st_size, int(game.stat().st_mtime)):
        new = own.with_suffix(".new")
        shutil.copy2(game, new)
        new.replace(own)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RECOMP_", "SSBU_", "TOMO_", "LTD_"))}
    env["SSBU_CONFIG"] = str(core.CONTROLS)
    return [str(own), "--pad-serve"], env, str(core.WORK)


def plugged_in():
    """A cheap look before the controller part is started; macOS has no such list, so there it always starts."""
    return core.MAC or any(Path("/dev/input").glob("js*"))


class Walk:
    """A controller moves through the launcher: stick or cross to the next thing that way, A presses it, B goes back, L and R
    turn the pages, Plus opens the island. Its line runs while the launcher is in front and no game is open; the Controls
    page borrows it, so that two programs never hold one controller."""
    WAYS = ((12, 16, Gtk.DirectionType.LEFT), (13, 17, Gtk.DirectionType.UP), (14, 18, Gtk.DirectionType.RIGHT), (15, 19, Gtk.DirectionType.DOWN))
    FIRST, NEXT = 380, 130                             # ms until a held direction repeats, and between two repeats

    def __init__(self, launcher):
        self.launcher, self.link, self.down, self.way, self.timer, self.fails, self.greeted = launcher, None, {}, None, 0, 0, False
        GLib.timeout_add(700, self.look)

    @staticmethod
    def front():
        return next((w for w in Gtk.Window.list_toplevels() if w.is_active()), None)

    def free(self):
        l = self.launcher
        return l.visit is None and not l.busy and not getattr(l, "was_occupied", False)

    def look(self):
        """Every moment: is the line needed?"""
        want = self.free() and self.front() is not None and self.launcher.pads.link is None and self.fails < 3 and not core.missing_parts()
        if want and not self.link and plugged_in():
            try:
                self.link = Link(self.told, *command())
            except (core.Problem, OSError):
                self.fails += 1
        elif self.link and not want:
            self.close()
        return True

    def give(self):
        """The line, for the Controls page."""
        link, self.link = self.link, None
        self.turn(None)
        return link

    def take(self, link):
        """The Controls page is done with its line."""
        if self.link or link.closed or not self.free():
            link.close()
        else:
            self.link, link.said = link, self.told

    def close(self):
        if self.link:
            self.link.close()
        self.link, self.down = None, {}
        self.turn(None)

    def told(self, what, parts):
        if what == "state":
            index = int(parts[0]) if parts and parts[0].isdigit() else -1
            self.state(index, self.link.states.get(index, (0,)))
        elif what == "pads":
            self.down = {k: v for k, v in self.down.items() if k in {p[0] for p in self.link.pads}}
            if self.link.pads and not self.greeted:
                self.greeted = True
                self.launcher.note("Controller: A presses, B goes back, L and R turn the pages, + opens your island.")
        elif what in ("error", "gone"):
            self.fails += 1
            self.close()

    def state(self, index, state, quiet=False):
        """The buttons of one controller now; quiet: they are meant for something else (a button being changed)."""
        now = {i for i in range(24) if state[0] >> i & 1}
        fresh, self.down[index] = now - self.down.get(index, now), now
        if quiet or not self.front():
            self.turn(None)
            return
        self.turn(next((way for a, b, way in self.WAYS if a in now or b in now), None))
        for button in sorted(fresh):
            self.press(button)

    def turn(self, way):
        if way == self.way:
            return
        self.way = way
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if way is not None:
            self.move()
            self.timer = GLib.timeout_add(self.FIRST, self.again, True)

    def again(self, first=False):
        self.move()
        if first:
            self.timer = GLib.timeout_add(self.NEXT, self.again)
            return False
        return True

    def move(self):
        w = self.front()
        if not w:
            return
        at = w.get_focus()
        list_ = at.get_ancestor(Gtk.Popover) if at else None
        if isinstance(at, Gtk.Scale) and self.way in (Gtk.DirectionType.LEFT, Gtk.DirectionType.RIGHT):
            a = at.get_adjustment()
            a.set_value(a.get_value() + a.get_step_increment() * (1 if self.way == Gtk.DirectionType.RIGHT else -1))
        elif list_:
            list_.child_focus(self.way)
        elif at and at.get_mapped():
            to = self.nearest(w, at)
            to.grab_focus() if to else self.scroll(w)          # nothing more that way: the page scrolls on
        else:
            self.begin(w)
        w.set_focus_visible(True)

    PASS = (Gtk.ScrolledWindow, Gtk.Viewport, Gtk.FlowBox, Gtk.FlowBoxChild, Gtk.Stack, Gtk.Label)

    def places(self, w):
        """Everything in a window that can take the keyboard."""
        if not w.get_mapped() or not w.is_sensitive() or isinstance(w, Gtk.Popover):
            return
        if w.get_focusable() and not isinstance(w, self.PASS):
            yield w
        if not isinstance(w, (Gtk.Editable, Gtk.Scale)):
            child = w.get_first_child()
            while child:
                yield from self.places(child)
                child = child.get_next_sibling()

    def nearest(self, w, at):
        """The next thing in the direction held. GTK's own search stops at rows that have something at their right end only."""
        D, view = Gtk.DirectionType, at.get_ancestor(Gtk.ScrolledWindow)
        ok, a = at.compute_bounds(w)
        ax, ay, aw, ah = (a.get_x(), a.get_y(), a.get_width(), a.get_height()) if ok else (0, 0, 0, 0)
        best = {}
        for to in self.places(w):
            ok, b = to.compute_bounds(w)
            if to is at or not ok:
                continue
            x, y, wide, high = b.get_x(), b.get_y(), b.get_width(), b.get_height()
            far = {D.DOWN: y - ay - ah, D.UP: ay - y - high, D.RIGHT: x - ax - aw, D.LEFT: ax - x - wide}[self.way]
            up = self.way in (D.UP, D.DOWN)
            beside = max(0, x - ax - aw, ax - x - wide) if up else max(0, y - ay - ah, ay - y - high)
            if far < -5 or (beside and not up):                # sideways stays in the row
                continue
            off = abs(x + wide / 2 - ax - aw / 2) if up else abs(y + high / 2 - ay - ah / 2)
            score, same = far + beside * .2 + off * .01, to.get_ancestor(Gtk.ScrolledWindow) is view
            if same not in best or score < best[same][0]:
                best[same] = (score, to)
        return best.get(True, best.get(False, (0, None)))[1]    # the same page first, then the rest of the window

    def scroll(self, w):
        view = self.view(w)
        if view and self.way in (Gtk.DirectionType.UP, Gtk.DirectionType.DOWN):
            a = view.get_vadjustment()
            a.set_value(a.get_value() + (90 if self.way == Gtk.DirectionType.DOWN else -90))

    def view(self, w):
        """The page that scrolls."""
        if isinstance(w, Gtk.ScrolledWindow):
            return w if w.get_mapped() else None
        child = w.get_first_child()
        while child:
            found = None if isinstance(child, Gtk.Popover) else self.view(child)
            if found:
                return found
            child = child.get_next_sibling()

    def begin(self, w):
        """Where a window starts."""
        if w is self.launcher.win:
            self.launcher.tabs[self.launcher.stack.get_visible_child_name()].grab_focus()
        elif w.get_default_widget():
            w.get_default_widget().grab_focus()
        else:
            w.child_focus(Gtk.DirectionType.TAB_FORWARD)

    def press(self, button):
        w, l = self.front(), self.launcher
        at = w.get_focus()
        list_ = at.get_ancestor(Gtk.Popover) if at else None
        if button == 0:
            at.activate() if at and at.get_mapped() else self.begin(w)
            w.set_focus_visible(True)
        elif button == 1:
            if list_:
                list_.popdown()
            elif w is not l.win:
                w.close()
            else:
                l.show_page("play")
                self.begin(w)
        elif w is l.win and not list_ and button in (6, 7):
            names = list(l.tabs)
            l.show_page(names[(names.index(l.stack.get_visible_child_name()) + (1 if button == 7 else -1)) % len(names)])
            self.begin(w)
            w.set_focus_visible(True)
        elif w is l.win and not list_ and button == 10 and l.visit_button.get_sensitive():
            l.show_page("play")
            l.visit_button.grab_focus()
            l.start_visit()


def game_key(key):
    """A GTK key as the number the game's controls file knows (Windows' key numbers); 0: it has none."""
    low = Gdk.keyval_to_lower(key)
    if ord("a") <= low <= ord("z"):
        return low - 32
    if ord("0") <= key <= ord("9"):
        return key
    if Gdk.KEY_KP_0 <= key <= Gdk.KEY_KP_9:
        return 0x60 + key - Gdk.KEY_KP_0
    return {Gdk.KEY_Left: 0x25, Gdk.KEY_Up: 0x26, Gdk.KEY_Right: 0x27, Gdk.KEY_Down: 0x28, Gdk.KEY_Return: 0x0D, Gdk.KEY_KP_Enter: 0x0D, Gdk.KEY_BackSpace: 0x08, Gdk.KEY_space: 0x20,
            Gdk.KEY_Shift_L: 0x10, Gdk.KEY_Shift_R: 0x10, Gdk.KEY_Control_L: 0x11, Gdk.KEY_Control_R: 0x11, Gdk.KEY_Alt_L: 0x12, Gdk.KEY_Alt_R: 0x12, Gdk.KEY_equal: 0xBB, Gdk.KEY_minus: 0xBD,
            Gdk.KEY_KP_Add: 0x6B, Gdk.KEY_KP_Subtract: 0x6D, Gdk.KEY_Page_Up: 0x21, Gdk.KEY_Page_Down: 0x22}.get(key, 0)


# ---------------------------------------------------------------- the picture
W, H = 440, 312
BODY = "M 96,66 C 130,54 310,54 344,66 C 392,74 408,124 420,204 C 430,264 420,299 394,300 C 366,301 352,260 330,236 C 318,226 122,226 110,236 C 88,260 74,301 46,300 C 20,299 10,264 20,204 C 32,124 48,74 96,66 Z"
SHOULDER = {6: "M 70,66 C 82,40 128,33 172,35 L 172,58 C 134,56 104,58 80,72 Z", 8: "M 84,40 C 92,14 128,6 164,8 L 168,29 C 132,28 106,31 88,42 Z"}
STICKS, CROSS, FACE = ((108, 124), (276, 184)), (164, 184), (332, 124)
ROUND = {0: (FACE[0] + 27, FACE[1], 14.5), 1: (FACE[0], FACE[1] + 27, 14.5), 2: (FACE[0], FACE[1] - 27, 14.5), 3: (FACE[0] - 27, FACE[1], 14.5), 4: (*STICKS[0], 18), 5: (*STICKS[1], 18), 10: (262, 100, 11), 11: (178, 100, 11)}
BARS = {12: (CROSS[0] - 33, CROSS[1] - 10, 23, 20), 13: (CROSS[0] - 10, CROSS[1] - 33, 20, 23), 14: (CROSS[0] + 10, CROSS[1] - 10, 23, 20), 15: (CROSS[0] - 10, CROSS[1] + 10, 20, 23)}
LETTERS = ((0, "A", 14), (1, "B", 14), (2, "X", 14), (3, "Y", 14), (10, "+", 17), (11, "-", 17), (8, "ZL", 12), (9, "ZR", 12), (6, "L", 12), (7, "R", 12))
SPOTS = {8: (130, 19), 9: (W - 130, 19), 6: (126, 45), 7: (W - 126, 45)}


def outline(cr, i):
    """The shape of target i as the current path."""
    cr.new_path()
    if i in ROUND:
        cr.arc(*ROUND[i], 0, 2 * math.pi)
    elif i in BARS:
        x, y, w, h = BARS[i]
        cr.rectangle(x, y, w, h)
    elif i in (6, 7, 8, 9):
        cr.save()
        if i in (7, 9):
            cr.translate(W, 0)
            cr.scale(-1, 1)
        L.path(cr, SHOULDER[i if i in SHOULDER else i - 1])
        cr.restore()
    else:                                                       # the ring of a stick: left, up, right, down
        (x, y), mid = STICKS[(i - 16) // 4], math.radians((180, 270, 0, 90)[i % 4])
        cr.arc(x, y, 35, mid - math.radians(40), mid + math.radians(40))
        cr.arc_negative(x, y, 21.5, mid + math.radians(40), mid - math.radians(40))
        cr.close_path()


class PadPicture(Gtk.Widget):
    """The controller: every button can be clicked, and lights up while it is pressed on the real one."""
    __gtype_name__ = "LtdlPadPicture"

    def __init__(self, picked, look, texture):
        super().__init__(hexpand=True, valign=Gtk.Align.CENTER)
        self.picked, self.look, self.texture, self.state, self.over, self.waiting = picked, look, texture, (0, 0, 0, 0, 0), -1, -1
        move = Gtk.EventControllerMotion()
        move.connect("motion", lambda _c, x, y: self.hover(self.at(x, y)))
        move.connect("leave", lambda _c: self.hover(-1))
        self.add_controller(move)
        click = Gtk.GestureClick()
        click.connect("released", lambda _g, _n, x, y: self.picked(self.at(x, y)) if self.at(x, y) >= 0 else None)
        self.add_controller(click)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Picture of a controller. The same buttons are in the lists beside it."])

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, way, across):
        if way == Gtk.Orientation.HORIZONTAL:
            return 200, W, -1, -1
        n = int(H * min(1.25, (across if across > 0 else W) / W))
        return n, n, -1, -1

    def place(self):
        k = min(self.get_width() / W, self.get_height() / H)
        return k, (self.get_width() - W * k) / 2

    def at(self, x, y):
        import cairo
        k, left = self.place()
        if k <= 0:
            return -1
        cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
        for i in range(24):
            outline(cr, i)
            if cr.in_fill((x - left) / k, y / k):
                return i
        return -1

    def hover(self, i):
        if i != self.over:
            self.over = i
            self.queue_draw()

    def show_state(self, state=(0, 0, 0, 0, 0), waiting=None):
        waiting = self.waiting if waiting is None else waiting
        if (state, waiting) != (self.state, self.waiting):
            self.state, self.waiting = state, waiting
            self.queue_draw()

    def do_snapshot(self, snapshot):
        import cairo
        w, h, zoom, c = self.get_width(), self.get_height(), self.get_scale_factor(), self.look.colours
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, w * zoom), max(1, h * zoom))
        cr = cairo.Context(s)
        k, left = self.place()
        cr.scale(zoom, zoom)
        cr.translate(left, 0)
        cr.scale(k, k)
        bits, lx, ly, rx, ry = self.state

        def ink(name, line=0.0):
            cr.set_source_rgba(*c[name])
            cr.set_line_width(line) if line else None

        def part(i, dx=0.0, dy=0.0):
            cr.save()
            cr.translate(dx, dy)
            outline(cr, i)
            ink("Gold" if bits >> i & 1 or i == self.waiting else "Cream")
            cr.fill_preserve()
            ink(*(("Orange", 3.5) if i == self.waiting else ("Ink", 2.5) if i == self.over else ("EdgeStrong", 1.5)))
            cr.stroke()
            cr.restore()
        for i in (8, 9, 6, 7):
            part(i)
        cr.new_path()
        L.path(cr, BODY)
        ink("Paper")
        cr.fill_preserve()
        ink("EdgeStrong", 2)
        cr.stroke()
        for x, y in STICKS:
            cr.arc(x, y, 37, 0, 2 * math.pi)
            ink("Shade")
            cr.fill_preserve()
            ink("EdgeStrong", 1.5)
            cr.stroke()
        for i in range(16, 24):
            part(i)
        part(4, lx * 7, -ly * 7)
        part(5, rx * 7, -ry * 7)
        for i in (10, 11, 12, 13, 14, 15, 0, 1, 2, 3):
            part(i)
        ink("EdgeStrong", 1.5)                                  # Home and Capture: the system's own
        cr.arc(248, 134, 8, 0, 2 * math.pi)
        cr.stroke()
        cr.rectangle(185, 127, 14, 14)
        cr.stroke()
        font = self.get_pango_context().get_font_description().get_family() or "Sans"
        cr.select_font_face(font.split(",")[0].strip('" '), cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        for i, text, size in LETTERS:
            x, y = SPOTS.get(i) or ROUND[i][:2]
            cr.set_font_size(size)
            t = cr.text_extents(text)
            ink("GoldInk" if bits >> i & 1 or i == self.waiting else "Ink")
            cr.move_to(x - t.width / 2 - t.x_bearing, y - t.height / 2 - t.y_bearing)
            cr.show_text(text)
        snapshot.append_texture(self.texture(s), Graphene.Rect().init(0, 0, w, h))


# ---------------------------------------------------------------- the page
class Controls:
    """`ui` is ltdl_window: its buttons, cards and labels."""
    def __init__(self, launcher, ui):
        self.launcher, self.ui, self.link, self.shown, self.waiting, self.chosen, self.before, self.start = launcher, ui, None, KEYBOARD, -1, False, [], command
        self.status, self.prompt = ui.label("", "note"), ui.label("", "label", align=ui.CENTER, hexpand=True, margin_top=4, margin_bottom=8)
        self.prompt.add_css_class("prompt")
        self.chips, self.rows = ui.box(across=True, gap=8, halign=ui.CENTER), {}
        self.help = ui.box(*(ui.box(ui.label(a, "label"), ui.label(b, "hint"), hexpand=True) for a, b in (
            ("Switch", "Pro Controller or Joy-Con: hold its small Sync button until the lights run, and add it in your system's Bluetooth settings. A Pro Controller also works with its cable."),
            ("Switch 2", "Plug it in with its cable. Your system has to know it, Linux 7.4 and newer do. Over Bluetooth it works in the Windows launcher only, for now."),
            ("Xbox, PlayStation and others", "Plug it in, or add it in your system's Bluetooth settings. Then it shows up here."))), across=True, gap=16, homogeneous=True, margin_top=11, visible=False)
        self.art = PadPicture(self.ask, ui.Look, ui.texture)
        self.rumble = ui.Puff("Test rumble", lambda: self.say("rumble %d" % self.shown), width=140)
        self.first = ui.Puff("Make it player 1", lambda: self.say("player %d 0" % self.shown), width=170)
        head = ui.box(ui.box(ui.label("Controls", "cardtitle"), self.status, hexpand=True, valign=ui.CENTER), ui.Puff("Connect a controller", lambda: self.help.set_visible(not self.help.get_visible()), width=212),
                      ui.Puff("Open controllers.ini", lambda: launcher.open_path(core.CONTROLS), "small", side=13, tip="Stick dead zones, trigger points and rumble strength"), across=True, gap=12)
        middle = ui.box(self.side(LEFT), self.art, self.side(RIGHT), across=True, gap=14)
        self.card = ui.box(self.chips, self.prompt, middle, ui.box(ui.Puff("Back to normal", self.reset, width=160), self.rumble, self.first, across=True, gap=8, halign=ui.CENTER, margin_top=12), classes=["card"])
        self.view = ui.page(ui.box(ui.box(head, self.help, classes=["card"]), self.card, gap=10, margin_top=6, margin_bottom=8), 960)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _c, key, *_: self.key(key))
        launcher.win.add_controller(keys)

    def side(self, targets):
        column = self.ui.box(gap=4)
        column.set_size_request(190, -1)
        for t in targets:
            name, value = self.ui.label(self.short(TARGETS[t]), "bold", wrap=False), self.ui.label("", wrap=False, hexpand=True, align=self.ui.END, ellipsize=self.ui.Pango.EllipsizeMode.END)
            b = Gtk.Button(child=self.ui.box(name, value, across=True, gap=8))
            b.add_css_class("keyrow")
            b.connect("clicked", lambda _b, t=t: self.ask(t))
            over = Gtk.EventControllerMotion()
            over.connect("enter", lambda *_a, t=t: self.art.hover(t))
            over.connect("leave", lambda *_: self.art.hover(-1))
            b.add_controller(over)
            self.rows[t] = (b, value)
            column.append(b)
        return column

    @staticmethod
    def short(text):
        return text.replace("Left stick ", "Stick ").replace("Right stick ", "Stick ")

    def say(self, line):
        if self.link:
            self.link.say(line)

    # ---- open and closed: it only runs while the page is shown
    def open(self):
        if self.link:
            return
        self.shown, self.chosen, self.waiting = KEYBOARD, False, -1
        try:
            self.link = self.launcher.walk.give()
            if self.link:
                self.link.said = self.told
                soon(lambda: self.link and self.told("pads", []) and False)
            else:
                self.link = Link(self.told, *self.start())
            self.status.set_label("Changes work in the running game right away." if core.game_running() else "Plugged in controllers show up by themselves.")
        except (core.Problem, OSError) as e:
            self.status.set_label(str(e))
        self.show()

    def close(self):
        link, self.link, self.waiting = self.link, None, -1
        if link:
            self.launcher.walk.take(link)

    def told(self, what, parts):
        at = lambda i: parts[i] if i < len(parts) else ""
        if what == "pads":
            here = sorted(self.link.pads, key=lambda p: p[1] if p[1] >= 0 else 99)
            if self.shown not in [p[0] for p in here]:
                self.shown = KEYBOARD
                self.stop()
            if self.shown == KEYBOARD and not self.chosen and here:
                self.shown = here[0][0]
                self.stop()
            self.show()
        elif what in ("map", "keys"):
            self.show()
        elif what == "state":
            self.art.show_state(self.link.states.get(self.shown, (0, 0, 0, 0, 0)))
            index = int(at(0)) if at(0).isdigit() else -1
            self.launcher.walk.state(index, self.link.states.get(index, (0,)), quiet=self.waiting >= 0)
        elif what == "bind" and at(2) == "done":
            t, self.waiting, now = self.waiting, -1, self.link.maps.get(self.shown)
            if t >= 0 and now:
                moved = [i for i in range(24) if i != t and self.before and now[i][0] != self.before[i]]
                self.prompt.set_label("%s is on %s now.%s" % (TARGETS[t], now[t][0], " %s moved to %s." % (TARGETS[moved[0]], now[moved[0]][0]) if moved else ""))
            self.show()
        elif what == "bind" and at(2) == "cancel" and self.waiting >= 0:
            self.stop()
            self.prompt.set_label("Nothing changed. " + self.idle())
            self.show()
        elif what == "badkey":
            self.prompt.set_label("That key can't be used: Esc, Tab and the F keys belong to the game window. Try another one.")
        elif what in ("error", "gone"):
            self.close()
            self.status.set_label("The controller part closed. Open this page again.")
            self.show()

    # ---- what is shown
    def idle(self):
        return "" if not self.link else "Click a button, then press the key you want for it." if self.shown == KEYBOARD else "Click a button, then press the one you want on your controller."

    def show(self):
        pads = self.link.pads if self.link else []
        self.card.set_sensitive(self.link is not None)
        self.ui.empty(self.chips)
        for index, name in [(p[0], p[3] + (" (player %d)" % (p[1] + 1) if p[1] > 0 else "")) for p in pads] + [(KEYBOARD, "Keyboard")]:
            chip = self.ui.Puff(name, lambda i=index: self.choose(i), side=20)
            chip.mark(index == self.shown)
            self.chips.append(chip)
        now = self.link.maps.get(self.shown) if self.link else None
        for t, (b, value) in self.rows.items():
            text, changed = (self.link.keys[t].replace(" / ", ", "), False) if self.link and self.shown == KEYBOARD else now[t] if now else ("", False)
            value.set_label(self.short(text))
            (value.add_css_class if changed else value.remove_css_class)("moved")
            (b.add_css_class if t == self.waiting else b.remove_css_class)("asked")
            b.update_property([Gtk.AccessibleProperty.LABEL], ["%s: %s. Change" % (TARGETS[t], text or "nothing")])
        pad = next((p for p in pads if p[0] == self.shown), None)
        self.rumble.set_visible(pad is not None)
        self.first.set_visible(pad is not None and pad[1] != 0)
        if self.waiting < 0 and not self.prompt.get_label() or not self.link:
            self.prompt.set_label(self.idle())
        self.art.show_state(self.link.states.get(self.shown, (0, 0, 0, 0, 0)) if self.link else (0, 0, 0, 0, 0), self.waiting)

    def choose(self, index):
        self.stop()
        self.shown, self.chosen = index, True
        self.prompt.set_label(self.idle())
        self.show()

    # ---- changing a button
    def ask(self, target):
        if not self.link:
            return
        if self.shown != KEYBOARD:
            self.before = [x[0] for x in self.link.maps.get(self.shown, [])]
            self.say("stop")
            self.say("bind %d %d" % (self.shown, target))
        self.waiting = target
        self.prompt.set_label("Press the %s you want for %s. Esc keeps it as it is." % ("key" if self.shown == KEYBOARD else "button", TARGETS[target]))
        self.show()

    def stop(self):
        if self.waiting >= 0 and self.shown != KEYBOARD:
            self.say("stop")
        self.waiting = -1
        self.prompt.set_label(self.idle())

    def key(self, key):
        """A key while the page waits for one; True: it was used up here."""
        if self.waiting < 0 or not self.view.get_mapped():
            return False
        if key == Gdk.KEY_Escape:
            self.stop()
            self.show()
        elif self.shown == KEYBOARD:
            t, self.waiting = self.waiting, -1
            self.prompt.set_label("%s is on %s now." % (TARGETS[t], Gdk.keyval_name(Gdk.keyval_to_upper(key))))
            self.say("key %d %d" % (t, game_key(key)))
            self.show()
        return True

    def reset(self):
        self.stop()
        self.say("keyreset" if self.shown == KEYBOARD else "reset %d" % self.shown)
        self.prompt.set_label("The keys are back to normal." if self.shown == KEYBOARD else "The buttons are back to normal.")
