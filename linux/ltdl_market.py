"""The marketplace's web side for Linux and macOS, without any window: the list, pictures, downloads, signing in, uploads, and yes or
no to them. The same rules as launcher/Market.cs and launcher/MarketServer.cs. Everything here waits for the internet: call it from a thread."""
import base64
import dataclasses
import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import ltdl_core as core

ALL, OTHER = "All", "Other"
CATEGORIES = ["Miis", "Clothes", "Items", "Island", "Buildings", "Gameplay", "Sounds", "Menus & text", "Whole game"]   # what in the game a mod changes
ORDERS = ["Newest", "Most downloaded", "Name"]
LARGEST_UPLOAD, LARGEST_PICTURE, LARGEST_MOD, LARGEST_LIST = 50 << 20, 8 << 20, 512 << 20, 8 << 20
PORTS = (47811, 47812, 47813)
ODD = "The marketplace gave an odd answer. Try again later."


class SignedOut(core.Problem):
    """The player has to sign in (again)."""


class Stopped(Exception):
    """The player stopped it: nothing to tell."""


# ---------------------------------------------------------------- where it is
@dataclasses.dataclass(frozen=True)
class Site:
    """list: the folder of catalogue.json on the web; files: what every download's address has to start with; server and key:
    accounts and uploads (the key is the public one, made to be inside programs)."""
    list: str = ""
    files: str = ""
    server: str = ""
    key: str = ""

    @property
    def accounts(self):
        return bool(self.server and self.key)


# open since 0.3.4 (without a list the page says "Coming soon" and nothing is asked of any server)
OURS = Site("https://raw.githubusercontent.com/UltraFEmotes/ltdl-marketplace/main/",
            "https://github.com/UltraFEmotes/ltdl-marketplace/releases/download/",
            "https://dkdbtuhznqdojusgtnuk.supabase.co", "sb_publishable_06aavQmKcch1yy2ZLzISGw_1DFFw6m6")


def safe(address):
    """Only encrypted addresses; this PC itself is fine without, for tests."""
    try:
        u = urllib.parse.urlsplit(address)
        return bool(u.hostname) and "@" not in u.netloc and (u.scheme == "https" or u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1"))
    except ValueError:
        return False


def parse_site(text):
    o = json.loads(text)
    s = lambda k: o[k].rstrip("/") if isinstance(o.get(k), str) else ""
    site = Site(s("list") + "/", s("files") + "/", s("server"), s("key"))
    return site if safe(site.list) and safe(site.files) and (not site.server or safe(site.server)) else None


def find():
    """(site, folder for its things). LTD_MARKET_SITE names a small json file with another place, for trying things out."""
    trial = os.environ.get("LTD_MARKET_SITE")
    if trial:
        try:
            site = parse_site(Path(trial).read_text(encoding="utf-8-sig"))
            if site:
                return site, Path(str(Path(trial).resolve()) + ".data")
        except (OSError, ValueError, AttributeError):
            pass
    return OURS, core.DATA / "market"


# ---------------------------------------------------------------- the list
@dataclasses.dataclass
class Mod:
    id: str
    name: str
    author: str
    category: str
    version: str
    short: str
    about: str
    pictures: list
    size: int
    downloads: int
    updated: object
    code: bool
    file: str
    sha256: str
    likes: int
    ai: bool


def words(of, key, longest):
    v = of.get(key) if isinstance(of, dict) else None
    return "".join(c for c in v if c == "\n" or c.isprintable()).strip()[:longest] if isinstance(v, str) else ""


def line(of, key, longest):
    return words(of, key, longest).replace("\n", " ")


def number(of, key):
    v = of.get(key)
    return max(0, v) if isinstance(v, int) and not isinstance(v, bool) else 0


def good_picture(name):
    """Only plain names inside the folder ("pictures/swim-1.jpg"): no way out, pictures only."""
    return isinstance(name, str) and len(name) < 200 and bool(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*\.(png|jpe?g)", name, re.I | re.A))


class Market:
    def __init__(self, featured, mods):
        self.featured, self.mods = featured, mods

    def shelves(self):
        """The categories that have mods, in their fixed order, with "All" in front."""
        return [ALL] + [c for c in CATEGORIES + [OTHER] if any(m.category == c for m in self.mods)]

    def window(self):
        return next((m for f in self.featured for m in self.mods if isinstance(f, str) and m.id.lower() == f.lower()), None)

    def find(self, category, search, order):
        """Every word has to be somewhere in the mod's name, author, category or short text."""
        ask = search.casefold().split()
        found = sorted((m for m in self.mods if category in (ALL, m.category) and all(w in "\n".join((m.name, m.author, m.category, m.short)).casefold() for w in ask)), key=lambda m: m.name.casefold())
        if order == "Most downloaded":
            found.sort(key=lambda m: -m.downloads)
        elif order != "Name":
            found.sort(key=lambda m: m.updated or datetime.date.min, reverse=True)
        return found


def load(text):
    """None when it is no list. A mod without a proper id or name is left out, the others stay."""
    try:
        root = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(root, dict) or root.get("format") != 1 or not isinstance(root.get("mods"), list):
        return None
    mods, seen = [], set()
    for m in root["mods"]:
        if not isinstance(m, dict):
            continue
        id_, name = line(m, "id", 80), line(m, "name", 60)
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", id_) or not name or id_.lower() in seen:
            continue
        seen.add(id_.lower())
        try:
            day = datetime.date.fromisoformat(line(m, "updated", 10))
        except ValueError:
            day = None
        kind = line(m, "category", 30).lower()
        pictures = m["pictures"] if isinstance(m.get("pictures"), list) else []
        mods.append(Mod(id_, name, line(m, "author", 60), next((c for c in CATEGORIES if c.lower() == kind), OTHER), line(m, "version", 30), line(m, "short", 140), words(m, "about", 4000),
                        [p for p in pictures if good_picture(p)][:8], number(m, "size"), number(m, "downloads"), day, m.get("code") is True, line(m, "file", 400), line(m, "sha256", 64).lower(), number(m, "likes"), m.get("ai") is True))
    return Market(root["featured"] if isinstance(root.get("featured"), list) else [], mods)


def size_text(n):
    return "" if n <= 0 else "%d KB" % max(1, n // 1000) if n < 10 ** 6 else "%.1f MB" % (n / 1e6) if n < 10 ** 7 else "%.0f MB" % (n / 1e6)


def downloads_text(n):
    return "1 download" if n == 1 else "{:,} downloads".format(n)


# ---------------------------------------------------------------- what somebody fills in to upload a mod
@dataclasses.dataclass
class Offer:
    file: str = ""
    name: str = ""
    short: str = ""
    about: str = ""
    category: str = ""
    pictures: list = dataclasses.field(default_factory=list)
    ai: bool = False


def picture_kind(file):
    try:
        with open(file, "rb") as f:
            start = f.read(8)
            if os.fstat(f.fileno()).st_size > LARGEST_PICTURE:
                return None
    except OSError:
        return None
    return "png" if start == b"\x89PNG\r\n\x1a\n" else "jpg" if start[:3] == b"\xff\xd8\xff" and len(start) == 8 else None


def picture_size(data):
    """(width, height) out of a PNG's or JPG's first bytes, without opening it; None when it is neither."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    at = 2
    while data[:3] == b"\xff\xd8\xff" and at + 9 < len(data) and data[at] == 0xFF:
        mark = data[at + 1]
        if mark in range(0xC0, 0xD0) and mark not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
        at += 1 if mark == 0xFF else 2 + int.from_bytes(data[at + 2:at + 4], "big")
    return None


def check(offer):
    """What the mod file says, or a Problem in words for its maker."""
    if not offer.file:
        raise core.Problem("Choose the mod file first.")
    if not offer.file.lower().endswith(".ltdlmod"):
        raise core.Problem("Choose the .ltdlmod file itself, not a zip around it.")
    try:
        if os.path.getsize(offer.file) > LARGEST_UPLOAD:
            raise core.Problem("The mod is bigger than 50 MB. That is the most the marketplace can take.")
    except OSError as e:
        raise core.Problem("The mod file cannot be read: %s" % e.strerror)
    info = core.read_mod_file(offer.file)
    for bad, why in ((not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", info["id"]), "The mod's id in mod.json has characters that do not work here."),
                     (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._]{0,29}", info["version"]), "The mod's version may only have letters, numbers and dots, like 1.0.2."),
                     (not 0 < len(offer.name.strip()) <= 60, "Give the mod a name (up to 60 letters)."),
                     (not 0 < len(offer.short.strip()) <= 140, "Say in a short sentence what it does (up to 140 letters)."),
                     (len(offer.about) > 4000, "The description is too long (up to 4000 letters)."),
                     (offer.category not in CATEGORIES, "Choose a category."),
                     (not 0 < len(offer.pictures) <= 8, "Add at least one picture, and eight at most.")):
        if bad:
            raise core.Problem(why)
    for p in offer.pictures:
        if not picture_kind(p):
            raise core.Problem("%s is not a PNG or JPG picture, or is bigger than 8 MB." % Path(p).name)
    return info


# ---------------------------------------------------------------- the web
class NoMoving(urllib.request.HTTPRedirectHandler):
    """The sign-in goes to our server only, never on to where it points."""
    def redirect_request(self, *_):
        return None


def clean(text):
    return "".join(c for c in text if c.isprintable()).strip()[:300]


def text_of(of, key):
    return of[key] if isinstance(of, dict) and isinstance(of.get(key), str) else ""


def url64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Server:
    def __init__(self, site, folder):
        self.site, self.folder = site, Path(folder)
        self.cache, self.login_file = self.folder / "list", self.folder / "login.json"
        trust = ssl.create_default_context()
        if core.MAC and os.path.isfile("/etc/ssl/cert.pem"):
            trust.load_verify_locations("/etc/ssl/cert.pem")      # (the Python beside the launcher may not know where macOS keeps them)
        self.web = urllib.request.build_opener(urllib.request.HTTPSHandler(context=trust))
        self.desk = urllib.request.build_opener(urllib.request.HTTPSHandler(context=trust), NoMoving())
        self.renewing = threading.Lock()
        self.login = self.read_login()
        self.clear_downloads()

    # ---- the list, pictures, downloads (GitHub)
    def get(self, address, largest, seconds):
        with self.web.open(urllib.request.Request(address, headers={"User-Agent": "LTDLauncher"}), timeout=seconds) as a:
            data = a.read(largest + 1)
        if len(data) > largest:
            raise OSError("The answer is too big.")
        return data

    def keep(self, file, data, mode=0o644):
        """Written beside it and moved over it: never half a file."""
        file.parent.mkdir(parents=True, exist_ok=True)
        part = file.with_name(file.name + "." + uuid.uuid4().hex + ".part")
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as f:
            f.write(data)
        os.replace(part, file)

    def read_list(self):
        """The newest list, or the one from last time when there is no internet."""
        try:
            data = self.get(self.site.list + "catalogue.json", LARGEST_LIST, 20)
            if load(data):
                self.keep(self.cache / "catalogue.json", data)
        except (OSError, http.client.HTTPException, ValueError):
            pass
        try:
            found = load((self.cache / "catalogue.json").read_bytes())
        except OSError:
            return None
        if found:
            self.clear_pictures(found)
        return found

    def clear_pictures(self, found):
        """Pictures no mod in the list has any more."""
        wanted, folder = {self.cache / p for m in found.mods for p in m.pictures}, self.cache / "pictures"
        if folder.is_symlink():
            return
        for here, _, names in os.walk(folder):
            for n in names:
                if Path(here) / n not in wanted:
                    try:
                        os.unlink(Path(here) / n)
                    except OSError:
                        pass

    def picture(self, name):
        """The bytes of a picture of the list, fetched once; None without it."""
        if not good_picture(name):
            return None
        file = self.cache / name
        try:
            if not file.is_file():
                self.keep(file, self.get(self.site.list + name, LARGEST_PICTURE, 40))
            return file.read_bytes() if not file.is_symlink() and file.stat().st_size <= LARGEST_PICTURE else None
        except (OSError, http.client.HTTPException, ValueError):
            return None

    def clear_downloads(self):
        for f in self.folder.glob("got-*.ltdlmod"):
            try:
                f.unlink()
            except OSError:
                pass

    def download(self, mod, progress=lambda part: None):
        """Downloads a mod and checks that it is exactly the one in the list. Gone again at the next download, or the next start."""
        if len(self.site.files) < 2 or not mod.file.startswith(self.site.files) or ".." in mod.file or not re.fullmatch("[0-9a-f]{64}", mod.sha256) or not 0 < mod.size <= LARGEST_MOD:
            raise core.Problem("This mod cannot be downloaded from here.")
        self.clear_downloads()
        into = self.folder / ("got-%s.ltdlmod" % uuid.uuid4().hex)
        good = False
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            got, sha = 0, hashlib.sha256()
            with self.web.open(urllib.request.Request(mod.file, headers={"User-Agent": "LTDLauncher"}), timeout=30) as a, open(into, "wb") as f:
                while got <= mod.size:
                    some = a.read(1 << 16)
                    if not some:
                        break
                    got += len(some)
                    sha.update(some)
                    f.write(some)
                    progress(min(1, got / mod.size))
            good = got == mod.size and sha.hexdigest() == mod.sha256
            if not good:
                raise core.Problem("The downloaded file is not the one in the list, so it was thrown away. Try again later.")
            return into
        except urllib.error.HTTPError as e:
            raise core.Problem("The download did not work (%d). Try again later." % e.code)
        except (OSError, http.client.HTTPException, ValueError):
            raise core.Problem("The download broke off. Check your internet and try again.")
        finally:
            if not good:
                into.unlink(missing_ok=True)

    # ---- signing in (the browser does it; no password comes here)
    def sign_in(self, browse, stop, provider="discord", seconds=300):
        """Opens the sign-in page with browse(address) and waits until the browser comes back to this PC. stop: a threading.Event."""
        if not self.site.accounts:
            raise core.Problem("Signing in is not open yet.")
        secret, back = url64(secrets.token_bytes(48)), "/signed-in/" + url64(secrets.token_bytes(18))
        doors, port = self.listen()
        try:
            browse(self.site.server + "/auth/v1/authorize?" + urllib.parse.urlencode({"provider": provider, "redirect_to": "http://localhost:%d%s" % (port, back),
                                                                                       "code_challenge": url64(hashlib.sha256(secret.encode()).digest()), "code_challenge_method": "s256"}))
            code = self.come_back(doors, back, stop, time.monotonic() + seconds)
            self.keep_login(self.to_login(self.ask("POST", "/auth/v1/token?grant_type=pkce", {"auth_code": code, "code_verifier": secret}, signed_in=False)))
        finally:
            for d in doors:
                d.close()

    @staticmethod
    def listen():
        for port in PORTS:
            doors = []
            try:
                for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):      # "localhost" can be either; other PCs cannot reach them
                    try:
                        d = socket.socket(family, socket.SOCK_STREAM)
                    except OSError:
                        continue                                # no IPv6 here
                    doors.append(d)
                    d.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    try:
                        d.bind((host, port))
                    except OSError as e:
                        if family == socket.AF_INET6 and e.errno != 98 and e.errno != 48:           # (not "in use": IPv6 is switched off)
                            doors.pop().close()
                            continue
                        raise
                    d.listen(8)
                return doors, port
            except OSError:
                for d in doors:
                    d.close()
        raise core.Problem("Signing in needs a free port on this %s, and another program uses them all. Restart it and try again." % core.MACHINE)

    @staticmethod
    def come_back(doors, back, stop, until):
        while True:
            if stop.is_set():
                raise Stopped()
            if time.monotonic() > until:
                raise core.Problem("Nobody signed in within five minutes. Try again.")
            for door in select.select(doors, [], [], 0.3)[0]:
                visitor = None
                try:
                    visitor = door.accept()[0]
                    visitor.settimeout(5)
                    head = b""
                    while b"\r\n\r\n" not in head and len(head) < 32768:    # the whole head: a browser that is answered too early shows an error page
                        some = visitor.recv(4096)
                        if not some:
                            break
                        head += some
                    parts = head.split(b"\r\n")[0].decode("ascii", "replace").split(" ")
                    path, _, query = parts[1].partition("?") if len(parts) == 3 and parts[0] == "GET" else ("", "", "")
                    ours = path == back
                    values = dict(urllib.parse.parse_qsl(query)) if ours else {}
                    code = values.get("code", "")
                    good = 0 < len(code) < 500
                    say = "Not here." if not ours else "You are signed in. You can close this page and go back to LTDLauncher." if good else "Signing in did not work. Close this page and try again in LTDLauncher."
                    page = ("<!doctype html><meta charset=utf-8><title>LTDLauncher</title><body style=\"font:20px 'Arial Rounded MT Bold',sans-serif;background:#FFF3CE;color:#082840;"
                            "display:grid;place-items:center;height:90vh;text-align:center\"><p>%s</p>" % say).encode()
                    visitor.sendall(("HTTP/1.1 %s\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %d\r\nReferrer-Policy: no-referrer\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
                                     % ("200 OK" if ours else "404 Not Found", len(page))).encode() + page)
                except OSError:
                    continue                                    # somebody who hung up
                finally:
                    if visitor:
                        visitor.close()
                if good:
                    return code
                if ours:
                    why = clean(values.get("error_description", ""))
                    raise core.Problem("Signing in did not work" + (": " + why if why else ". Try again."))

    def sign_out(self):
        if self.login:
            try:
                self.ask("POST", "/auth/v1/logout?scope=local", None)
            except core.Problem:
                pass
        self.forget()

    @staticmethod
    def to_login(a):
        user = a.get("user") if isinstance(a, dict) else None
        try:
            uuid.UUID(text_of(user, "id"))
        except ValueError:
            raise core.Problem(ODD)
        if not text_of(a, "access_token") or not text_of(a, "refresh_token"):
            raise core.Problem(ODD)
        about = user.get("user_metadata")
        claims = about.get("custom_claims") if isinstance(about, dict) else None
        name = next(n for n in (clean(text_of(claims, "global_name")), clean(text_of(about, "full_name")), clean(text_of(about, "name")), "Somebody") if n)
        seconds = a.get("expires_in")
        seconds = seconds if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else 3600
        return {"access": a["access_token"], "refresh": a["refresh_token"], "until": time.time() + min(max(seconds, 60), 7 * 86400), "id": user["id"], "name": name}

    def read_login(self):
        try:
            a = json.loads(self.login_file.read_text(encoding="utf-8")) if self.site.accounts else None
            return a if isinstance(a, dict) and all(isinstance(a.get(k), str) for k in ("access", "refresh", "id", "name")) and isinstance(a.get("until"), (int, float)) else None
        except (OSError, ValueError):
            return None

    def keep_login(self, login):
        self.login = login
        try:
            self.keep(self.login_file, json.dumps(login).encode(), 0o600)       # only this user can read it
        except OSError:
            pass                                                # signed in until the launcher closes

    def forget(self):
        self.login = None
        try:
            self.login_file.unlink(missing_ok=True)
        except OSError:
            pass

    def ticket(self):
        """The sign-in lasts an hour and is renewed by itself. Only one renewal at a time: each one works once."""
        with self.renewing:
            if not self.login:
                raise SignedOut("Sign in first.")
            if self.login["until"] < time.time() + 60:
                try:
                    self.keep_login(self.to_login(self.ask("POST", "/auth/v1/token?grant_type=refresh_token", {"refresh_token": self.login["refresh"]}, signed_in=False)))
                except SignedOut:
                    self.forget()
                    raise SignedOut("You were signed out. Sign in again.")
            return self.login["access"]

    # ---- talking to the server
    def ask(self, method, path, body, signed_in=True):
        data = self.send(method, path, None if body is None else json.dumps(body).encode(), "application/json", signed_in)
        try:
            return json.loads(data) if data else None
        except ValueError:
            raise core.Problem(ODD)

    def send(self, method, path, body, kind, signed_in=True, largest=4 << 20, seconds=30):
        if not self.site.accounts:
            raise core.Problem("The marketplace has no accounts yet.")
        heads = {"apikey": self.site.key, "User-Agent": "LTDLauncher"}
        if signed_in:
            heads["Authorization"] = "Bearer " + self.ticket()
        if body is not None:
            heads["Content-Type"] = kind
        try:
            with self.desk.open(urllib.request.Request(self.site.server + path, data=body, headers=heads, method=method), timeout=seconds) as a:
                data = a.read(largest + 1)
            if len(data) > largest:
                raise OSError("The answer is too big.")
            return data
        except urllib.error.HTTPError as e:
            try:
                answer = e.read(1 << 16)
            except (OSError, http.client.HTTPException):
                answer = b""
            out = e.code == 401 or path.startswith("/auth/") and e.code in (400, 403)
            raise (SignedOut if out else core.Problem)(self.why(answer, e.code))
        except (OSError, http.client.HTTPException, ValueError):
            raise core.Problem("The marketplace cannot be reached. Check your internet and try again.")

    @staticmethod
    def why(answer, code):
        try:
            a = json.loads(answer)
            said = next((clean(w) for w in (text_of(a, "message"), text_of(a, "msg"), text_of(a, "error_description")) if clean(w)), "")
        except ValueError:
            said = ""
        if "row-level security" in said:
            return "The marketplace said no. You may have five mods waiting already, or this account may not upload."
        return said or "The marketplace said no (%d). Try again later." % code

    # ---- uploads
    def upload(self, offer, progress=lambda text: None):
        info = check(offer)
        self.ticket()
        place, sent = "%s/%s/" % (self.login["id"], uuid.uuid4()), []

        def put(name, data, kind):
            self.send("POST", "/storage/v1/object/waiting/" + name, data, kind, largest=1 << 20, seconds=120)
            sent.append(name)
        try:
            progress("Sending the mod...")
            mod = Path(offer.file).read_bytes()
            put(place + "mod.ltdlmod", mod, "application/octet-stream")
            for n, p in enumerate(offer.pictures, 1):
                progress("Sending picture %d of %d..." % (n, len(offer.pictures)))
                kind = picture_kind(p)
                if not kind:
                    raise core.Problem("%s cannot be read any more." % Path(p).name)
                put("%sp%d.%s" % (place, n, kind), Path(p).read_bytes(), "image/png" if kind == "png" else "image/jpeg")
            self.ask("POST", "/rest/v1/uploads", {"mod_id": info["id"], "version": info["version"], "name": offer.name.strip(), "short": " ".join(offer.short.split("\n")).strip(), "about": offer.about.strip(),
                                                   "category": offer.category, "code": info["code"], "ai": bool(offer.ai), "size": len(mod), "sha256": hashlib.sha256(mod).hexdigest(), "file": sent[0], "pictures": sent[1:]})
        except (core.Problem, OSError) as e:
            if sent:                                            # nothing half sent stays behind
                try:
                    self.remove_files(sent)
                except core.Problem:
                    pass
            if isinstance(e, OSError):
                raise core.Problem("A file could not be read: %s" % e.strerror)
            raise

    def remove_files(self, names):
        self.ask("DELETE", "/storage/v1/object/waiting", {"prefixes": list(names)})

    def my_uploads(self):
        self.ticket()
        return self.uploads(self.ask("GET", "/rest/v1/uploads?owner=eq.%s&order=created_at.desc&limit=100&select=*" % self.login["id"], None))

    def take_back(self, u):
        """An upload that is waiting or was turned down."""
        self.ask("DELETE", "/rest/v1/uploads?id=eq." + urllib.parse.quote(u["id"]), None)
        files = [f for f in [*u["pictures"], u["file"]] if "/" in f]
        if files:
            try:
                self.remove_files(files)
            except core.Problem:
                pass

    @staticmethod
    def uploads(found):
        out = []
        for x in found if isinstance(found, list) else []:
            if isinstance(x, dict) and re.fullmatch(r"[0-9a-fA-F-]{36}", text_of(x, "id")):
                u = {k: text_of(x, k) for k in ("id", "mod_id", "name", "version", "short", "about", "category", "sha256", "file", "status", "note")}
                pictures = x["pictures"] if isinstance(x.get("pictures"), list) else []
                out.append(dict(u, code=x.get("code") is True, ai=x.get("ai") is True, size=number(x, "size"), pictures=[p for p in pictures if isinstance(p, str) and p], author=text_of(x.get("profiles"), "name")))
        return out

    # ---- likes and reports
    def my_likes(self):
        self.ticket()
        got = self.ask("GET", "/rest/v1/likes?user_id=eq.%s&select=mod_id" % self.login["id"], None)
        return {text_of(x, "mod_id").lower() for x in got if text_of(x, "mod_id")} if isinstance(got, list) else set()

    def like(self, mod, on):
        self.ticket()
        if on:
            self.ask("POST", "/rest/v1/likes", {"mod_id": mod})
        else:
            self.ask("DELETE", "/rest/v1/likes?user_id=eq.%s&mod_id=eq.%s" % (self.login["id"], urllib.parse.quote(mod, safe="")), None)

    def report(self, mod, reason):
        self.ask("POST", "/rest/v1/reports", {"mod_id": mod, "reason": reason.strip()})

    # ---- for admins: the server itself checks that it is one
    def is_admin(self):
        return self.ask("POST", "/rest/v1/rpc/is_admin", {}) is True

    def waiting(self):
        return self.uploads(self.ask("GET", "/rest/v1/uploads?status=eq.waiting&order=created_at&limit=100&select=*,profiles(name)", None))

    def decide(self, u, yes, said):
        self.ask("POST", "/rest/v1/rpc/decide", {"upload": u["id"], "yes": yes, "words": said.strip()})

    def waiting_file(self, name):
        """A file out of the waiting room: the maker's own, or any for an admin."""
        return self.send("GET", "/storage/v1/object/authenticated/waiting/" + urllib.parse.quote(name), None, "", largest=LARGEST_UPLOAD, seconds=120)
