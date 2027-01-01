"""Dreams of your own from a short description (ltdkit dream build). docs/guides/dreams.md explains it.

    {
      "dream": "FrogParty",                       its name: letters and digits
      "like": "Watering",                         a dream of the game: its place, light, music and poses
      "miis": 4,                                  who is in it: 0 is the dreamer, 1, 2, ... are others from the island
      "scenes": [
        {"seconds": 4, "camera": {"from": [0, 2, 6], "to": [0, 1, 0]},
         "do": [{"mii": 0, "at": [0, 0, 1], "turn": 0, "pose": "DemoPR000046_FrogJump", "say": "Ribbit?", "after": 1}]}
      ]
    }
The dream becomes a script (AI tree) like the game's own dreams: made of nodes of theirs, linked anew."""
import math
import re
import struct

from .ainbtree import AinbDoc, AinbError

NAME = re.compile(r"[A-Za-z][A-Za-z0-9]{1,31}")
FIELDS = {"dream", "like", "miis", "scenes", "objects", "music", "prize", "chance", "note"}
SCENE = {"seconds", "camera", "zoom", "do", "note"}
DEED = {"mii", "after", "at", "turn", "wear", "pose", "face", "say", "walk", "speed", "hide", "show", "size", "effect", "note"}
MOST = 10                                          # Miis in a dream
# in the order of the game's own list ("Invalid" comes before them, as -1)
FACES = """Normal Blink OpenMouth BlinkOpenMouth Smile SmileOpenMouth Anger AngerOpenMouth Sorrow SorrowOpenMouth Surprise SurpriseOpenMouth Frustrated FrustratedOM
ShoutCloseMouth Shout DisappointCloseMouth Disappoint EyesShutTightly Sing Jizoface RaiseEyebrow Enthusiastic Blush BlushOpenMouth BlushSmile BlushBlink BlushAngerCloseEyes
BlushFrustrated NappingBlush NappingBlushOpenMouth BlushSurprise BlushFeelsGood BlushSurpriseOpenMouth NappingBlushSmileMouth WinkLeft WinkRight WinkLeftOpenMouth
WinkRightOpenMouth LikeWinkLeft LikeWinkRight WinkRightPucherMouth WinkLeftPucherMouth SmileAnger AngerCloseEyes CryCM Cry UnspeakableCM Unspeakable Lousy LousyOM
Stupefaction StupefactionOpenMouth ConfusionCM Confusion ImpressionCM Impression Smug SmugOM Napping NappingOpenMouth Great PoutingLips Sour Faceless BlinkAngerMouth
Tickles Freezing BadSurprise Enlightenment Iffy Unpalatable FeelsGood OpenMouthBig BlushSmileOpenMouth""".split()
# what the game's own scenes play on Miis
EFFECTS = """Notice Notice_R DemoMiiKoukasen Demo_Mii_OneSideLove_HeartBeamOut_ZoomIn PanicSweat mc_BackGroundWhite_FadeIn mc_BathSteam mc_ChangeFaceEnd mc_DemoDM104008S01_WalkOut
mc_DemoDM104042_LeanBackGlide mc_DemoDM104042_LiftOneLegGlide mc_DemoDM104042_SpinJumpAndFastSpin mc_DemoDrinkingFountainRainbow mc_DemoMiiFaceSplash mc_DemoMiiPanicSweat
mc_Demo_Angry mc_Demo_Anxiety mc_Demo_Gas_Long mc_Demo_Gas_LongUpDown mc_Demo_Gas_Onetime mc_Demo_Gas_rhythm mc_Demo_LowAngle_Light mc_Demo_MiiShine mc_Doze mc_Dream_SpinHit
mc_ExtremeBlush mc_Love mc_PointLove mc_Shadow mc_Shadow3D mc_ShadowUFO mc_Wink""".split()


def _number(v, what, low=None, high=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or low is not None and v < low or high is not None and v > high:
        raise AinbError("%s must be a number%s (got %r)" % (what, "" if low is None else " from %g%s" % (low, "" if high is None else " to %g" % high), v))
    return float(v)


def _place(v, what):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise AinbError("%s is [right, up, front] in meters (got %r)" % (what, v))
    return [_number(x, what, -200, 200) for x in v]


def _known(d, allowed, what):
    if not isinstance(d, dict):
        raise AinbError("%s must be {...} (got %r)" % (what, d))
    if set(d) - allowed:
        raise AinbError("%s: unknown: %s. It takes: %s" % (what, ", ".join(sorted(set(d) - allowed)), ", ".join(sorted(allowed - {"note"}))))


def _deeds(scene):
    return scene.get("do", [])


def _who(deed, miis):
    """The Miis a deed is for, as numbers."""
    m = deed.get("mii", 0)
    m = list(range(miis)) if m == "all" else list(range(1, miis)) if m == "others" else m if isinstance(m, list) else [m]
    if not m or any(isinstance(x, bool) or not isinstance(x, int) or not 0 <= x < miis for x in m):
        raise AinbError('"mii" is a number from 0 to %d, a list of them, "all" or "others" (got %r)' % (miis - 1, deed.get("mii")))
    return m


def check(spec):
    """Everything about a dream that can be checked without the game."""
    _known(spec, FIELDS, "a dream")
    if not isinstance(spec.get("dream"), str) or not NAME.fullmatch(spec["dream"]):
        raise AinbError('"dream" must be a name of letters and digits, at most 32')
    if not isinstance(spec.get("like", "Watering"), str):
        raise AinbError('"like" is the name of a dream of the game (ltdkit dream list)')
    miis = spec.get("miis", 1)
    if isinstance(miis, bool) or not isinstance(miis, int) or not 1 <= miis <= MOST:
        raise AinbError('"miis" is a number from 1 to %d' % MOST)
    _number(spec.get("chance", 1), '"chance"', 0, 1000000)
    if not isinstance(spec.get("scenes"), list) or not spec["scenes"]:
        raise AinbError('"scenes" is a list with at least one scene')
    for o in spec.get("objects", []):
        _known(o, {"object", "x", "y", "turn", "note"}, "an object")
        if not isinstance(o.get("object"), str) or any(isinstance(o.get(k), bool) or not isinstance(o.get(k), int) for k in ("x", "y")):
            raise AinbError('an object is {"object": "ObjTreePalm", "x": 9, "y": 7, "turn": 90} (got %r)' % (o,))
        _number(o.get("turn", 0), '"turn"')
    for i, s in enumerate(spec["scenes"], 1):
        try:
            _known(s, SCENE, "a scene")
            _number(s.get("seconds", 3), '"seconds"', 0.1, 120)
            if "zoom" in s:
                _number(s["zoom"], '"zoom"', 5, 120)
            if "camera" in s:
                _known(s["camera"], {"from", "to"}, '"camera"')
                _place(s["camera"].get("from"), '"from"'); _place(s["camera"].get("to"), '"to"')
            if not isinstance(_deeds(s), list):
                raise AinbError('"do" is a list')
            for d in _deeds(s):
                _known(d, DEED, "a line of \"do\"")
                _who(d, miis)
                _number(d.get("after", 0), '"after"', 0, 120); _number(d.get("turn", 0), '"turn"'); _number(d.get("speed", 1.5), '"speed"', 0.1, 20)
                if "size" in d:
                    _number(d["size"], '"size"', 0.05, 20)
                for k in ("at", "walk"):
                    if k in d:
                        _place(d[k], '"%s"' % k)
                if "turn" in d and "at" not in d:
                    raise AinbError('"turn" goes with "at"')
                if "face" in d and d["face"] not in FACES:
                    raise AinbError('"face" is one of: %s' % ", ".join(FACES))
                for k in ("pose", "wear", "effect"):
                    if k in d and (not isinstance(d[k], str) or not re.fullmatch(r"[\w.-]{1,80}", d[k])):
                        raise AinbError('"%s" is a name' % k)
                say = d.get("say")
                if say is not None and not (isinstance(say, str) and say or isinstance(say, dict) and isinstance(say.get("en"), str)):
                    raise AinbError('"say" is a text, or {"en": ..., "de": ...} with at least "en"')
                if not set(d) - {"mii", "after", "note"}:
                    raise AinbError("a line of \"do\" does nothing: %r" % d)
        except AinbError as e:
            raise AinbError("scene %d: %s" % (i, e)) from None


def lines(spec):
    """[(label, what is said)] in the order of the scenes."""
    out = []
    for s in spec["scenes"]:
        for d in _deeds(s):
            if "say" in d:
                out.append(("Dream%s_%02d" % (spec["dream"], len(out)), d["say"]))
    return out


def poses(spec):
    return [d["pose"] for s in spec["scenes"] for d in _deeds(s) if "pose" in d]


BASE = "DemoPR000097"                              # the sheep dream: its frame (setup, fader, end) stays, what happens in between is new
FRAME = {"setup": 4, "end": 1, "over": 67, "light": 68, "together": 3, "in turn": 24, "wear": 5, "pose": 11, "later": 12, "say": 16, "gone": 26, "back": 32, "camera": 58, "at": 59}
OTHERS = {"wait": ("DemoPR000046", 15), "face": ("DemoPR000034", 27), "zoom": ("DemoPR000034", 34), "effect": ("DemoPR000035", 53), "size": ("DemoPR000035", 42),
          "walk": ("_LocalModule_1e4c01fab29c.module", 0), "world": ("_LocalModule_1e4c01fab29c.module", 2), "speed": ("_LocalModule_1e4c01fab29c.module", 3)}
EXPECT = {"setup": "DemoAinSetupAndCloseDemoFader.module", "over": "DemoTeardownState.module", "light": "ChangeDemoLightSettingAction", "wear": "AutoChangeClothDirection", "pose": "StartAndStopAnimSecCue",
          "later": "WaitSecDecorator.module", "say": "TalkMessageLabelDirection", "gone": "DisappearMiiByScaleAction.module", "back": "AppearMiiByScaleAction.module",
          "camera": "SetCameraLookAtAndPosInDemoSysAction.module", "at": "WarpPosAndDirDMDirection.module", "wait": "WaitSecAction", "face": "MiiExpressionCue", "zoom": "SetCameraFovyAction",
          "effect": "EmitXLinkDirection.module", "size": "ActorScaleChangeXYZSameAction.module", "walk": "WalkToPositionByStraightForDemoDirection.module", "world": "ConvertDemoTransToWorldPositionQuery",
          "speed": "SetSpeedToWalkingRequestQuery"}


def build(spec, read_tree, tree_name):
    """The dream's script. read_tree(name) gives the bytes of one of the game's trees."""
    check(spec)
    doc = AinbDoc.parse(read_tree(BASE + ".root"))
    others = {n: AinbDoc.parse(read_tree(n if n.endswith(".module") else n + ".root")) for n, _ in OTHERS.values()}
    for k, name in EXPECT.items():
        src, at = (doc, FRAME[k]) if k in FRAME else (others[OTHERS[k][0]], OTHERS[k][1])
        if at >= len(src.nodes) or src.node_name(at) != name:
            raise AinbError("this game's dreams are built differently (%s): dreams can only be made for game 1.0.0" % k)
    doc.header[1] = doc.string(tree_name)
    child = bytes(doc.plugs(FRAME["together"], "child")[0][1])      # an unnamed child, to copy
    next_ = bytes(doc.plugs(FRAME["in turn"], "transition")[0][1])
    miis = spec.get("miis", 1)

    def new(kind, **inputs):
        src, at = (doc, FRAME[kind]) if kind in FRAME else (others[OTHERS[kind][0]], OTHERS[kind][1])
        i = doc.clone_node(src, at, keep_plugs=False)
        for k, v in inputs.items():
            if isinstance(v, tuple):
                doc.set_input(i, k, blackboard=v[0])
            else:
                doc.set_input(i, k, v)
        return i

    def group(kind, children):
        i = new(kind)
        for c in children:
            raw = bytearray(child)
            struct.pack_into("<i", raw, 0, c)
            doc.add_plug(i, "child", raw)
        return i

    def later(seconds, node):
        i = new("later", Sec=seconds)
        raw = bytearray(doc.plugs(FRAME["later"], "child")[0][1])
        struct.pack_into("<i", raw, 0, node)
        doc.add_plug(i, "child", raw)
        return i

    labels = iter(lines(spec))

    def deed(d, shown, sized):
        """(what must be so at once, what takes its time) of one line of "do". shown: the Miis that come back at the same moment: coming
        back makes a Mii its normal size, so their size is set just after it."""
        now, long = [], []
        for m in _who(d, miis):
            mii, group_of_one = ("Mii%d" % m,), ("Mii%dList" % m,)
            if "wear" in d:
                now.append(new("wear", AutoChangeClothKey=d["wear"], SlaveActorHandleList=group_of_one))
            if "at" in d:
                a = math.radians(d.get("turn", 0))
                now.append(new("at", Pos=_place(d["at"], "at"), Dir=[math.sin(a), 0.0, math.cos(a)], TargetMii=group_of_one))
            if "size" in d:
                i = new("size", Scale=d["size"], ActorHandle=mii)
                if m in shown:
                    long.append(later(0.1, i))
                else:
                    now.append(i)
            if d.get("hide"):
                now.append(new("gone", isDirect=True, MiiActor=mii))
            if d.get("show"):
                now.append(new("back", isDirect=m in sized, MiiActor=mii))
            if "face" in d:
                now.append(new("face", Expression=FACES.index(d["face"]), SlaveActorHandleList=group_of_one))
            if "pose" in d:
                now.append(new("pose", Sec=0.0, ASName=d["pose"], SlaveActorHandleList=group_of_one))
            if "effect" in d:
                i = new("effect", XLinkHandleStoreKey="", XLinkKey=d["effect"], SlaveActorHandleList=group_of_one)
                doc.set_input(i, "XLinkEmitOption", None)
                long.append(i)
            if "walk" in d:
                i = new("walk", Speed=-1.0, ActorHandleList=group_of_one)
                doc.use_query(i, new("world", DemoTrans=_place(d["walk"], "walk")), "Position")
                doc.use_query(i, new("speed", Speed=d.get("speed", 1.5)), "Request")
                long.append(i)
        if "say" in d:
            label = next(labels)[0]
            for m in _who(d, miis):
                long.append(new("say", MessageLabel=label, MessageParam=("MessageParam",), SlaveActorHandleList=("Mii%dList" % m,)))
                doc.set_property(long[-1], "Prop_Mstxt", "ProgramMsg/Demo/DemoDM")
        return now, long

    # before the curtain opens: everybody in a row, then what the first scene starts with
    first, start = spec["scenes"][0], [FRAME["light"]]
    placed = {m for d in _deeds(first) if "at" in d and not d.get("after") for m in _who(d, miis)}
    for m in range(miis):
        if m not in placed:
            start.append(new("at", Pos=[1.3 * (m - (miis - 1) / 2), 0.0, 0.0], Dir=[0.0, 0.0, 1.0], TargetMii=("Mii%dList" % m,)))
    if "camera" not in first:
        start.append(new("camera", CameraPos=[0.0, 1.6 + 0.2 * miis, 4.0 + 1.2 * miis], LookAtPosition=[0.0, 0.9, 0.0]))
    scenes = []
    for n, s in enumerate(spec["scenes"]):
        now, long = [], [new("wait", Sec=_number(s.get("seconds", 3), "seconds"))]
        if "camera" in s:
            now.append(new("camera", CameraPos=_place(s["camera"]["from"], "from"), LookAtPosition=_place(s["camera"]["to"], "to")))
        if "zoom" in s:
            now.append(new("zoom", Degree=float(s["zoom"])))
        shown, sized = {}, {}                      # by the moment
        for d in _deeds(s):
            for what, where in (("show", shown), ("size", sized)):
                if d.get(what):
                    where.setdefault(d.get("after", 0), set()).update(_who(d, miis))
        for d in _deeds(s):
            at = d.get("after", 0)
            a, b = deed(d, shown.get(at, ()), sized.get(at, ()))
            if d.get("after"):
                long.append(later(float(d["after"]), group("together", a + b)))
            else:
                now += a
                long += b
        if n == 0:
            start += now
            now = []
        scenes.append(group("together", now + long))
    setup, main = FRAME["setup"], group("in turn", scenes + [FRAME["over"]])
    doc.set_plug(setup, "child", 0, target=group("together", start))
    raw = bytearray(next_)
    struct.pack_into("<i", raw, 0, FRAME["end"])
    struct.pack_into("<I", raw, 4, doc.add_transition())
    doc.add_plug(main, "transition", raw)
    doc.set_plug(setup, "transition", 0, target=main)
    return doc.build()
