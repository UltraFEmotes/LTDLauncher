#!/usr/bin/env python3
"""LTDLauncher for Linux and macOS.

    ltdlauncher.py                         the launcher window
    ltdlauncher.py some-mod.ltdlmod        the same, and offers to install the mod
    ltdlauncher.py --plain                 a simpler window (used by itself where GTK 4 is missing)

Without a window (a terminal, scripts):
    ltdlauncher.py --list                  islands, mods and what is ticked
    ltdlauncher.py --play [--island NAME] [--no-mods] [--f1-menu] [--seconds N] [--env NAME=VALUE]
    ltdlauncher.py --install FILE.ltdlmod
    ltdlauncher.py --tick ID / --untick ID
    ltdlauncher.py --new-island NAME [--from FOLDER or ZIP]
    ltdlauncher.py --export-save FILE.zip [--island NAME]
    ltdlauncher.py --set KEY=VALUE         a PC setting (graphics.ini)
"""
import argparse
import colorsys
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ltdl_core as core  # noqa: E402

NORMAL = "#FFC300"
CREAM, CARD, YELLOW, GOLD, EDGE, INK, SOFT, RED = "#FFFAE7", "#FFFFFF", NORMAL, "#C98A2A", "#E9D9A6", "#082840", "#6B6250", "#B4432F"
HEAD = INK                                                            # the writing on the coloured top
COLOURS = [("Island yellow", NORMAL), ("Ocean", "#2FA8E0"), ("Mint", "#4CC9A0"), ("Sakura", "#FFA9C6"), ("Grape", "#8C6BD8"), ("Tomato", "#EE5A47"), ("Snow", "#E9ECEF"), ("Night", "#1D2233")]


def use_colour(picked):
    """The window's colours out of one: light paper of the same hue, or dark paper when the colour is dark."""
    global CREAM, CARD, YELLOW, GOLD, EDGE, INK, SOFT, RED, HEAD
    CREAM, CARD, YELLOW, GOLD, EDGE, INK, SOFT, RED = "#FFFAE7", "#FFFFFF", NORMAL, "#C98A2A", "#E9D9A6", "#082840", "#6B6250", "#B4432F"
    HEAD = INK
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", picked or "") or picked.upper() == NORMAL:
        return
    r, g, b = (int(picked[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    make = lambda light, sat: "#%02X%02X%02X" % tuple(round(255 * x) for x in colorsys.hls_to_rgb(h, light, min(sat, s)))
    bright = 0.2126 * r ** 2.2 + 0.7152 * g ** 2.2 + 0.0722 * b ** 2.2
    YELLOW, HEAD = picked, "#082840" if bright > 0.18 else "#FBFAF6"
    if bright < 0.05:
        CREAM, CARD, GOLD, EDGE, INK, SOFT, RED = make(0.13, 0.4), make(0.19, 0.4), make(0.62, 0.7), make(0.32, 0.4), "#FBFAF6", "#C4C6CF", "#FFA085"
    else:
        CREAM, GOLD, EDGE = make(0.96, 0.8), make(0.42, 0.7), make(0.84, 0.7)


def ask_text(m):
    lines = ["%s  (v%s, game %s)" % (m["name"], m["version"], m["gameVersion"])]
    lines += ["By " + m["author"]] if m["author"] else []
    lines += [m["description"]] if m["description"] else []
    lines += ["", "What it does: " + ", ".join(m["steps"])]
    if m["code"]:
        lines += ["", "THIS MOD CONTAINS CODE. Code runs on your PC with the same rights as the game. Install it only if you trust the person who made it."]
    return "\n".join(lines + ["", "Installing builds it from your own game files. Install it?"])


def window(first_file=None, first_tab=0):
    """The launcher window. -> "again" when it should open once more (another colour), else 0."""
    import tkinter as tk
    from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

    use_colour(core.options().get("colour"))
    answer = {"next": 0}

    root = tk.Tk(className="LTDLauncher")
    root.title("LTDLauncher")
    root.geometry("980x660")
    root.minsize(860, 560)
    root.configure(bg=CREAM)
    fonts = __import__("tkinter.font", fromlist=["families"])
    have = set(fonts.families(root))
    family = next((f for f in ("Nunito", "Quicksand", "Cantarell", "Noto Sans", "Ubuntu", "DejaVu Sans") if f in have), "TkDefaultFont")
    F = lambda size, weight="normal": (family, size, weight)

    root.option_add("*Font", F(10))
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=CREAM, foreground=INK, font=F(10))
    style.configure("TNotebook", background=CREAM, borderwidth=0, tabmargins=(0, 4, 0, 0))
    style.configure("TNotebook.Tab", padding=(18, 8), background=EDGE, foreground=INK, font=F(10, "bold"), borderwidth=0)
    style.map("TNotebook.Tab", background=[("selected", CARD)], padding=[("selected", (18, 8))], expand=[("selected", (0, 0, 0, 0))])
    style.configure("Card.TFrame", background=CARD)
    style.configure("TCombobox", fieldbackground=CARD, background=CARD, arrowcolor=INK, bordercolor=EDGE, padding=4)
    style.map("TCombobox", fieldbackground=[("readonly", CARD)], selectbackground=[("readonly", CARD)], selectforeground=[("readonly", INK)])
    style.configure("Vertical.TScrollbar", background=EDGE, troughcolor=CARD, bordercolor=CARD, arrowcolor=INK)

    def button(parent, text, command, big=False, bg=None):
        base = bg or (YELLOW if big else EDGE)
        ink = HEAD if big else INK
        b = tk.Button(parent, text=text, command=command, bg=base, fg=ink, activebackground=GOLD, activeforeground=INK, relief="flat", bd=0,
                      highlightthickness=0, font=F(16 if big else 10, "bold"), padx=22 if big else 12, pady=12 if big else 6, cursor="hand2",
                      disabledforeground="#8F8874")
        return b

    # ---- header
    head = tk.Frame(root, bg=YELLOW)
    head.pack(fill="x")
    logo = None
    try:
        logo = tk.PhotoImage(file=str(core.ROOT / "assets" / "logo.png"))
        root.iconphoto(True, logo)
        k = max(1, round(logo.height() / 64))
        small = logo.subsample(k, k)
        tk.Label(head, image=small, bg=YELLOW).pack(side="left", padx=(18, 10), pady=10)
        root._keep = (logo, small)
    except tk.TclError:
        pass
    title = tk.Frame(head, bg=YELLOW)
    title.pack(side="left", pady=10)
    tk.Label(title, text="LTDLauncher", bg=YELLOW, fg=HEAD, font=F(20, "bold")).pack(anchor="w")
    tk.Label(title, text="Unofficial. %s version %s, game %s" % (core.SYSTEM, core.VERSION, core.GAME_VERSION), bg=YELLOW, fg=HEAD, font=F(9)).pack(anchor="w")

    play_box = tk.Frame(root, bg=CREAM)
    play_box.pack(fill="x", padx=18, pady=(14, 6))
    tk.Label(play_box, text="Island", bg=CREAM, fg=INK, font=F(11, "bold")).pack(side="left")
    island = tk.StringVar()
    chooser = ttk.Combobox(play_box, textvariable=island, state="readonly", width=24)
    chooser.pack(side="left", padx=10)
    play = button(play_box, "Visit Island", lambda: visit(), big=True)
    play.pack(side="right")
    status = tk.StringVar(value="")
    tk.Label(root, textvariable=status, bg=CREAM, fg=SOFT, anchor="w", font=F(10)).pack(fill="x", padx=18)

    tabs = ttk.Notebook(root)
    tabs.pack(fill="both", expand=True, padx=18, pady=(6, 16))

    def scroll_tab(name):
        outer = ttk.Frame(tabs, style="Card.TFrame")
        tabs.add(outer, text=name)
        bar = tk.Frame(outer, bg=CARD)
        bar.pack(fill="x", padx=14, pady=(12, 4))
        body = tk.Frame(outer, bg=CARD)
        body.pack(fill="both", expand=True, padx=(14, 4), pady=(0, 10))
        canvas = tk.Canvas(body, bg=CARD, highlightthickness=0)
        sb = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=CARD)
        item = canvas.create_window(0, 0, window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        def wheel(e):
            if inner.winfo_height() > canvas.winfo_height():
                canvas.yview_scroll(-1 if e.num == 4 or e.delta > 0 else 1, "units")
        for ev in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            canvas.bind_all(ev, lambda e, w=wheel: w(e) if str(e.widget).startswith(str(outer)) else None, add="+")
        return bar, inner

    # ---- work in the background; the window is only touched by the main thread
    mail, busy = queue.Queue(), {"on": False}
    current = {"visit": None}

    def say(text):
        mail.put(("status", text))

    def work(fn, done=None):
        if busy["on"]:
            return
        busy["on"] = True
        lock_buttons()

        def run():
            try:
                r = fn()
                mail.put(("done", done, r))
            except core.Problem as e:
                mail.put(("problem", str(e)))
            except subprocess.TimeoutExpired:
                mail.put(("problem", "That took too long and was stopped."))
            except Exception as e:                                      # noqa: BLE001 (shown to the player, never lost)
                mail.put(("problem", "%s: %s" % (type(e).__name__, e)))
        threading.Thread(target=run, daemon=True).start()

    def poll():
        try:
            while True:
                kind, *rest = mail.get_nowait()
                if kind == "status":
                    status.set(rest[0])
                elif kind == "minimise":
                    root.iconify()
                elif kind == "done":
                    busy["on"] = False
                    if rest[0]:
                        rest[0](rest[1])
                    lock_buttons()
                elif kind == "problem":
                    busy["on"] = False
                    status.set(rest[0])
                    root.deiconify()
                    lock_buttons()
                    messagebox.showwarning("LTDLauncher", rest[0], parent=root)
        except queue.Empty:
            pass
        root.after(120, poll)

    def lock_buttons():
        on = "disabled" if busy["on"] else "normal"
        play.configure(state=on, text="Island is open" if current["visit"] else "Visit Island")
        for b in locked:
            b.configure(state=on)
        chooser.configure(state="disabled" if busy["on"] else "readonly")
    locked = []

    # ---- mods
    mods_bar, mods_list = scroll_tab("Mods")
    shown = {"mods": [], "vars": {}}

    def refresh_mods():
        for w in mods_list.winfo_children():
            w.destroy()
        mods, bad = core.scan_mods()
        on = {i.lower() for i in core.ticked()}
        shown["mods"], shown["vars"] = mods, {}
        if not mods and not bad:
            tk.Label(mods_list, text="No mods yet. Press \"Install a mod\" and choose a .ltdlmod file.", bg=CARD, fg=SOFT, font=F(11)).pack(anchor="w", pady=24)
        for m in mods:
            row = tk.Frame(mods_list, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
            row.pack(fill="x", pady=4, padx=(0, 8))
            v = tk.BooleanVar(value=m.id.lower() in on)
            shown["vars"][m.id] = v
            tk.Checkbutton(row, variable=v, bg=CARD, activebackground=CARD, highlightthickness=0, selectcolor=CARD, fg=INK, command=save_ticks).pack(side="left", padx=8)
            text = tk.Frame(row, bg=CARD)
            text.pack(side="left", fill="x", expand=True, pady=8)
            tk.Label(text, text=m.name, bg=CARD, fg=INK, font=F(11, "bold"), anchor="w").pack(anchor="w")
            line = "v%s%s%s" % (m.version, ", by " + m.author if m.author else "", ".  " + m.description if m.description else "")
            tk.Label(text, text=line, bg=CARD, fg=SOFT, anchor="w", justify="left", wraplength=620, font=F(9)).pack(anchor="w")
            if m.has_code:
                tk.Label(row, text="runs code", bg="#FFE6A8", fg="#082840", font=F(9, "bold"), padx=8, pady=2).pack(side="right", padx=12)
        for name, why in bad:
            row = tk.Frame(mods_list, bg=CARD, highlightbackground=RED, highlightthickness=1)
            row.pack(fill="x", pady=4, padx=(0, 8))
            tk.Label(row, text="%s: %s" % (name, why), bg=CARD, fg=RED, wraplength=760, justify="left", font=F(9)).pack(anchor="w", padx=12, pady=8)

    def save_ticks():
        try:
            core.set_ticked([i for i, v in shown["vars"].items() if v.get()])
        except core.Problem as e:
            messagebox.showwarning("LTDLauncher", str(e), parent=root)
            refresh_mods()

    def install_mod(path=None):
        path = path or filedialog.askopenfilename(parent=root, title="Choose a mod", filetypes=[("LTDLauncher mods", ("*.ltdlmod", "*.zip")), ("All files", "*")])
        if not path:
            return
        try:
            info = core.mod_file_info(path)
        except core.Problem as e:
            messagebox.showwarning("LTDLauncher", str(e), parent=root)
            return
        if not messagebox.askyesno("Install a mod", ask_text(info), parent=root, icon="warning" if info["code"] else "question", default="no" if info["code"] else "yes"):
            return
        say("Building %s from your game files" % info["name"])

        def done(_):
            status.set("%s is installed. Tick it to use it." % info["name"])
            refresh_mods()
        work(lambda: core.install_mod_file(path), done)

    def open_folder(path):
        path.mkdir(parents=True, exist_ok=True)
        open_path(path)

    def open_path(path):
        if not path.exists():
            messagebox.showinfo("LTDLauncher", "The game makes this file at its first start:\n%s" % path, parent=root)
            return
        try:
            core.open_with_system(path)
        except OSError:
            messagebox.showinfo("LTDLauncher", "It is here:\n%s" % path, parent=root)

    for text, cmd in (("Install a mod", install_mod), ("Mods folder", lambda: open_folder(core.MODS)), ("Refresh", refresh_mods)):
        b = button(mods_bar, text, cmd)
        b.pack(side="left", padx=(0, 8))
        locked.append(b)

    # ---- settings
    set_bar, set_list = scroll_tab("Settings")
    tk.Label(set_bar, text="Used at the next visit.", bg=CARD, fg=SOFT).pack(anchor="w")

    def defaults():
        if messagebox.askyesno("Restore defaults", "Put every game setting back to its default?", parent=root):
            core.restore_defaults()
            refresh_settings()
            status.set("The game settings are back to their defaults.")
    for text, cmd in (("Restore defaults", defaults), ("Open settings file", lambda: open_path(core.INI)), ("Logs folder", lambda: open_folder(core.DATA / "logs"))):
        button(set_bar, text, cmd).pack(side="left", padx=(0, 8), pady=(6, 0))
    f1_page = tk.BooleanVar(value=False)

    def new_colour(c):
        core.set_option("colour", c)
        if busy["on"]:
            status.set("The new colour shows at the next start.")
        else:
            answer["next"] = "again"
            root.destroy()

    def own_colour():
        c = colorchooser.askcolor(core.options().get("colour") or NORMAL, parent=root, title="The launcher's colour")[1]
        if c:
            new_colour(c.upper())

    def refresh_settings():
        for w in set_list.winfo_children():
            w.destroy()
        tk.Label(set_list, text="Look", bg=CARD, fg=GOLD, font=F(12, "bold")).pack(anchor="w", pady=(6, 2))
        row = tk.Frame(set_list, bg=CARD)
        row.pack(anchor="w")
        for i, (word, c) in enumerate(COLOURS):
            b = button(row, word, lambda c=c: new_colour(c), bg=c)
            b.configure(fg="#FBFAF6" if word == "Night" else "#082840")
            b.grid(row=i // 5, column=i % 5, padx=(0, 6), pady=3, sticky="ew")
        button(row, "Any colour", own_colour).grid(row=1, column=4, padx=(0, 6), pady=3, sticky="ew")
        section = None
        for key, sec, label, hint, default, choices in core.SETTINGS:
            if sec != section:
                section = sec
                tk.Label(set_list, text=sec, bg=CARD, fg=GOLD, font=F(12, "bold")).pack(anchor="w", pady=(12, 2))
            row = tk.Frame(set_list, bg=CARD)
            row.pack(fill="x", pady=3, padx=(0, 10))
            left = tk.Frame(row, bg=CARD)
            left.pack(side="left")
            tk.Label(left, text=label, bg=CARD, fg=INK, font=F(10, "bold")).pack(anchor="w")
            tk.Label(left, text=hint, bg=CARD, fg=SOFT, font=F(9)).pack(anchor="w")
            now = core.get_setting(key)
            if choices is None:                                         # free text, saved when it is left
                line = tk.Entry(row, width=26, bg=CREAM, fg=INK, insertbackground=INK, relief="flat", highlightthickness=1, highlightbackground=EDGE)
                line.insert(0, now)
                line.pack(side="right", ipady=3)

                def typed(_e, key=key, line=line, default=default):
                    try:
                        if (line.get().strip() or default) != core.get_setting(key):
                            core.set_setting(key, line.get().strip() or default)
                            status.set("Saved.")
                    except (core.Problem, OSError) as e:
                        status.set(str(e))
                line.bind("<Return>", typed)
                line.bind("<FocusOut>", typed)
                continue
            words = [w for _, w in choices]
            box = ttk.Combobox(row, values=words, state="readonly", width=24)
            box.set(next((w for v, w in choices if v.lower() == str(now).lower()), str(now)))
            box.pack(side="right")

            def changed(_e, key=key, choices=choices, box=box):
                try:
                    core.set_setting(key, choices[box.current()][0])
                    status.set("Saved.")
                except (core.Problem, OSError) as e:
                    messagebox.showwarning("LTDLauncher", str(e), parent=root)
            box.bind("<<ComboboxSelected>>", changed)
        tk.Label(set_list, text="Controls", bg=CARD, fg=GOLD, font=F(12, "bold")).pack(anchor="w", pady=(12, 2))
        tk.Label(set_list, text="Buttons are remapped by pressing them in the game: tick the box, visit, then F1 > Controls.", bg=CARD, fg=SOFT, font=F(9)).pack(anchor="w")
        tk.Checkbutton(set_list, text="Next start only: allow the in-game F1 page (to remap buttons)", variable=f1_page, bg=CARD, fg=INK, activeforeground=INK, activebackground=CARD,
                       highlightthickness=0, selectcolor=CARD).pack(anchor="w")
        button(set_list, "Open controllers.ini", lambda: open_path(core.CONTROLS)).pack(anchor="w", pady=(2, 0))
        fixes = tk.BooleanVar(value=core.options().get("renderer_fixes", True))
        tk.Label(set_list, text="Renderer", bg=CARD, fg=GOLD, font=F(12, "bold")).pack(anchor="w", pady=(12, 2))
        tk.Checkbutton(set_list, text="LTDLauncher's renderer fixes (leave on, unless the picture is wrong)", variable=fixes, bg=CARD, fg=INK, activeforeground=INK, activebackground=CARD,
                       highlightthickness=0, selectcolor=CARD, command=lambda: core.set_option("renderer_fixes", bool(fixes.get()))).pack(anchor="w", pady=(0, 16))

    # ---- islands
    isl_bar, isl_list = scroll_tab("Islands")

    def refresh_islands():
        names = core.profiles()
        chooser.configure(values=names)
        island.set(core.active_profile() or "")
        for w in isl_list.winfo_children():
            w.destroy()
        if not names:
            tk.Label(isl_list, text="No island yet. Press \"New island\", or visit now and one is made for you.", bg=CARD, fg=SOFT, font=F(11)).pack(anchor="w", pady=24)
        for n in names:
            row = tk.Frame(isl_list, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
            row.pack(fill="x", pady=4, padx=(0, 8))
            tk.Label(row, text=n, bg=CARD, fg=INK, font=F(11, "bold")).pack(side="left", padx=12, pady=10)
            kept = core.backups(n)
            started = core.is_save(core.PROFILES / n / "save")
            tk.Label(row, text="%s, %d backup%s" % ("has a save" if started else "new", len(kept), "" if len(kept) == 1 else "s"), bg=CARD, fg=SOFT).pack(side="left")
            button(row, "Folder", lambda n=n: open_folder(core.PROFILES / n)).pack(side="right", padx=8, pady=6)
            if kept:
                button(row, "Restore newest backup", lambda n=n, b=kept[0]: restore(n, b)).pack(side="right", pady=6)
            if started:
                button(row, "Export", lambda n=n: export_island(n)).pack(side="right", padx=8, pady=6)
            button(row, "Import", lambda n=n, s=started: import_into(n, s)).pack(side="right", pady=6)
            if started:
                button(row, "Edit", lambda n=n: edit(n)).pack(side="right", padx=8, pady=6)

    SAVES = [("A save (.zip, or its Player.sav)", "*.zip *.sav"), ("All files", "*")]

    def export_island(name):
        file = filedialog.asksaveasfilename(parent=root, title="Export %s" % name, initialfile=name + ".zip", defaultextension=".zip", filetypes=[("Zip", "*.zip")])
        if file:
            work(lambda: core.export_save(name, file), lambda _: status.set("Exported %s to %s" % (name, file)))

    def import_into(name, started):
        file = filedialog.askopenfilename(parent=root, title="The save to put into %s" % name, filetypes=SAVES)
        if not file or started and not messagebox.askyesno("Import a save", "Put this save into %s?\n\n%s\n\nThe save it has now is kept as a backup." % (name, file), parent=root, default="no"):
            return

        def done(_):
            refresh_islands()
            status.set("%s now holds the save you picked." % name)
        work(lambda: core.replace_save(name, file), done)

    def edit(name, slot=None, title=None):
        """The save editor: an island's values, or one Mii's."""
        def show(rows):
            box = tk.Toplevel(root, bg=CARD)
            box.title("Edit " + (title or name))
            box.transient(root)
            read, was = {}, {}
            grid = tk.Frame(box, bg=CARD)
            grid.pack(padx=20, pady=(16, 6))
            for i, r in enumerate(rows):
                tk.Label(grid, text=r["label"], bg=CARD, fg=INK, font=F(10, "bold")).grid(row=i, column=0, sticky="w", padx=(0, 18), pady=2)
                was[r["key"]] = str(r["value"])
                if r["kind"] == "enum":
                    keys, words = [k for k, _ in r["choices"]], [w for _, w in r["choices"]]
                    if r["value"] not in keys:
                        keys, words = [r["value"]] + keys, ["(not set)"] + words
                    c = ttk.Combobox(grid, values=words, state="readonly", width=24)
                    c.current(keys.index(r["value"]))
                    read[r["key"]] = lambda c=c, keys=keys: keys[c.current()]
                else:
                    c = tk.Entry(grid, width=26, bg=CREAM, fg=INK, insertbackground=INK, relief="flat", highlightthickness=1, highlightbackground=EDGE)
                    c.insert(0, str(r["value"]))
                    read[r["key"]] = c.get
                    limits = "%d to %d" % (r["min"], r["max"]) if r["kind"] != "text" else "up to %d letters" % r["max"]
                    tk.Label(grid, text=limits, bg=CARD, fg=SOFT, font=F(9)).grid(row=i, column=2, sticky="w", padx=10)
                c.grid(row=i, column=1, pady=2)
            tk.Label(box, text="The save is backed up before anything is written.", bg=CARD, fg=SOFT, font=F(9)).pack(anchor="w", padx=20)

            def save():
                changes = {k: get() for k, get in read.items() if get() != was[k]}
                if not changes:
                    box.destroy()
                    return

                def done(_):
                    box.destroy()
                    status.set("Saved %s." % (title or name))
                    refresh_islands()
                    if slot is not None:
                        load_miis()
                work(lambda: core.edit_values(name, changes, slot), done)
            foot = tk.Frame(box, bg=CARD)
            foot.pack(anchor="e", padx=20, pady=14)
            button(foot, "Save", save, bg=YELLOW).pack(side="left", padx=8)
            button(foot, "Cancel", box.destroy).pack(side="left")
        work(lambda: core.values(name, slot), show)

    def restore(name, b):
        if not messagebox.askyesno("Restore", "Put back the backup \"%s\" of %s?\n\nThe save of now is kept as a backup too." % (b.name, name), parent=root):
            return

        def done(_):
            status.set("Restored %s." % name)
            refresh_islands()
        work(lambda: core.restore(name, b), done)

    def new_island(copy):
        source = filedialog.askopenfilename(parent=root, title="Choose a save: a .zip, or the Player.sav in a save folder", filetypes=SAVES) if copy else None
        if copy and not source:
            return
        name = simpledialog.askstring("New island", "Name (letters, digits, spaces):", parent=root)
        if not name:
            return

        def done(_):
            core.set_active(name)
            refresh_islands()
            status.set("%s is ready." % name)
        work(lambda: core.new_profile(name, source), done)

    for text, cmd in (("New island", lambda: new_island(False)), ("Import a save", lambda: new_island(True)), ("Refresh", refresh_islands)):
        b = button(isl_bar, text, cmd)
        b.pack(side="left", padx=(0, 8))
        locked.append(b)

    # ---- Miis of the chosen island
    mii_bar, mii_list = scroll_tab("Miis")
    MIIS = [("Mii files", "*.ltdmii *.ltd"), ("All files", "*")]
    residents = {"of": None, "list": []}

    def load_miis():
        name = core.active_profile()
        if not name or core.missing_parts():
            return show_miis((name, []))
        work(lambda: (name, core.miis(name)), show_miis)

    def show_miis(found):
        residents["of"], residents["list"] = found
        for w in mii_list.winfo_children():
            w.destroy()
        if not residents["list"]:
            tk.Label(mii_list, text="No Miis here yet: play once to make an island.", bg=CARD, fg=SOFT, font=F(11)).pack(anchor="w", pady=24)
        for slot, who in residents["list"]:
            row = tk.Frame(mii_list, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
            row.pack(fill="x", pady=3, padx=(0, 8))
            tk.Label(row, text=who or "(no name)", bg=CARD, fg=INK, font=F(11, "bold")).pack(side="left", padx=12, pady=8)
            button(row, "Export", lambda s=slot, w=who: export_mii(s, w)).pack(side="right", padx=8, pady=5)
            button(row, "Replace", lambda s=slot, w=who: replace_mii(s, w)).pack(side="right", pady=5)
            button(row, "Edit", lambda s=slot, w=who: edit(residents["of"], s, w)).pack(side="right", padx=8, pady=5)

    def export_mii(slot, who):
        file = filedialog.asksaveasfilename(parent=root, title="Export %s" % who, initialfile=re.sub(r"[/\\\0]", "_", who or "Mii") + ".ltdmii", filetypes=[("LTDLauncher Mii", "*.ltdmii"), ("ShareMii file", "*.ltd")])
        if file:
            name = residents["of"]
            work(lambda: core.export_mii(name, slot, file), lambda _: status.set("Exported %s to %s" % (who, file)))

    def replace_mii(slot, who, file=None):
        file = file or filedialog.askopenfilename(parent=root, title="The Mii that replaces %s" % who, filetypes=MIIS)
        if not file:
            return
        name = residents["of"]

        def ask(new):
            if messagebox.askyesno("Replace a Mii", "Replace %s with %s?\n\nHome, friends and level stay. The save is backed up first." % (who, new), parent=root, default="no"):
                work(lambda: core.replace_mii(name, slot, file), lambda _: (load_miis(), status.set("%s is now %s." % (who, new))))
        work(lambda: core.mii_file_name(file), ask)

    def import_mii():
        if not residents["list"]:
            messagebox.showinfo("LTDLauncher", "There is no Mii on this island yet: make one in the game first.", parent=root)
            return
        file = filedialog.askopenfilename(parent=root, title="Import a Mii", filetypes=MIIS)
        if not file:
            return
        box = tk.Toplevel(root, bg=CARD)
        box.title("Who is replaced?")
        box.transient(root)
        tk.Label(box, text="The Mii you choose is replaced.\nIts home, friends and level stay, and go to the new Mii.", bg=CARD, fg=INK, justify="left").pack(anchor="w", padx=18, pady=(14, 6))
        names = tk.Listbox(box, height=min(14, len(residents["list"])), width=34, bg=CREAM, fg=INK, relief="flat", exportselection=False)
        names.pack(padx=18)
        for _, who in residents["list"]:
            names.insert("end", who or "(no name)")

        def chosen():
            if names.curselection():
                slot, who = residents["list"][names.curselection()[0]]
                box.destroy()
                replace_mii(slot, who, file)
        foot = tk.Frame(box, bg=CARD)
        foot.pack(anchor="e", padx=18, pady=14)
        button(foot, "Replace", chosen, bg=YELLOW).pack(side="left", padx=8)
        button(foot, "Cancel", box.destroy).pack(side="left")

    for text, cmd in (("Import a Mii", import_mii), ("Refresh", lambda: load_miis())):
        b = button(mii_bar, text, cmd)
        b.pack(side="left", padx=(0, 8))
        locked.append(b)
    tabs.bind("<<NotebookTabChanged>>", lambda e: load_miis() if tabs.index("current") == 3 and residents["of"] != core.active_profile() else None)

    def pick_island(_e):
        core.set_active(island.get())
        chooser.selection_clear()
        residents["of"] = None
        if tabs.index("current") == 3:
            load_miis()
    chooser.bind("<<ComboboxSelected>>", pick_island)

    # ---- a visit
    def visit():
        gone = core.missing_parts()
        if gone:
            messagebox.showwarning("LTDLauncher", "The game is not built yet.\n\nOpen a terminal in the LTDLauncher folder and run:\n%s <your game file> <your prod.keys>" % core.INSTALL, parent=root)
            return
        if not core.profiles():
            core.new_profile("Island")
            refresh_islands()
        name = core.active_profile()
        on = {i.lower() for i in core.ticked()}
        mods = [m for m in shown["mods"] if m.id.lower() in on]
        missing = core.missing_all(name, mods, shown["mods"]) if not core.no_mods(name) else []
        if missing:                                                   # a mod of an earlier visit is off: with it, without it, or not at all
            here = {m.id.lower(): m for m in shown["mods"]}
            back = [here[x["id"].lower()] for x in missing if x["id"].lower() in here]
            text = core.missing_text(name, missing, here)
            if back:
                answer = messagebox.askyesnocancel("Visit without these mods?", text + "\n\nSwitch them on for this visit?", parent=root)
                if answer is None:
                    return
                if answer:
                    core.set_ticked(core.ticked() + [m.id for m in back])
                    refresh_mods()
                    mods += back
            elif not messagebox.askokcancel("Visit without these mods?", text + "\n\nVisit without them?", parent=root):
                return
        code = [m.name for m in mods if m.has_code]
        if code and not messagebox.askyesno("Mods with code", "These mods run code on your PC:\n\n%s\n\nVisit with them?" % "\n".join(code), parent=root):
            return

        menu = f1_page.get()
        f1_page.set(False)

        def run():
            v = core.Visit(name, mods, say=say, game_menu=menu)
            current["visit"] = v
            mail.put(("status", "%s is open.%s" % (name, "  " + "  ".join(v.notes) if v.notes else "")))
            mail.put(("minimise",))
            return v, v.wait()

        def done(r):
            v, rc = r
            current["visit"] = None
            root.deiconify()
            refresh_islands()
            if rc == 0:
                status.set("Welcome back.")
            else:
                status.set("The game stopped unexpectedly (code %d). Log: %s" % (rc, v.log))
                messagebox.showwarning("LTDLauncher", "The game stopped unexpectedly (code %d).\n\nIts log:\n%s" % (rc, v.log), parent=root)
        play.configure(text="Opening")
        work(run, done)

    def close():
        if current["visit"] and not messagebox.askyesno("LTDLauncher", "The game is still open. Close the launcher anyway?\n\nThe game keeps running.", parent=root):
            return
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)

    refresh_mods()
    refresh_settings()
    refresh_islands()
    gone = core.missing_parts()
    status.set("Ready." if not gone else "The game is not built yet: run %s in a terminal." % core.INSTALL)
    poll()
    tabs.select(first_tab)
    if first_file:
        root.after(400, lambda: install_mod(first_file))
    shot = os.environ.get("LTDL_TEST_TAB")                            # tests: show one tab, then leave
    if shot:
        tabs.select(int(shot))
        root.after(int(os.environ.get("LTDL_TEST_MS", "4000")), root.destroy)
    root.mainloop()
    return answer["next"]


def own_python_has_gtk():
    """GTK 4 comes with the system's Python; the project's own (a venv of it) does not see it by itself."""
    try:
        import gi
    except ImportError:
        try:
            base = os.path.join(sys.base_prefix, "bin", "python%d.%d" % sys.version_info[:2])
            seen = subprocess.run([base, "-c", "import sys; print(*sys.path, sep='\\n')"], capture_output=True, text=True, timeout=20).stdout.splitlines()
        except (OSError, subprocess.TimeoutExpired):
            return False
        sys.path += [d for d in seen if d and d not in sys.path]
    try:
        import cairo  # noqa: F401
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        return Gtk.init_check()
    except (ImportError, ValueError, AttributeError):
        return False


def tell(text):
    """One message in a window of the system."""
    if core.MAC:
        subprocess.run(["/usr/bin/osascript", "-e", "on run a", "-e", "display alert \"LTDLauncher\" message (item 1 of a)", "-e", "end run", text], stdout=subprocess.DEVNULL)
    elif shutil.which("zenity"):
        subprocess.run(["zenity", "--error", "--no-markup", "--title=LTDLauncher", "--text=" + text], stderr=subprocess.DEVNULL)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", nargs="?")
    p.add_argument("--plain", action="store_true"); p.add_argument("--theme", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--list", action="store_true"); p.add_argument("--play", action="store_true"); p.add_argument("--tell", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--island"); p.add_argument("--no-mods", action="store_true"); p.add_argument("--f1-menu", action="store_true"); p.add_argument("--seconds", type=int, default=0)
    p.add_argument("--env", action="append", default=[]); p.add_argument("--install"); p.add_argument("--yes", action="store_true")
    p.add_argument("--tick", action="append", default=[]); p.add_argument("--untick", action="append", default=[])
    p.add_argument("--export-save", metavar="ZIP")
    p.add_argument("--new-island"); p.add_argument("--from", dest="source"); p.add_argument("--set", action="append", default=[])
    a = p.parse_args()
    try:
        if a.set:
            for kv in a.set:
                core.set_setting(*kv.split("=", 1) if "=" in kv else (kv, ""))
                print("saved: " + kv)
        if a.new_island:
            print("made " + str(core.new_profile(a.new_island, a.source)))
        if a.export_save:
            name = a.island or core.active_profile()
            if name not in core.profiles():
                raise core.Problem("There is no island \"%s\"." % name)
            core.export_save(name, a.export_save)
            print("exported %s to %s" % (name, a.export_save))
        if a.install:
            info = core.mod_file_info(a.install)
            print(ask_text(info))
            if not a.yes and input("[y/N] ").strip().lower() not in ("y", "yes"):
                return 1
            print(core.install_mod_file(a.install).strip())
        if a.tick or a.untick:
            known = {m.id.lower(): m.id for m in core.scan_mods()[0]}
            for i in a.tick:
                if i.lower() not in known:
                    raise core.Problem("There is no usable mod with the id %s (see --list)." % i)
            off = {i.lower() for i in a.untick}
            core.set_ticked([i for i in core.ticked() if i.lower() not in off] + [known[i.lower()] for i in a.tick])
        if a.list:
            print("islands: " + (", ".join(("* " if n == core.active_profile() else "") + n for n in core.profiles()) or "none"))
            on = {i.lower() for i in core.ticked()}
            good, bad = core.scan_mods()
            for m in good:
                print("[%s] %s  %s %s (%s)" % ("x" if m.id.lower() in on else " ", m.id, m.name, m.version, m.kind))
            for n, why in bad:
                print("[!] %s: %s" % (n, why))
            gone = core.missing_parts()
            print("game: " + ("ready" if not gone else "not built, missing " + ", ".join(gone)))
        if a.play:
            name = a.island or core.active_profile() or core.new_profile("Island").name
            if name not in core.profiles():
                raise core.Problem("There is no island \"%s\"." % name)
            on = {i.lower() for i in core.ticked()}
            mods = [] if a.no_mods else [m for m in core.scan_mods()[0] if m.id.lower() in on]
            for x in core.missing_all(name, mods, core.scan_mods()[0]):
                print("note: this island was visited with %s before, which is not on now%s" % (x["name"], ". The game removes its buildings and objects for good when it saves" if x["places"] else ""))
            v = core.Visit(name, mods, a.seconds, dict(kv.split("=", 1) for kv in a.env), say=print, game_menu=a.f1_menu)
            for note in v.notes:
                print("note: " + note)
            print("log: %s" % v.log)
            rc = v.wait()
            print("the game ended with code %d" % rc)
            return 0 if rc == 0 else 1
        if any((a.set, a.export_save, a.new_island, a.install, a.tick, a.untick, a.list)):
            return 0
    except core.Problem as e:
        print("STOPPED: %s" % e, file=sys.stderr)
        if a.tell:                                              # started by an island's shortcut: nobody sees the terminal's text
            tell(str(e))
        return 1
    if a.theme:
        core.take_theme()
        return 0
    if not a.plain and own_python_has_gtk():
        import ltdl_window
        return ltdl_window.run(a.file)
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("The window needs Tk for Python (package python3-tk, python3-tkinter or tk; python-tk on a Mac). %s installs it.\n"
              "Without it: ltdlauncher.py --play" % core.INSTALL, file=sys.stderr)
        return 1
    again = window(a.file)
    while again == "again":
        again = window(first_tab=1)
    return again


if __name__ == "__main__":
    sys.exit(main())
