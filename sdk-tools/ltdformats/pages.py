"""Pages of a mod's own: one more screen for the game, with tabs, switches, buttons, drop-downs and text boxes (codemod/include/ltdpage.h fills it).

The layout is put together from pieces of the game's own menus, on the player's computer: title, rows and OK from the game settings,
the tabs from the voice page of the Mii creator.

  T_Title_00   title              L_Tab_00 to 04     tabs                 L_OK_00   OK
  N_Row_00 to 05: T_Row_00 the label, P_Row_00 the line under it, L_Switch_00 a switch, L_Button_00 a white button
  N_Picks_00: L_Pick_00 to 11    what a drop-down offers
"""
import copy
import re
import struct

from . import bflyt

ROWS, TABS, PICKS = 6, 5, 12
OPTIONS, VOICE = "Menu_OptionSetting_00", "MiiEditor_VoiceBase_00"      # where the pieces come from
NAME = re.compile(r"[A-Z][A-Za-z0-9]{2,23}\Z")


def _floats(section, **to):
    """Another place, scale or size for a pane."""
    s, at = bytearray(section), {"x": 0x2C, "y": 0x30, "scale_x": 0x44, "scale_y": 0x48, "width": 0x4C, "height": 0x50}
    for key, value in to.items():
        struct.pack_into("<f", s, at[key], value)
    return bytes(s)


def _font(section, size):
    """Another size for the words of a part, instead of a scale: the game moves the scale itself while the hand is on a button."""
    s = bytearray(section)
    for i in range(struct.unpack_from("<I", s, 0x54)[0]):
        at = struct.unpack_from("<I", s, 0x60 + 40 * i + 28)[0]
        if at and s[at:at + 4] == b"txt1":
            struct.pack_into("<2f", s, at + 0x70, size, size)
    return bytes(s)


def _named(section, name, visible=True):
    s = bytearray(section)
    s[0x0C:0x24] = name.encode("ascii").ljust(24, b"\0")
    s[8] = s[8] & 0xFE | visible
    return bytes(s)


def _own(layout, name):
    """A piece with its extra data, without its children."""
    at = layout.pane(name).index
    after = layout.sections[at + 1]
    return [layout.sections[at]] + ([after] if after[:4] == b"usd1" else [])


def _inside(parent, children):
    return parent + [b"pas1\x08\0\0\0"] + [s for c in children for s in c] + [b"pae1\x08\0\0\0"]


def _fonts(layout):
    s = next(s for s in layout.sections if s[:4] == b"fnl1")
    count = struct.unpack_from("<H", s, 8)[0]
    return [s[12 + o:s.index(b"\0", 12 + o)] for o in struct.unpack_from("<%dI" % count, s, 12)]


def _tab(voice, here):
    """The voice page's tab. Its text brings its look (the material) along, and finds the same font in this layout."""
    s = bytearray(voice.pane("L_BtnCustom_00").data)
    for i in range(struct.unpack_from("<I", s, 0x54)[0]):
        at = struct.unpack_from("<I", s, 0x60 + 40 * i + 28)[0]
        if at and s[at:at + 4] == b"txt1":
            material, font = struct.unpack_from("<2H", s, at + 0x58)
            struct.pack_into("<2H", s, at + 0x58, here.add_material(voice, material), _fonts(here).index(_fonts(voice)[font]))
    return [bytes(s)]


def layout(options, voice, name):
    """The page's layout. options, voice: those two layouts of the game, as Bflyt."""
    options = copy.copy(options)
    options.sections = list(options.sections)
    tab = _tab(voice, options)
    pick, button = [_font(tab[0], 0.62)], [_font(options.pane("L_BabyBtn_00").data, 1.3)]

    def piece(source, new, visible=True, code=True, **to):
        out = [s for s in _own(options, source)] if isinstance(source, str) else list(source)
        out[0] = _floats(_named(out[0], new, visible), **to)
        return [bflyt.by_code(out[0])] + out[1:] if code else out

    rows = []
    for i in range(ROWS):
        group = piece("N_Camera_00", "N_Row_%02d" % i, False, False, x=0.0, y=295.0 - 106.0 * i)
        rows.append(_inside(group, [
            piece("P_Line_00", "P_Row_%02d" % i, True, False, x=0.0, y=-53.0),
            piece("T_CameraLR_00", "T_Row_%02d" % i, x=-692.0, y=0.0, width=900.0),
            piece("L_BtnOnOff_00", "L_Switch_%02d" % i, False, False, x=585.0, y=0.0),
            piece(button, "L_Button_%02d" % i, False, x=470.0, y=0.0, scale_x=0.6, scale_y=0.56)]))
    picks = [piece(pick, "L_Pick_%02d" % i, False, x=410.0 * (i % 3 - 1), y=265.0 - 140.0 * (i // 3), scale_x=1.55, scale_y=1.45) for i in range(PICKS)]
    tabs = [piece(tab, "L_Tab_%02d" % i, False, x=0.0, y=400.0, scale_x=1.0, scale_y=1.0) for i in range(TABS)]
    everything = _inside(_own(options, "N_All_00"), rows + [_inside(piece("N_Camera_00", "N_Picks_00", True, False, x=0.0, y=0.0), picks)] + tabs
                         + [piece("T_Title_00", "T_Title_00"), _own(options, "L_OK_00")])
    new = copy.copy(options)
    start, end = options.block(options.pane("N_All_00"))
    new.sections = options.sections[:start] + everything + options.sections[end:]
    for i, s in enumerate(new.sections):
        if s[:4] == b"lyt1":                                    # its own name stands in its head
            at = s.index(OPTIONS.encode("ascii"))
            s = s[:at] + name.encode("ascii") + b"\0"
            s += b"\0" * (-len(s) % 4)
            new.sections[i] = s[:4] + struct.pack("<I", len(s)) + s[8:]
    return new


def screen_row(rows, name):
    """The page in the game's list of screens (RSDB/UIScreen), which stays sorted by name."""
    if any(r["Name"] == name for r in rows):
        return
    row = copy.deepcopy(next(r for r in rows if r["Name"] == "OptionSetting"))
    row.update({"Name": name, "Class": "UICommonScreen", "BodyLayoutFile": name})
    rows.append(row)
    rows.sort(key=lambda r: r["Name"])


def menu_files(root, name):
    """The page's layout, and the tab it uses, among the menus that are there on the island (UI/LayoutArchiveCategory)."""
    for new in (name, "Button_CategoryText_00"):
        if new not in root["Game"]:
            root["Game"].append(new)                            # (at the end: merge-stage joins what several mods add there)
