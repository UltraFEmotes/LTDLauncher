"""Tests of ltdl_market.py against a pretend marketplace on this computer: python3 linux/test_market.py (no internet, no window needed)."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import stat
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ltdl_core as core  # noqa: E402
import ltdl_market as market  # noqa: E402

ME = "11111111-2222-3333-4444-555555555555"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + (640).to_bytes(4, "big") + (360).to_bytes(4, "big") + b"\x08\x06\0\0\0" + b"x" * 40
JPG = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08" + (360).to_bytes(2, "big") + (640).to_bytes(2, "big") + b"\x03" + b"y" * 40
bad = []


def ok(good, what):
    print(("ok    " if good else "WRONG ") + what)
    if not good:
        bad.append(what)


def said(fn):
    try:
        fn()
    except core.Problem as e:
        return str(e)
    return ""


class Fake:
    seen, room, rows, likes, mode, turns = [], {}, [], set(), "", 0
    mod = b""
    shop = {}


class H(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def any(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        path, _, q = self.path.partition("?")
        m, f, code, out = self.command, Fake, 200, b"[]"
        f.seen.append((m, self.path, dict(self.headers), body))
        login = lambda: json.dumps({"access_token": "access%d" % f.turns, "refresh_token": "refresh%d" % f.turns, "expires_in": 3600, "user": {"id": ME, "user_metadata": {"full_name": "weird", "custom_claims": {"global_name": "Weird\u0007MM"}}}}).encode()
        if f.mode == "down":
            code, out = 503, b"<html>"
        elif path == "/web/catalogue.json":
            out = json.dumps(f.shop).encode()
        elif path == "/web/pictures/a.png":
            out = PNG
        elif path == "/web/files/good.ltdlmod":
            out = f.mod
        elif path == "/web/files/moved.ltdlmod":
            self.send_response(302)
            self.send_header("Location", "/web/files/good.ltdlmod")
            self.end_headers()
            return
        elif path.startswith("/web/"):
            code, out = 404, b""
        elif path == "/auth/v1/token":
            f.turns += 1
            code, out = (200, b"[]") if f.mode == "odd" else (400, b'{"msg":"Invalid Refresh Token"}') if f.mode == "out" else (200, login())
        elif path.startswith("/storage/v1/object/waiting") and m == "POST":
            if f.mode == "full" and len(f.room) == 1:
                code, out = 400, b'{"message":"new row violates row-level security policy"}'
            else:
                f.room[path.rsplit("waiting/", 1)[1]] = body
        elif path == "/storage/v1/object/waiting" and m == "DELETE":
            for n in json.loads(body)["prefixes"]:
                f.room.pop(n, None)
        elif "/authenticated/waiting/" in path:
            out = f.room[urllib.parse.unquote(path.rsplit("waiting/", 1)[1])]
        elif path == "/rest/v1/uploads" and m == "POST":
            if f.mode == "norow":
                code, out = 400, b'{"message":"You have this version waiting already."}'
            else:
                f.rows.append(dict(json.loads(body), id="00000000-0000-0000-0000-000000000001", status="waiting", note="", profiles={"name": "Clover"}))
                code, out = 201, b""
        elif path == "/rest/v1/uploads" and m == "GET":
            out = json.dumps(f.rows + [5, {"id": "no"}]).encode()
        elif path == "/rest/v1/uploads" and m == "DELETE":
            f.rows.clear()
        elif path.endswith("/is_admin"):
            out = b"true"
        elif path == "/rest/v1/rpc/decide":
            code, out = 204, b""
            self.send_response(code)
            self.end_headers()
            return
        elif path == "/rest/v1/likes" and m == "POST":
            f.likes.add(json.loads(body)["mod_id"])
        elif path == "/rest/v1/likes" and m == "DELETE":
            f.likes.discard(urllib.parse.unquote(q.rsplit("eq.", 1)[1]))
        elif path == "/rest/v1/likes":
            out = json.dumps([{"mod_id": x} for x in f.likes]).encode()
        elif path == "/moved/rest/v1/rpc/is_admin":
            code = 404
        self.send_response(code)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
    do_GET = do_POST = do_DELETE = any


def main():
    web = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    at = "http://127.0.0.1:%d" % web.server_port
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        good = tmp / "good.ltdlmod"
        with zipfile.ZipFile(good, "w") as z:
            z.writestr("mod.json", json.dumps({"ltdlmod": 1, "id": "LetMiiSwim", "name": "Let Mii Swim", "version": "1.0.0", "gameVersion": "1.0.0", "author": "WeirdMM", "description": "x"}))
            z.writestr("recipe.json", json.dumps({"steps": [{"do": "code build"}]}))
        Fake.mod = good.read_bytes()
        (tmp / "a.png").write_bytes(PNG)
        (tmp / "b.jpg").write_bytes(JPG)
        (tmp / "c.png").write_bytes(b"GIF89a no picture")
        entry = {"id": "swim", "name": "Let Mii Swim", "author": "WeirdMM", "category": "gameplay", "version": "1.0", "short": "Into\nthe sea", "about": "a\nb\u0007", "pictures": ["pictures/a.png", "../x.png", "pictures/.h.png", "a.exe"],
                 "size": len(Fake.mod), "downloads": 7, "updated": "2027-01-02", "code": True, "ai": True, "likes": 4, "file": at + "/web/files/good.ltdlmod", "sha256": hashlib.sha256(Fake.mod).hexdigest().upper()}
        Fake.shop = {"format": 1, "featured": ["SWIM"], "mods": [entry, dict(entry, id="SWIM"), dict(entry, id="../x"), dict(entry, id="b", name=""), dict(entry, id="hat", name="A Hat", category="??", updated="soon", downloads=True, ai="yes"), 5]}

        # ---- where it is
        ok(market.find() == (market.OURS, core.DATA / "market") and all(market.safe(x) for x in (market.OURS.list, market.OURS.files, market.OURS.server)) and market.OURS.key.startswith("sb_publishable_"), "the marketplace's own place, with the public key only")
        ok([market.safe(a) for a in ("https://a.b/c", "http://127.0.0.1:5/", "http://a.b/", "https://u:p@a.b/", "file:///etc/passwd", "https://[", "")] == [True, True, False, False, False, False, False], "only encrypted addresses, or this computer")
        ok(market.parse_site('{"list":"http://a.b","files":"https://a.b","server":"","key":""}') is None, "a place without encryption is none")
        site = market.parse_site(json.dumps({"list": at + "/web", "files": at + "/web/files/", "server": at, "key": "public"}))
        s = market.Server(site, tmp / "data")

        # ---- list and pictures
        found = s.read_list()
        a, b = found.mods
        ok([a.id, b.id] == ["swim", "hat"] and a.category == "Gameplay" and b.category == "Other" and a.pictures == ["pictures/a.png"] and a.short == "Into the sea" and a.about == "a\nb" and a.ai and not b.ai and b.updated is None and b.downloads == 0, "the list is read, odd things are left out")
        ok(found.shelves() == ["All", "Gameplay", "Other"] and found.window() is a, "shelves and the mod in the window")
        ok([m.id for m in found.find("All", "", "Newest")] == ["swim", "hat"] and [m.id for m in found.find("All", "", "Name")] == ["hat", "swim"] and [m.id for m in found.find("All", "sea MII", "Newest")] == ["swim"] and not found.find("Other", "mii", "Name"), "searching and order")
        ok(all(market.load(x) is None for x in ("[]", "{", '{"format":2,"mods":[]}', '{"format":1}', "[" * 100000)), "no list: no crash")
        ok(s.picture("pictures/a.png") == PNG and s.picture("pictures/none.png") is None and s.picture("../good.png") is None, "pictures are fetched, and only from the list's folder")
        (s.cache / "pictures" / "old.png").write_bytes(PNG)
        s.read_list()
        ok(not (s.cache / "pictures" / "old.png").exists() and (s.cache / "pictures" / "a.png").exists(), "pictures nobody needs go away")
        Fake.mode = "down"
        ok(len(s.read_list().mods) == 2, "without internet: the list from last time")
        Fake.mode = ""
        ok(market.picture_size(PNG) == (640, 360) and market.picture_size(JPG) == (640, 360) and market.picture_size(b"GIF89a") is None and market.picture_size(b"\xff\xd8\xff") is None, "picture sizes")

        # ---- downloads
        parts = []
        file = s.download(a, parts.append)
        ok(file.read_bytes() == Fake.mod and parts[-1] == 1, "a mod is downloaded and is the right one")
        a.file = at + "/web/files/moved.ltdlmod"
        second = s.download(a)
        ok(second.exists() and not file.exists(), "a download that was moved elsewhere works, the older file is gone")
        for what, change in (("other contents", {"sha256": "0" * 64}), ("longer than said", {"size": len(Fake.mod) - 1}), ("shorter than said", {"size": len(Fake.mod) + 1}), ("from elsewhere", {"file": "http://127.0.0.1:1/x.ltdlmod"}),
                             ("a way out", {"file": at + "/web/files/../x"}), ("missing", {"file": at + "/web/files/none.ltdlmod"})):
            m = market.Mod(**{**a.__dict__, **change})
            ok(bool(said(lambda: s.download(m))), "no download: " + what)
        ok(not list((tmp / "data").glob("got-*")), "nothing of a bad download stays")

        # ---- signing in
        def browse(answer, wrong=True):
            def go(address):
                q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(address).query))
                back = urllib.parse.urlsplit(q["redirect_to"])
                assert q["provider"] == "discord" and q["code_challenge_method"] == "s256" and back.hostname == "localhost" and back.port in market.PORTS

                def visit():
                    hung = socket.create_connection(("127.0.0.1", back.port))
                    hung.close()
                    for path in (["/favicon.ico", "/signed-in/guess?code=evil"] if wrong else []) + [back.path + answer]:
                        try:
                            urllib.request.urlopen("http://127.0.0.1:%d%s" % (back.port, path), timeout=5).read()
                        except OSError:
                            pass
                threading.Thread(target=visit, daemon=True).start()
            return go
        never = threading.Event()
        ok("Sign in first" in said(s.my_uploads), "without signing in there are no uploads")
        s.sign_in(browse("?code=the%20code"), never)
        sent = json.loads([x for x in Fake.seen if x[1].startswith("/auth/v1/token")][-1][3])
        ok(s.login["name"] == "WeirdMM" and sent["auth_code"] == "the code" and len(sent["code_verifier"]) == 64, "signing in works, and only with our own address")
        ok(stat.S_IMODE(s.login_file.stat().st_mode) == 0o600 or sys.platform == "win32", "only this user can read the sign-in")
        ok(market.Server(site, tmp / "data").login == s.login, "still signed in at the next start")
        ok("denied" in said(lambda: s.sign_in(browse("?error=x&error_description=denied"), never)), "a no in the browser is told")
        Fake.mode = "odd"
        ok("odd answer" in said(lambda: s.sign_in(browse("?code=x"), never)), "an odd answer to signing in is no crash")
        Fake.mode = ""
        stop = threading.Event()
        threading.Timer(.4, stop.set).start()
        began = time.monotonic()
        try:
            s.sign_in(lambda a: None, stop)
            ok(False, "signing in can be stopped")
        except market.Stopped:
            ok(time.monotonic() - began < 3, "signing in can be stopped")
        ok("five minutes" in said(lambda: s.sign_in(lambda a: None, never, seconds=.3)), "nobody came back from the browser")
        s.login["until"] = 0
        turns = Fake.turns
        both = [threading.Thread(target=s.my_likes) for _ in range(4)]
        [t.start() for t in both]
        [t.join() for t in both]
        ok(Fake.turns == turns + 1, "the sign-in is renewed once, not four times")

        # ---- uploads
        o = market.Offer(str(good), " Let Mii Swim ", "Into the\nsea", "Long text", "Gameplay", [str(tmp / "a.png"), str(tmp / "b.jpg")], True)
        for change, why in (({"file": ""}, "Choose the mod"), ({"file": str(tmp / "a.zip")}, "not a zip"), ({"file": str(tmp / "no.ltdlmod")}, "cannot be read"), ({"name": " "}, "name"), ({"short": "x" * 141}, "short"), ({"about": "x" * 4001}, "too long"),
                            ({"category": "Holidays"}, "category"), ({"pictures": []}, "at least one"), ({"pictures": [str(tmp / "c.png")]}, "c.png")):
            text = said(lambda: market.check(market.Offer(**{**o.__dict__, **change})))
            ok(why in text, "not sent: %s" % text)
        steps = []
        s.upload(o, steps.append)
        row = Fake.rows[0]
        ok(row["mod_id"] == "LetMiiSwim" and row["name"] == "Let Mii Swim" and row["short"] == "Into the sea" and row["code"] and row["ai"] and row["size"] == len(Fake.mod) and row["sha256"] == a.sha256 and [p.rsplit("/", 1)[1] for p in row["pictures"]] == ["p1.png", "p2.jpg"] and len(Fake.room) == 3 and len(steps) == 3, "an upload arrives as it should")
        heads = Fake.seen[-1][2]
        ok({k.lower(): v for k, v in heads.items()}.get("authorization", "").startswith("Bearer access") and "WeirdMM" not in str(heads), "the sign-in goes along, nothing else about the player")
        mine = s.my_uploads()
        ok(len(mine) == 1 and mine[0]["status"] == "waiting" and mine[0]["ai"] and mine[0]["author"] == "Clover", "my mods")
        ok(s.is_admin() and hashlib.sha256(s.waiting_file(mine[0]["file"])).hexdigest() == mine[0]["sha256"] and len(s.waiting()) == 1, "the waiting room")
        s.decide(mine[0], False, " no ")
        ok(json.loads(Fake.seen[-1][3]) == {"upload": mine[0]["id"], "yes": False, "words": "no"}, "a no with its reason")
        s.take_back(mine[0])
        ok(not Fake.rows and not Fake.room, "taking it back empties everything")
        for mode, why in (("full", "five mods"), ("norow", "waiting already")):
            Fake.mode = mode
            ok(why in said(lambda: s.upload(o)) and not Fake.room, "nothing half sent stays: " + why)
        Fake.mode = ""

        # ---- likes, reports, signing out
        s.like("Swim.1", True)
        ok(s.my_likes() == {"swim.1"}, "a like")
        s.like("Swim.1", False)
        ok(not s.my_likes(), "no like any more")
        s.report("swim", " stolen ")
        ok(json.loads(Fake.seen[-1][3]) == {"mod_id": "swim", "reason": "stolen"}, "a report")
        Fake.mode = "down"
        ok("503" in said(s.my_uploads), "a server that is down is told in words")
        Fake.mode, s.login["until"] = "out", 0
        try:
            s.my_uploads()
            ok(False, "signed out from elsewhere")
        except market.SignedOut:
            ok(s.login is None and not s.login_file.exists(), "signed out from elsewhere")
        Fake.mode = ""
        s.sign_in(browse("?code=x", wrong=False), never)
        s.sign_out()
        ok(s.login is None and not s.login_file.exists() and Fake.seen[-1][1] == "/auth/v1/logout?scope=local", "signing out")
    web.shutdown()
    print("%d WRONG" % len(bad) if bad else "ALL GOOD")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
