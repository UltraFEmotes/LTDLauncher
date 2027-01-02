"""LTDSDK as a library: one Python file is one mod. Press Run in your editor and the mod is made.

    from ltdsdk import Mod

    mod = Mod("Yoink", author="You", description="Grabbing is more fun now.")
    mod.text("Hold to grab", "Yoink!")
    mod.food("Pizza", "PizzaRoll", title="pizza roll", price=450)
    mod.when("marry", say="{mii} and {other} are married!", money=5000)
    mod.save()

save() writes Yoink-1.0.0.ltdlmod beside your file, ready to share. install() also puts it into LTDLauncher.
Everything here uses the same code as the ltdkit commands, so both make the same mods. The guide: docs/guides/library.md
"""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def _own_python():
    """The setup's Python has the modules the SDK needs."""
    up = HERE.parent / "native-test" / "upstream" / "deps"
    return next((p for p in (up / "python" / "python.exe", up / "venv" / "bin" / "python") if p.is_file()), None)


def _again_with_own_python():
    """Your editor may run your file with a Python that lacks them: run the same file again with the setup's."""
    own, main = _own_python(), getattr(sys.modules.get("__main__"), "__file__", None)
    if own is None or main is None or os.environ.get("LTDSDK_AGAIN"):
        raise SystemExit("LTDSDK needs the Python modules zstandard and Pillow. Run LTDLauncher's setup once, or: pip install zstandard pillow")
    done = subprocess.run([str(own), str(Path(main).resolve())] + sys.argv[1:], env=dict(os.environ, LTDSDK_AGAIN="1", PYTHONUTF8="1"))
    sys.stdout.flush()
    os._exit(done.returncode)


try:
    import zstandard  # noqa: F401
    import PIL  # noqa: F401
except ImportError:
    _again_with_own_python()

sys.path.insert(0, str(HERE))
import ltdkit as kit  # noqa: E402
from ltdformats import byml, bymljson, msbt, zs  # noqa: E402

LANGUAGES = {"en": ["USen", "EUen"], "es": ["USes", "EUes"], "fr": ["USfr", "EUfr"], "de": ["EUde"], "it": ["EUit"], "nl": ["EUnl"],
             "ja": ["JPja"], "ko": ["KRko"], "zh": ["CNzh", "TWzh"]}
EVENTS = {"new day": "LTD_NEW_DAY", "moves in": "LTD_MOVES_IN", "moves out": "LTD_MOVES_OUT", "wakes up": "LTD_WAKES_UP", "falls asleep": "LTD_FALLS_ASLEEP",
          "level up": "LTD_LEVEL_UP", "birthday": "LTD_BIRTHDAY", "become friends": "LTD_BECOME_FRIENDS", "fall in love": "LTD_FALL_IN_LOVE", "marry": "LTD_MARRY",
          "stop being friends": "LTD_STOP_BEING_FRIENDS", "break up": "LTD_BREAK_UP", "divorce": "LTD_DIVORCE"}
TWO_MIIS = {"become friends", "fall in love", "marry", "stop being friends", "break up", "divorce"}
KEYS = ("A", "B", "X", "Y", "L", "R", "ZL", "ZR", "PLUS", "MINUS", "STICK_L", "STICK_R")
SMALL = ".small"                                               # in a folder to paint: the pictures you need not paint


class ModError(SystemExit):
    """Something in your file cannot work. The message says what."""


def _c(text):
    """A text as a C string."""
    out = []
    for b in str(text).encode("utf-8"):
        ch = chr(b)
        out.append("\\" + ch if ch in '"\\' else "\\n" if ch == "\n" else ch if 32 <= b < 127 and ch != "?" else "\\%03o" % b)
    return '"%s"' % "".join(out)


@contextlib.contextmanager
def _quiet():
    """Keeps the commands' output to itself; shows it when something goes wrong."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            yield out
    except BaseException:
        sys.stdout.write(out.getvalue()[-3000:])
        raise


class Page:
    """A menu page of your own, from mod.page(...). What the player picks is kept for the island under the name in keep."""
    def __init__(self, title, keys):
        self.title, self.keys, self.tabs, self.rows = title, keys, [], []

    def _add(self, kind, label, **more):
        tab = max(len(self.tabs) - 1, 0)
        if sum(r["tab"] == tab for r in self.rows) == kit.pages.ROWS:
            raise ModError("The page %s: no room for %r, a tab has %d rows." % (self.title, label, kit.pages.ROWS))
        if "keep" in more and (not more["keep"] or re.search(r"[\[\]|\s]", more["keep"]) or any(r.get("keep") == more["keep"] for r in self.rows)):
            raise ModError("The page %s: keep=%r has to be one word, and each row needs its own." % (self.title, more["keep"]))
        self.rows.append(dict(more, kind=kind, label=label, tab=tab))

    def tab(self, name):
        """What follows goes to a new tab. Without tabs, the page is a single list."""
        if len(self.tabs) == kit.pages.TABS or self.rows and not self.tabs:
            raise ModError("The page %s: up to %d tabs, and the first one comes before the first row." % (self.title, kit.pages.TABS))
        self.tabs.append(name)

    def switch(self, label, keep, on=False):
        """On or off. Kept as the word on or off."""
        self._add("switch", label, keep=keep, first="on" if on else "off")

    def choice(self, label, keep, answers, first=None):
        """A drop-down with up to 12 answers. The answer itself is kept. first: the one that is picked at the start."""
        answers = [str(a) for a in answers]
        if not 1 <= len(answers) <= kit.pages.PICKS or first is not None and str(first) not in answers:
            raise ModError("The page %s: %r needs 1 to %d answers, and first has to be one of them." % (self.title, label, kit.pages.PICKS))
        self._add("choice", label, keep=keep, answers=answers, first=answers[0] if first is None else str(first))

    def text(self, label, keep, first=""):
        """A text the player types on the game's own typing screen."""
        self._add("text", label, keep=keep, first=first)

    def button(self, label, word, say=None, money=0):
        """A button: say opens a window ([[name]] is what was kept), money is in cents; less than 0 takes it."""
        if not (say or money):
            raise ModError('The page %s: the button %r needs say="..." or money=500.' % (self.title, label))
        self._add("button", label, word=word, say=say, money=int(money))


class Mod:
    def __init__(self, name, id=None, version="1.0.0", author="", description="", romfs=None, folder=None):
        """folder: where your pictures, sounds and finished mod are. Without it, the folder your Python file is in."""
        self.id = id or re.sub(r"[^A-Za-z0-9_.-]", "", name)
        if not kit.MOD_ID.fullmatch(self.id):
            raise ModError('Give the mod an id of letters and digits: Mod("%s", id="MyMod")' % name)
        main = getattr(sys.modules.get("__main__"), "__file__", None)
        self.folder = Path(folder).resolve() if folder else Path(main).resolve().parent if main else Path.cwd()
        self.info = {"id": self.id, "name": name, "version": version, "gameVersion": "1.0.0"}
        self.info.update({k: v for k, v in (("author", author), ("description", description)) if v})
        self._given_romfs = romfs
        self._romfs = None
        self._archives, self._steps, self._lines, self._tables = {}, [], {}, {}
        self._files, self._paint, self._settings, self._code, self._events, self._dreams, self._pages = [], [], [], [], [], [], []
        self.file = None                                       # the finished .ltdlmod

    # ------------------------------------------------------------ looking things up
    @property
    def game(self):
        """The folder with your game's files."""
        if self._romfs is None:
            self._romfs = Path(kit.find_romfs(self._given_romfs))
        return self._romfs

    def _path(self, file):
        p = Path(file)
        p = p if p.is_absolute() else self.folder / p
        if not p.exists():
            raise ModError("There is no %s." % p)
        return p

    def _messages(self, lang):
        """[(message file, its messages)] of one language."""
        if lang not in self._archives:
            s = kit.load_archive(self.game, lang)
            names = kit.tag_names(s)
            self._archives[lang] = [(n, msbt.Msbt.parse(s.get(n), names)) for n in s.names() if n.endswith(".msbt")]
        return self._archives[lang]

    def _languages(self, lang):
        if lang == "all":
            return list(kit.LANGS)
        if lang in LANGUAGES:
            return LANGUAGES[lang]
        if lang in kit.LANGS:
            return [lang]
        raise ModError("Language %r is not one of: all, %s, %s" % (lang, ", ".join(LANGUAGES), ", ".join(kit.LANGS)))

    def find(self, words, lang="en"):
        """Where the game says something: [(file, label, text)]. Upper and lower case do not matter."""
        words = words.casefold()
        return [(name, m.label_of(i), t) for name, m in self._messages(self._languages(lang)[0]) for i, t in enumerate(m.texts) if words in t.casefold()]

    # ------------------------------------------------------------ texts and data
    def text(self, old, new, lang="en"):
        """Every message that says exactly `old` says `new`. lang: en, de, fr, ... or all (find it in English, change it everywhere)."""
        langs = self._languages(lang)
        look = "USen" if lang == "all" else langs[0]
        hits = [(name, m.label_of(i)) for name, m in self._messages(look) for i, t in enumerate(m.texts) if t == old]
        if not hits:
            near = self.find(old, look)[:6]
            raise ModError("The game never says exactly %r.%s" % (old, " Close ones:\n" + "\n".join("  %r" % t for _, _, t in near) if near else ""))
        for file, label in hits:
            self.line(file, label, new, lang)
        return len(hits)

    def line(self, file, label, new, lang="en"):
        """One message, by its file and label (find() shows both)."""
        file += "" if file.endswith(".msbt") else ".msbt"
        for one in self._languages(lang):
            there = next((m for n, m in self._messages(one) if n == file), None)
            if there is None or label not in [there.label_of(i) for i in range(len(there.texts))]:
                if lang == "all":
                    continue                                   # (not every language has every message)
                raise ModError("%s has no message %s in %s." % (one, label, file))
            self._lines.setdefault(one, {}).setdefault(file, {})[label] = str(new)

    def data(self, file):
        """A data file of the game (ltdkit data list shows them) as lists and dictionaries. Change them; save() finds what differs."""
        if not (self.game / file).is_file():
            near = [r for r in kit.byml_files(self.game) if Path(file).name.split(".")[0].casefold() in r.casefold()][:6]
            raise ModError("The game has no %s.%s" % (file, " Close ones:\n  " + "\n  ".join(near) if near else ""))
        if file not in self._tables:
            text = bymljson.dumps(byml.Document.parse(zs.read(self.game / file)).root)
            self._tables[file] = (json.loads(text), json.loads(text))
        return self._tables[file][0]

    # ------------------------------------------------------------ pictures, sounds, files
    def picture(self, texture, png):
        """Your PNG in place of a picture of the game. texture: its path as ltdkit tex export writes it, or only its name."""
        texture = str(texture).replace("\\", "/")
        if "/" not in texture:
            every, found = list(kit.tex_containers(self.game)), []
            for some in ([r for r in every if texture.casefold() in r.casefold()], [r for r in every if r.endswith(".blarc.zs")]):   # (the screens take longer to look through)
                found = found or [r + (("/" + inner) if inner else "") + "/" + t.name for r in some for inner, b in kit.open_textures(self.game, r)[0] for t in b.textures if t.name == texture]
            if len(found) != 1:
                raise ModError("%s pictures are called %s.%s" % (len(found) or "No", texture, " Say which:\n  " + "\n  ".join(found[:12]) if found else " (ltdkit tex find helps)"))
            texture = found[0]
        self._files.append(("tex", texture + ("" if texture.endswith(".png") else ".png"), self._path(png)))

    def sound(self, name, file):
        """Your .wav or .opus in place of a sound of the game (ltdkit sound list shows their names)."""
        p = self._path(file)
        name = str(name).replace("\\", "/")
        if "/" not in name:
            short = name[:-len(".bwav")] if name.endswith(".bwav") else name
            found = list(kit.stream_files(self.game, short)) + ["%s/%s.bwav" % (rel, n) for rel, n, _ in kit.short_sounds(self.game, short)]
            if len(found) != 1:
                raise ModError("%s sounds are called %s. ltdkit sound list shows them." % (len(found) or "No", name))
            name = found[0]
        self._files.append(("sound", name + p.suffix.lower(), p))

    def add_file(self, path, file):
        """A new file of your own in the game's files."""
        self._files.append(("files", str(path).replace("\\", "/"), self._path(file)))

    # ------------------------------------------------------------ new things, each a copy of one of the game's
    def step(self, do, source, key=None, paint=None, **options):
        """Any ltdkit command that copies something: step("food clone", "Pizza", "PizzaRoll", title="pizza roll")."""
        if do not in kit.RECIPE_STEPS or kit.RECIPE_STEPS[do][1] in (None, "dir"):
            raise ModError("%r is not one of: %s" % (do, ", ".join(k for k, v in kit.RECIPE_STEPS.items() if v[1] not in (None, "dir"))))
        step = {"do": do, kit.RECIPE_STEPS[do][1]: source}
        if key:
            step["as"] = key
        step.update({k.rstrip("_"): v for k, v in options.items() if v is not None})
        self._steps.append(step)
        if paint:
            self._paint.append((step, self.folder / paint))
        return key

    # paint: a folder for its pictures. If it is not there yet, save() puts the original's pictures in it: paint them and run your file again.
    def food(self, source, key, title=None, price=None, about=None, taste=None, kind=None, plural=None, paint=None):
        return self.step("food clone", source, key, paint, title=title, price=price, about=about, taste=taste, kind=kind, plural=plural)

    def clothing(self, source, key, title=None, price=None, colors=None, give=None, hide=None, paint=None):
        """hide: the parts of the body under it that are not drawn, e.g. "chest,arm" (ltdkit cloth cutouts shows all)."""
        return self.step("cloth clone", source, key, paint, title=title, price=price, colors=colors, give=give, hide=hide)

    def goods(self, source, key, title=None, about=None, say=None, paint=None, **more):
        return self.step("goods clone", source, key, paint, title=title, about=about, say=say, **more)

    def quirk(self, source, key, title=None, about=None, say=None, every=None, accent=None, **more):
        return self.step("quirk clone", source, key, title=title, about=about, say=say, every=list(every) if every else None, accent=accent, **more)

    def place(self, source, key, price=None, paint=None, **more):
        self.step("place clone", source, key, price=price, **more)
        if paint:
            self.step("place look", key, paint=paint)
        return key

    def mii_part(self, source, key, paint=None):
        return self.step("part clone", source, key, paint)

    def sign(self, png, key, title=None, price=None, **more):
        """A flat sign above the head, from one picture."""
        folder = "sign/" + key
        self._files.append((folder, "sign.png", self._path(png)))
        step = {"do": "cloth sign", "dir": folder, "as": key}
        step.update({k: v for k, v in dict(more, title=title, price=price).items() if v is not None})
        self._steps.append(step)
        return key

    def dream(self, name, scenes, like="Watering", miis=1, prize=None, chance=1, music=None, objects=None):
        """A new dream for sleeping Miis. scenes: a list of {"seconds", "camera", "do"}; docs/guides/dreams.md shows everything they can do."""
        spec = {"dream": name, "like": like, "miis": miis, "chance": chance, "scenes": scenes}
        spec.update({k: v for k, v in (("prize", prize), ("music", music), ("objects", objects)) if v})
        try:
            kit.dreams.check(spec)
        except ValueError as e:
            raise ModError("The dream %s: %s" % (name, e))
        self._dreams.append(spec)
        return name

    # ------------------------------------------------------------ settings and code
    def setting(self, id, type, name, default=None, hint=None, options=None, min=None, max=None, step=None):
        """A setting behind the gear on the mod's card. type: toggle, choice, multi, slider, text or color."""
        s = {"id": id, "type": type, "name": name}
        s.update({k: v for k, v in (("hint", hint), ("options", options), ("min", min), ("max", max), ("step", step), ("default", default)) if v is not None})
        self._settings.append(s)

    def code(self, c):
        """Your own C code: a .c or .h file, or the code itself."""
        if "\n" in str(c):
            self._code.append(("code%d.c" % (len(self._code) + 1), str(c)))
        else:
            p = self._path(c)
            self._code.append((p.name, p.read_text(encoding="utf-8")))

    def page(self, title, keys="L+R"):
        """A menu page of your own, opened by holding these keys together on the island: A B X Y L R ZL ZR PLUS MINUS STICK_L STICK_R.

        Fill it with page.tab, page.switch, page.choice, page.text and page.button."""
        names = [k.strip().upper() for k in keys.split("+")]
        if len(self._pages) == 4 or any(k not in KEYS for k in names):
            raise ModError("page(%r): up to 4 pages, and keys are %s, joined with a +." % (title, " ".join(KEYS)))
        self._pages.append(Page(title, names))
        return self._pages[-1]

    def when(self, event, say=None, ask=None, examples=(), keep=None, once=False, money=0, only_if=None):
        """When something happens on the island, without writing C.

        say: a window. {mii} and {other} are the Miis, {level} the new level, [[name]] an answer the island kept.
        ask: the game's typing screen with this title and these examples; keep: the name the answer is kept under (for the Mii, or
        the island when there is none). once: only ask if there is no answer yet. money: in cents; less than 0 takes it.
        only_if: what has to be kept for the island, such as {"rain": "on"} from a page's switch."""
        if event not in EVENTS:
            raise ModError("%r is not one of: %s" % (event, ", ".join(EVENTS)))
        if ask and not keep or keep and not ask or not (say or ask or money):
            raise ModError('when(%r, ...) needs say="...", or ask="..." together with keep="name", or money=500.' % event)
        if len(examples) > 40:
            raise ModError("At most 40 examples.")
        for t in (say or "", ask or ""):
            left = re.sub(r"\{(mii|level)\}" if event not in TWO_MIIS else r"\{(mii|other)\}", "", t)
            if re.search(r"\{(mii|other|level)\}", left) or event == "new day" and re.search(r"\{(mii|other|level)\}", t):
                raise ModError("when(%r): %r uses something this event does not have." % (event, t))
        self._events.append((event, say, ask, tuple(examples), keep, bool(once), int(money), dict(only_if or {})))

    def _event_code(self):
        out = ["/* made by ltdsdk.py from the when(...) and page(...) lines */", '#include "ltdevents.h"'] + ['#include "ltdpage.h"'] * bool(self._pages) + ["",
               "static const char *kept(const char *key) {          /* for the island; what a page starts with, while nothing was picked */"]
        out += ["    if (!strcmp(key, %s)) return ltd_remembered(0, key, %s);" % (_c(r["keep"]), _c(r["first"])) for p in self._pages for r in p.rows if "keep" in r]
        out += ['    return ltd_remembered(0, key, "");', "}",
               "static const char *fill(char *out, int size, const char *s, const LtdEvent *e) {",
               "    char number[16]; int n = 0;",
               '    ltd_scene_api->format(number, sizeof number, "%d", e->number);',
               "    while (*s && n < size - 1) {",
               '        const char *v = !strncmp(s, "{mii}", 5) ? e->mii.name : !strncmp(s, "{other}", 7) ? e->other.name : !strncmp(s, "{level}", 7) ? number : 0;',
               "        if (!v) { out[n++] = *s++; continue; }",
               "        while (*v && n < size - 1) out[n++] = *v++;",
               "        while (*s++ != '}') { }",
               "    }", "    out[n] = 0;", "    return out;", "}"]
        for i, page in enumerate(self._pages):
            out += self._page_code(i, page)
        for i, (event, say, ask, examples, keep, once, money, only_if) in enumerate(self._events):
            who = "0" if event == "new day" else "e->mii.id"
            out += ["", "static void event%d(const LtdEvent *e) {" % i, "    static char text[2000];", "    (void)text; (void)e; (void)kept;"]
            out += ["    if (strcmp(kept(%s), %s) != 0) return;" % (_c(k), _c(v)) for k, v in only_if.items()]
            if ask:
                if examples:
                    out.append("    static const char *const examples[] = {%s};" % ", ".join(_c(x) for x in examples))
                out += ["    char answer[LTD_TYPED * 3];", '    ltd_scene_api->format(answer, sizeof answer, "%%s", ltd_remembered(%s, %s, ""));' % (who, _c(keep)),
                        "    if (%sltd_type(answer, sizeof answer, fill(text, 300, %s, e), %s, %d)) ltd_remember(%s, %s, answer);"
                        % ("!*answer && " if once else "", _c(ask), "examples" if examples else "0", len(examples), who, _c(keep))]
                if not once:
                    out[-1] = out[-1].replace("ltd_remember(", "{ ltd_remember(", 1) + " }\n    else return;" if say or money else out[-1]
            if say:
                out.append('    ltd_say("%%s", fill(text, sizeof text, %s, e));' % _c(say))
            if money:
                out.append("    ltd_money(%d);" % money)
            out.append("}")
        start = ["ltd_events_init(api)"] + (["ltd_page_init(api, %s)" % _c(self._page_name())] if self._pages else [])
        start += ["ltd_on_keys(%s, page%d, 0)" % (" | ".join("LTD_KEY_" + k for k in p.keys), i) for i, p in enumerate(self._pages)]
        start += ["ltd_on(%s, event%d)" % (EVENTS[e[0]], i) for i, e in enumerate(self._events)]
        out += ["", "LTD_EXPORT int tomo_mod_init(const LtdApi *api) {", "    (void)fill; (void)kept;", "    return " + " &&\n           ".join(start) + ";", "}", ""]
        return "\n".join(out)

    def _page_name(self):
        """The screen behind this mod's pages: its name has to be its own in the whole game."""
        name = re.sub(r"[^A-Za-z0-9]", "", self.id)
        return ("Mod" + name if not name[:1].isalpha() else name[:1].upper() + name[1:])[:20] + "Page"

    @staticmethod
    def _page_code(number, page):
        head, rows, save, after, tab = [], [], [], [], -1
        for i, r in enumerate(page.rows):
            if page.tabs:
                while tab < r["tab"]:
                    tab += 1
                    rows.append("    ltd_page_tab(%s);" % _c(page.tabs[tab]))
            label = _c(r["label"])
            if r["kind"] == "switch":
                head.append('    int v%d = !strcmp(kept(%s), "on");' % (i, _c(r["keep"])))
                rows.append("    ltd_page_switch(%s, &v%d);" % (label, i))
                save.append('        ltd_remember(0, %s, v%d ? "on" : "off");' % (_c(r["keep"]), i))
            elif r["kind"] == "choice":
                n = len(r["answers"])
                head += ["    static const char *const list%d[] = {%s};" % (i, ", ".join(_c(a) for a in r["answers"])), "    int v%d = 0;" % i,
                         "    for (int i = 0; i < %d; i++) if (!strcmp(list%d[i], kept(%s))) v%d = i;" % (n, i, _c(r["keep"]), i)]
                rows.append("    ltd_page_choice(%s, &v%d, list%d, %d);" % (label, i, i, n))
                save.append("        ltd_remember(0, %s, list%d[v%d]);" % (_c(r["keep"]), i, i))
            elif r["kind"] == "text":
                head += ["    char v%d[LTD_TYPED * 3];" % i, '    ltd_scene_api->format(v%d, sizeof v%d, "%%s", kept(%s));' % (i, i, _c(r["keep"]))]
                rows.append("    ltd_page_text(%s, v%d, sizeof v%d);" % (label, i, i))
                save.append("        ltd_remember(0, %s, v%d);" % (_c(r["keep"]), i))
            else:
                rows.append("    int v%d = ltd_page_button(%s, %s);" % (i, label, _c(r["word"])))
                do = (['ltd_say("%%s", %s);' % _c(r["say"])] if r["say"] else []) + (["ltd_money(%d);" % r["money"]] if r["money"] else [])
                after.append("        if (what == v%d) { %s }" % (i, " ".join(do)))
        rows += ["    ltd_page_tab(%s);" % _c(t) for t in page.tabs[tab + 1:]]
        return (["", "static void page%d(void *data) {" % number, "    (void)data;"] + head + ["    ltd_page(%s);" % _c(page.title)] + rows +
                ["    for (;;) {", "        int what = ltd_page_show();", "        if (what == LTD_PAGE_BACK) return;             /* (nothing is kept then) */"] + save + after +
                ["        if (what == LTD_PAGE_OK) return;", "    }", "}"])

    # ------------------------------------------------------------ making the mod
    def _write(self, src):
        """The mod's source folder, as the ltdkit commands would have made it."""
        def put(rel, text):
            p = src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8", newline="\n")
        put("mod.json", json.dumps(self.info, indent=2, ensure_ascii=False) + "\n")
        steps = list(self._steps)
        for spec in self._dreams:
            put("dreams/%s.json" % spec["dream"], json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
        if self._dreams:
            steps.append({"do": "dream build", "dir": "dreams"})                # (after the clones: a prize may be one of them)
        for lang, files in sorted(self._lines.items()):
            for file, lines in files.items():
                body = [kit.HEADER.format(lang=lang, file=file)]
                for label, text in lines.items():
                    body.append("@ %s\n%s" % (label, "".join(("\\" + ln if ln.startswith(("@", "\\", "#")) else ln) + "\n" for ln in text.split("\n"))))
                put("text/%s/%s.txt" % (lang, file), "".join(body))
            steps.append({"do": "text build", "dir": "text/" + lang, "lang": lang})
        changed = {file: table for file, (table, was) in self._tables.items() if table != was}
        for file, table in changed.items():
            put("data/%s.json" % file, json.dumps(table, ensure_ascii=False, indent=1) + "\n")
        if changed:
            steps.append({"do": "data build", "dir": "data"})
        for area, rel, p in self._files:
            t = src / area / rel
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, t)
        for step, folder in self._paint:
            if folder.is_dir():
                shutil.copytree(folder, src / "tex", dirs_exist_ok=True, ignore=shutil.ignore_patterns(SMALL))
                self._small_ones(folder, src / "tex")
        for area, do in (("tex", "tex build"), ("sound", "sound build"), ("files", "files")):
            if (src / area).is_dir():
                steps.append({"do": do, "dir": area})
        if (self.folder / "icon.png").is_file():
            shutil.copyfile(self.folder / "icon.png", src / "icon.png")
        if self._settings:
            put("settings.json", json.dumps({"settings": self._settings}, indent=2, ensure_ascii=False) + "\n")
        for name, text in self._code:
            put("code/src/" + name, text)
        for page in self._pages:
            if not page.rows:
                raise ModError("The page %s is empty." % page.title)
        if self._pages:
            steps.append({"do": "page add", "page": self._page_name()})
        if self._events or self._pages:
            if any("tomo_mod_init" in text for _, text in self._code):
                raise ModError("A mod starts in one place: use when(...) and page(...), or your own code with ltd_on(...) and ltd_page(...), not both.")
            put("code/src/ltdsdk_events.c", self._event_code())
        if (src / "code" / "src").is_dir():
            steps.append({"do": "code build"})
        if not steps:
            raise ModError("This mod does not change anything yet.")
        put("recipe.json", json.dumps({"steps": steps}, indent=2, ensure_ascii=False) + "\n")

    @staticmethod
    def _small_ones(folder, tex):
        """What is seen from far away has small pictures of its own: made from the big ones you painted."""
        from PIL import Image
        first = folder / SMALL / "first.json"
        if not first.is_file():
            return
        first = json.loads(first.read_text(encoding="utf-8"))
        for p in sorted((folder / SMALL).rglob("*.png")):
            for big, was in first.items():
                if Path(big).name == p.name and (folder / big).is_file() and hashlib.sha1((folder / big).read_bytes()).hexdigest() != was:
                    out = tex / p.relative_to(folder / SMALL)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with Image.open(p) as small, Image.open(folder / big) as im:
                        im.convert("RGBA").resize(small.size, Image.LANCZOS).save(out)

    def _put_pictures(self, src, work):
        """The pictures of a new thing, for painting: only for folders that are not there yet."""
        new = [(s, f) for s, f in self._paint if not f.is_dir()]
        if not new:
            return
        (work / "copy").mkdir()
        shutil.copyfile(src / "mod.json", work / "copy" / "mod.json")
        name = lambda s: s.get("as") or s.get("key")
        for step in self._steps:
            if name(step) not in {name(s) for s, _ in new}:
                continue
            before = set((work / "copy").rglob("*.zs"))
            with _quiet():
                kit.main(["--romfs", str(self.game)] + kit.step_argv(step, src, work / "copy"))
            folder = next((f for s, f in new if s is step), None)
            if folder is None:
                continue
            shared = [p for p in (work / "copy" / "romfs" / "Tex" / "Pack").glob("*.zs") if step["do"] == "part clone"]   # (all parts are in two files)
            for p in sorted(set((work / "copy").rglob("*.zs")) - before | set(shared)):
                rel = p.relative_to(work / "copy" / "romfs").as_posix()
                if rel.startswith(("Tex/", "Icon/")) and rel.endswith(".bntx.zs"):
                    with _quiet():
                        kit.main(["--romfs", str(self.game), "tex", "export", rel, "--mod", str(work / "copy"), "--out", str(folder / SMALL if rel.startswith("Tex/Lo/") else folder)]
                                 + (["--name", "*%s*" % name(step)] if p in shared else []))
            for other in {name(s) for s in self._steps if name(s) != name(step) and name(step) in name(s)}:
                for p in folder.rglob("*%s*.png" % other):       # (EyeMine is in EyeMineToo's name, too)
                    p.unlink()
            if (folder / SMALL).is_dir():
                first = {p.relative_to(folder).as_posix(): hashlib.sha1(p.read_bytes()).hexdigest() for p in folder.rglob("*.png") if SMALL not in p.relative_to(folder).parts}
                (folder / SMALL / "first.json").write_text(json.dumps(first, indent=1) + "\n", encoding="utf-8")
            print("%s: its pictures are in %s now. Paint them, then run this file again." % (name(step), folder))

    def save(self, file=None):
        """Makes the .ltdlmod and returns its path."""
        with tempfile.TemporaryDirectory(prefix="ltdsdk-") as tmp:
            src = Path(tmp) / self.id
            src.mkdir()
            self._write(src)
            self._put_pictures(src, Path(tmp))
            out = Path(file).resolve() if file else self.folder / ("%s-%s.ltdlmod" % (self.id, self.info["version"]))
            with _quiet() as said:
                kit.main(["--romfs", str(self.game), "pack", str(src), "--out", str(out)])
        for line in said.getvalue().splitlines():
            if line.startswith("  "):                          # (what is in it, and what is not)
                print(line)
        print("Made %s" % out)
        self.file = out
        return out

    def install(self, into=None):
        """save(), and put the mod into LTDLauncher (or another folder of mods). Tick it there."""
        file = self.save()
        into = self.folder / into if into else HERE.parent / "mod-kit"
        with _quiet():
            kit.main(["--romfs", str(self.game), "compile", str(file), "--into", str(into)])
        print("Installed in %s. Tick it in LTDLauncher." % (into / self.id))
        return file
