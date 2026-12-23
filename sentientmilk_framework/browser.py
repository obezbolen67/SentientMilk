"""Her browser: the user's own Chrome, through SentientMilk's extension (extension.py), driven over the DevTools
protocol, for the web as a person uses it: sites see the user, signed in as they are, on their connection.

When it is not connected (Chrome is not running, or the extension has not reached the brain yet), her call opens
it with the extension's page, which connects it, as the panel's Connect does, and goes on once it connected.
Runtime is never enabled but for a moment to read the console (the page's world is left alone: the brain reads
pages in an isolated world of its own, browser_page.js, and each frame of another site in one of its own), the
pointer moves before clicks and typing goes key by key; a call that changes the page returns once it has loaded
and stopped changing.

Each chat (and each agent or task) has tabs of its own there, t1, t2..., each in a window of its own (behind what
the user is using) so that every page renders as the one in front; the user's own tabs are never hers. Tabs outlive
the connection: one still open is taken up again, else it opens again at its address. When a site needs the user
(a sign-in, a check that she is human), the step ``show`` puts her tab in front of them and she goes on there once
they are done. See docs/architecture.md, 6.7.
"""

import base64
import contextlib
import io
import itertools
import json
import logging
import math
import os
import queue
import re
import shutil
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import desktops, sight, transport
from .exceptions import BrainError
from .toolkits import ToolError, ToolResult

logger = logging.getLogger(__name__)

PAGE_JS = Path(__file__).with_name("browser_page.js").read_text(encoding="utf-8")
WORLD = "sentientmilk"
WINDOW = (1280, 900)  # each tab's window (the extension makes them so), in device-independent pixels
AUTO_ATTACH = {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True, "filter": [{"type": "iframe"}]}
FRAME = re.compile(r"^( *)⟦frame (\d+)⟧$", re.M)  # where a frame of another site goes in a view
FRAME_GONE = "That frame is not on the page any more: view the page again."
SAVES = {".pdf": "a PDF", ".png": "a picture", ".jpg": "a picture", ".jpeg": "a picture", ".webp": "a picture",
         ".html": "its HTML", ".htm": "its HTML", ".mhtml": "a web archive"}
SETTLE, QUIET, GRACE = 10.0, 0.35, 0.15  # s: at most, no change for, at least, after an act
BLANK = 8.0  # s a page that shows nothing yet is waited for: an app draws itself once its scripts ran
LONG_REQUEST = 3.0  # s: a request open longer is a stream or a poll, not the page loading
LONG_LOAD = 30.0  # s: a load that never says it stopped is not waited for again
BUSY_TYPES = {"Document", "XHR", "Fetch", "Script"}  # requests that change the page when they come back
CONNECT_WAIT = 30.0  # s her call waits for the user's Chrome to connect once it was opened (a cold start)
READ_CHARS = 20_000
TAB_IDS = 10_000  # ids each tab of a conversation has before it could reach the next tab's
STEPS = ("click", "fill", "type", "key", "hover", "scroll", "drag", "upload", "wait", "open", "back", "forward",
         "reload", "dialog", "auth", "save", "close", "show")
ASKS = ("(This page asks for a password. If the user gave you one, or told you to make an account, go on with that. If not, "
        "what you were asked for is behind it, and your next step is show, then your reply: ask them to sign in there, or "
        "whether you may make an account of your own. The site's other addresses, its source and its requests are no way "
        "in: leave them.)")
KEPT = ("(This page asks for a password, and your device keeps a login for this site: {kept}. Fill it in with the steps "
        "{{\"action\": \"fill\", \"target\": ..., \"login\": \"<its name>\", \"part\": \"username\"}} and the same with part "
        "\"password\".)")
SCRIPT = 60.0  # s a script of hers may run
WHOLE_TAB = ("close", "show")  # steps for a tab, not for what is in it
SIGN_IN = {"auth.username": "username", "auth.password": "password"}  # browser_secrets' targets in a sign-in box
GLANCE = 4  # page pixels a pixel of a glance (the small grey picture an act compares) stands for, each way
SHADE = 32  # grey levels a glance's pixel moves by to count as changed
SPECK = 10  # changed pixels of a glance a change has at least: a caret's blink has fewer
REGIONS = 6  # changes of the picture an act's reply names, the biggest first
UNTIL = 20.0  # s a wait for a part to change waits at most, when not told
NOT_LINKED = ("The user's Chrome did not connect to you: SentientMilk opened it, but its extension did not answer in "
              f"{CONNECT_WAIT:.0f} s (it may not be added to that Chrome yet, or it holds another code). Tell the user: "
              "SentientMilk's Tools > Her browser > Your Chrome says how.")
NOT_ADDED = ("The user's Chrome has SentientMilk's extension in none of its profiles (or turned off), so nothing was "
             "opened, and trying again will not help. Tell the user: SentientMilk's Tools > Her browser > Your Chrome "
             "says how to add it to the profile they use.")
UNPLUGGED = ("The user disconnected their Chrome from you (Disconnect in SentientMilk's extension): your tabs there "
             "stay open, but you cannot use it until they connect it again. Ask them.")
LINK_LOST = ("The user's Chrome let go of you (it closed, or SentientMilk restarted): your tabs there are taken up "
             "again, or opened again at their addresses, now that it is connected again.")
CANCELED = ("The user pressed Cancel on their Chrome's bar, which stopped you there: this tab stays open, and your next "
            "call takes it up again. Ask them before you go on if they meant you to stop.")
SHOWN = ("Your tab {urls} is in front of the user in their Chrome, and still yours. Tell them what to do there (sign "
         "in, the check, the payment) and to tell you when they are done; then go on with your browser tools as "
         "before, with what they did (a sign-in stays).")
HANDED = ("Chrome's sign-in box in {name} is the user's to answer (you gave it to them with show): Chrome does "
          "nothing else in that tab until they signed in or cancelled it. Ask them when they are done, then go on.")
LEAD_ONLY = ("Only the lead can put a tab in front of the user: say in your report what the user should do there "
             "(sign in at ...), or ask the lead with ask_lead.")
GONE = ("The user's Chrome let go of you under the call (it closed, or SentientMilk's extension stopped): your next "
        "browser call opens it again, with your tabs.")
CLOSED = "was closed (by the page, or by the user in their Chrome)"
LEAD_ASKS = ("Only the lead puts a panel in front of the user: say in your report what the user should type or check "
             "(and where), or ask the lead with ask_lead.")
# What pays (or orders to pay): her browser presses it only for an order the user approved (artifacts.py, review)
PAYS = re.compile(r"\b(pay( now| securely| with| \d)?|buy( it)? now|place( your)? order|complete (your )?(purchase|order|"
                  r"payment)|confirm (and pay|payment|purchase|(the |your )?order)|submit (order|payment)|order and pay|"
                  r"checkout and pay|kup teraz|kupuj[eę]|zap[lł]a[cć]|płac[eę]|zamawiam|z[lł][oó][zż] zam[oó]wienie|"
                  r"potwierd[zź] (i zap[lł]a[cć]|zakup|zam[oó]wienie|p[lł]atno[sś][cć])|zahlungspflichtig|jetzt kaufen|"
                  r"bezahlen|payer|acheter)\b", re.I)
PAYING = ("{what} pays: you press it only for an order the user approved in this turn, on its page. Show them the "
          "order first with browser_review (its lines, charges and total, as this page says them); once they approve, "
          "press it.")
UNAPPROVED = ("{what} pays, but this page does not show the order the user approved (it changed, or it is another "
              "page): show them the order on this page with browser_review again.")
HOLDS = ("not while this page holds what you are not to see ({names}): a {what} could show it. Go on with "
         "browser_view (text), or once the page moved on.")
SECRET_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
SCRUBBED = 6  # letters and digits a typed value has at least to be searched for in replies (shorter ones match too much)
MODIFIERS ={"alt": 1, "ctrl": 2, "control": 2, "meta": 4, "cmd": 4, "win": 4, "shift": 8}
# key name -> (key, code, Windows virtual key, text)
KEYS = {"enter": ("Enter", "Enter", 13, "\r"), "return": ("Enter", "Enter", 13, "\r"), "tab": ("Tab", "Tab", 9, ""),
        "escape": ("Escape", "Escape", 27, ""), "esc": ("Escape", "Escape", 27, ""),
        "backspace": ("Backspace", "Backspace", 8, ""), "delete": ("Delete", "Delete", 46, ""),
        "space": (" ", "Space", 32, " "), "up": ("ArrowUp", "ArrowUp", 38, ""),
        "down": ("ArrowDown", "ArrowDown", 40, ""), "left": ("ArrowLeft", "ArrowLeft", 37, ""),
        "right": ("ArrowRight", "ArrowRight", 39, ""), "home": ("Home", "Home", 36, ""), "end": ("End", "End", 35, ""),
        "pageup": ("PageUp", "PageUp", 33, ""), "pagedown": ("PageDown", "PageDown", 34, ""),
        "insert": ("Insert", "Insert", 45, ""), **{f"f{n}": (f"F{n}", f"F{n}", 111 + n, "") for n in range(1, 13)}}
KEYS.update({f"arrow{name}": KEYS[name] for name in ("up", "down", "left", "right")})


class BrowserGone(Exception):
    """The browser ended (closed, crashed) under a call."""


class CdpError(Exception):
    pass


class NoAnswer(ToolError):
    """Chrome did not answer a command in its time."""


def find_browser(configured: str = "") -> Optional[str]:
    """Chrome, else Edge: the one set in the panel, or where their installers put them."""
    if configured:
        return configured if Path(configured).is_file() else shutil.which(configured)
    if os.name == "nt":
        roots = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for relative in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            for root in roots:
                if root and (Path(root) / relative).is_file():
                    return str(Path(root) / relative)
    elif sys.platform == "darwin":
        for app in ("Google Chrome", "Microsoft Edge", "Chromium"):
            path = Path(f"/Applications/{app}.app/Contents/MacOS/{app}")
            if path.is_file():
                return str(path)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def profiles_with_extension(command: str) -> Optional[List[str]]:
    """The profiles (their folders) of the user's Chrome or Edge that have the extension on, the last used first: a
    link opens in the last used one, which may not have it. None when that cannot be told."""
    # shortcut: Windows' folders only, elsewhere the last used profile opens as before; add theirs when asked for
    place = {"chrome.exe": r"Google\Chrome\User Data", "msedge.exe": r"Microsoft\Edge\User Data"}.get(
        Path(command).name.lower()) if os.name == "nt" else None
    if not place:
        return None
    from .extension import EXTENSION_ID

    root = Path(os.environ.get("LOCALAPPDATA", "")) / place
    try:
        known = json.loads((root / "Local State").read_text(encoding="utf-8"))["profile"]
        profiles = known["info_cache"]
        having = []
        for name in profiles:
            for file in ("Secure Preferences", "Preferences"):
                if (root / name / file).is_file():
                    entry = json.loads((root / name / file).read_text(encoding="utf-8")).get(
                        "extensions", {}).get("settings", {}).get(EXTENSION_ID)
                    if entry and not entry.get("disable_reasons") and entry.get("state") != 0:
                        having.append(name)
                        break
        return sorted(having, key=lambda name: (name != known.get("last_used"), -profiles[name].get("active_time", 0)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:  # Chrome's own files: their shape may change
        logger.warning("Cannot tell which Chrome profile has the extension: %s", exc)
        return None


def version_of(command: str) -> str:
    """Chrome's and Edge's version on Windows, from the folder beside the program (nothing started)."""
    try:
        folders = [p.name for p in Path(command).parent.iterdir() if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", p.name)]
    except OSError:
        return ""
    return max(folders, key=lambda name: tuple(map(int, name.split("."))), default="")


def site_of(url: str) -> str:
    """The host a call acts on, as rules name it (example.com, localhost)."""
    url = str(url or "").strip()
    if url and not re.match(r"[a-z][a-z0-9+.-]*:", url, re.I):
        url = "https://" + url
    try:
        return urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""


def origin_of(url: str) -> str:
    parts = urllib.parse.urlsplit(url or "")
    return f"{parts.scheme}://{parts.netloc}".lower() if parts.scheme and parts.netloc else ""


def pays(label: str) -> bool:
    return bool(label) and bool(PAYS.search(label))


def _plain(text: str):
    """Letters and digits of ``text`` (lower case), with where each is in it: a typed value is found however a page
    spaced it (4111 1111 ...)."""
    kept = [(char.lower(), index) for index, char in enumerate(text) if char.isalnum()]
    return "".join(char for char, _ in kept), [index for _, index in kept]


ORDER_LINE = ("name", "size", "quantity", "price", "total")  # a line's parts, as the page shows them
ORDER_ONE = ("total", "slot", "address", "shortfall")  # the order's own


def _order_parts(order) -> List[tuple]:
    """(where in the order, the id it is read from) for every part the order names, each checked to be an id: the
    numbers come from the page, never from her."""
    if not isinstance(order, dict):
        raise ToolError("The order is lines, charges, total, slot and address: ids from the latest view.")
    lines = order.get("lines")
    if not isinstance(lines, list) or not lines:
        raise ToolError("lines is empty: one per item of the order, each with at least name and total (their ids).")
    wanted = []
    for index, line in enumerate(lines):
        if not isinstance(line, dict) or not line.get("name") or not line.get("total"):
            raise ToolError(f"Line {index + 1} needs name and total: the ids the page shows them in.")
        wanted += [(f"lines.{index}.{key}", line[key]) for key in ORDER_LINE if line.get(key)]
    charges = order.get("charges") or []
    if not isinstance(charges, list):
        raise ToolError("charges is a list: [{\"label\": \"Delivery\", \"amount\": \"e50\"}].")
    for index, charge in enumerate(charges):
        if not isinstance(charge, dict) or not charge.get("amount") or not str(charge.get("label") or "").strip():
            raise ToolError(f"Charge {index + 1} needs label (your word for it: Delivery) and amount (its id).")
        wanted.append((f"charges.{index}.amount", charge["amount"]))
    if not order.get("total"):
        raise ToolError("total is the id of the order's total, as the page shows it.")
    wanted += [(key, order[key]) for key in ORDER_ONE if order.get(key)]
    for key, target in wanted:
        if not re.fullmatch(r"e?\d+", str(target).strip(), re.I):
            raise ToolError(f"{key.replace('.', ' ')}: {target!r} is not an id. Each part is an id from the latest "
                            "view (e31): the page says it, not you.")
    return [(key, str(target).strip()) for key, target in wanted]


class Mark:
    """A value the user typed, as replies are searched for it once it is typed (a page may show it again elsewhere:
    a card's picture). Only a keyed hash is kept, never the value: windows of a reply as long as it are hashed alike."""

    def __init__(self, value: str):
        import hashlib
        import hmac

        self._hmac, self._sha = hmac, hashlib.sha256
        self.key = os.urandom(16)
        plain, _ = _plain(value)
        self.length, self.digest = len(plain), self._hash(plain)

    def _hash(self, text: str) -> bytes:
        return self._hmac.new(self.key, text.encode("utf-8"), self._sha).digest()

    def scrub(self, text: str, name: str) -> str:
        plain, where = _plain(text)
        spans = []
        start = 0
        while start + self.length <= len(plain):
            if self._hash(plain[start:start + self.length]) == self.digest:
                spans.append((where[start], where[start + self.length - 1] + 1))
                start += self.length
            else:
                start += 1
        for begin, end in reversed(spans):
            text = text[:begin] + f"[the user's {name}]" + text[end:]
        return text


def _key(app: str, session: str) -> str:
    return f"{app}/{session}"


def _host(box: dict) -> str:
    """Who asks for a sign-in, as the user knows it: www.example.com, with its port when it is not the usual one."""
    return box["host"] + (f":{box['port']}" if box["port"] and box["port"] not in (80, 443) else "")


def _box_key(box: dict) -> tuple:
    """Which sign-in box: who asks (a site or a proxy) and for which realm."""
    return box["host"], box["port"], box["realm"], box["proxy"]


def _id(target) -> str:
    """An id as the page knows it: "e5" -> "5"."""
    return str(target or "").strip().lower().lstrip("e")


def _find(text: str, words: str) -> str:
    """The lines of a view with ``words``, and the lines they are in (by indentation)."""
    lines, words, keep = text.splitlines(), words.lower(), set()
    depth = lambda line: (len(line) - len(line.lstrip(" "))) // 2  # noqa: E731
    for index, line in enumerate(lines):
        if words not in line.lower():
            continue
        keep.add(index)
        level = depth(line)
        for up in range(index - 1, -1, -1):
            if level <= 0:
                break
            if depth(lines[up]) < level:
                keep.add(up)
                level = depth(lines[up])
    return "\n".join(line for index, line in enumerate(lines) if index in keep)


def _remote(value: dict) -> str:
    """A value the console was given, as words."""
    kind = value.get("type")
    if kind == "string":
        return value.get("value", "")
    if kind in ("number", "boolean", "bigint"):
        return str(value.get("unserializableValue") or value.get("value", value.get("description", "")))
    if kind == "undefined" or value.get("subtype") == "null":
        return kind if kind == "undefined" else "null"
    preview = value.get("preview")
    if preview and preview.get("properties") is not None:
        inner = [(p.get("name"), p.get("value", p.get("type", ""))) for p in preview["properties"]]
        more = ", …" if preview.get("overflow") else ""
        if preview.get("subtype") == "array":
            return "[" + ", ".join(str(v) for _, v in inner) + more + "]"
        return "{" + ", ".join(f"{k}: {v}" for k, v in inner) + more + "}"
    return value.get("description") or kind or ""


class Frame:
    """A frame of another site in a tab's page: a target of its own (Chrome runs it in another process), read in
    a world of the brain's own like the page."""

    def __init__(self, session: str, target: str, parent: str, key: int):
        self.session, self.target, self.parent, self.key = session, target, parent, key  # parent: a session
        self.context = None
        self.marked = None  # the parent world's context in which its iframe element carries ``key``


class Wire:
    """The DevTools protocol over a WebSocket: calls from any thread; events go to ``on_event`` on the reading
    thread, which must never wait for a call."""

    def __init__(self, url: Optional[str], on_event, socket=None):
        """Over ``socket`` (the extension's connection to the brain), or to a browser's own ``url`` (tests)."""
        if socket is None:
            from websockets.sync.client import connect

            # entered as a context manager does (websockets 17 warns of a bare connect); closed by close()
            from .extension import WIRE_LOG

            socket = connect(url, max_size=None, open_timeout=10, ping_interval=None, logger=WIRE_LOG).__enter__()
        self.socket = socket
        self.on_event = on_event
        self.closed = threading.Event()
        self._send = threading.Lock()
        self._ids = itertools.count(1)
        self._waiting: Dict[int, list] = {}
        threading.Thread(target=self._read, name="browser-wire", daemon=True).start()

    def _read(self) -> None:
        try:
            for raw in self.socket:
                message = json.loads(raw)
                if "id" in message:
                    slot = self._waiting.pop(message["id"], None)
                    if slot:
                        slot[1] = message
                        slot[0].set()
                    continue
                try:
                    self.on_event(message.get("sessionId"), message.get("method", ""), message.get("params") or {})
                except Exception:
                    logger.exception("Browser event %s", message.get("method"))
        except Exception:
            pass
        finally:
            self.closed.set()
            for slot in list(self._waiting.values()):
                slot[0].set()

    def call(self, method: str, params: Optional[dict] = None, session: Optional[str] = None,
             timeout: float = 30.0, until: Optional[Callable[[], bool]] = None) -> Optional[dict]:
        """The result; None when ``until`` came true first (a dialog of the page holds the call)."""
        if self.closed.is_set():
            raise BrowserGone()
        number, slot = next(self._ids), [threading.Event(), None]
        self._waiting[number] = slot
        message = {"id": number, "method": method, "params": params or {}, **({"sessionId": session} if session else {})}
        try:
            with self._send:
                self.socket.send(json.dumps(message))
        except Exception as exc:
            self._waiting.pop(number, None)
            raise BrowserGone() from exc
        deadline = time.monotonic() + timeout
        while not slot[0].wait(0.05 if until else timeout):
            if until and until():
                return None  # its answer comes when the dialog closes, and is dropped
            if time.monotonic() > deadline:
                self._waiting.pop(number, None)
                raise NoAnswer(f"The browser did not answer in {timeout:.0f} s ({method}).")
        if slot[1] is None:
            raise BrowserGone()
        if "error" in slot[1]:
            raise CdpError(slot[1]["error"].get("message", "the browser refused"))
        return slot[1].get("result") or {}

    def close(self) -> None:
        try:
            self.socket.close()
        except Exception:
            pass


class Tab:
    """One of a conversation's pages in the user's Chrome, t1, t2...; it keeps its address while Chrome is away."""

    def __init__(self, owner: str, name: str, url: str = "about:blank", title: str = ""):
        self.owner, self.name, self.url, self.title = owner, name, url, title
        self.lock = threading.RLock()
        self.folder: Optional[Path] = None  # where its downloads go: the conversation's working folder
        # ids given out on its pages so far: a new page goes on from here, so old ids never hit; each tab of a
        # conversation counts from its own ten thousand (t2 from e10001), so an id seen in another tab misses too
        self.next_id = (int(name[1:]) - 1) * TAB_IDS if name[1:].isdigit() else 0
        self.closing = False  # closed by her (or the conversation went): not a page closing itself
        self.restore: Optional[str] = None  # the address it opens again at
        self.news: List[str] = []  # what happened that its next reply tells
        # what the user typed for her here, as its replies are searched for it (a page after may echo it)
        self.marks: Dict[str, Mark] = {}
        self._reset()

    def _reset(self) -> None:
        """No live page (yet, or Chrome let go)."""
        self.target = self.session = self.window = None
        self.wire: Optional[Wire] = None  # the extension's connection
        self.context = None  # the brain's isolated world on the page now
        self.document = 0  # the main frame's navigations
        self.loading, self.loading_since, self.crashed = False, 0.0, False
        self.ended = False  # the page closed itself (window.close)
        self.requests: Dict[str, float] = {}
        self.frames: set = set()
        self.dialog: Optional[dict] = None
        # Chrome's own sign-in boxes (HTTP auth) waiting: one for each site or proxy and realm, with its requests
        self.auth: List[dict] = []
        self.asked = None  # the page (document) whose password field she was told about
        self.signed: set = set()  # requests answered with a username and password: asked again, they were refused
        self.handed = False  # its sign-in boxes are the user's (show), until her next call there
        self.paying: Optional[int] = None  # the document where she pressed an approved pay (its dialog may pay)
        self.chooser = threading.Event()
        self.chooser_node: Optional[int] = None
        self.drag: Optional[dict] = None
        self.seeing = False  # the debug view "see what she sees" is drawn over the page
        self.labels: Dict[str, str] = {}  # id -> what it is ('button "Sign in"'), for approvals and replies
        self.seen: Optional[tuple] = None  # (document, lines) of the latest view: a reply says what changed
        self.pointer = (WINDOW[0] / 2, WINDOW[1] / 3)
        self.remote: Dict[str, Frame] = {}  # session -> a frame of another site on the page
        self.where: Dict[str, Frame] = {}  # id -> the frame of another site it is in (others: the page's own)
        self.network: List[dict] = []  # the page's requests since it loaded
        self._request_at: Dict[str, int] = {}
        self.console: Optional[list] = None  # console messages while they are read
        self.mime = ""  # what the page is (application/pdf for a PDF)
        self.typed: tuple = (None, set())  # (document, names): what the user typed for her into the page

    def holds(self) -> set:
        """The names of what the user typed for her that the page in it now holds."""
        document, names = self.typed
        return names if document == self.document else set()

    def scrub(self, text: str) -> str:
        for name, mark in self.marks.items():
            if text:
                text = mark.scrub(text, name)
        return text

    def held(self) -> bool:
        """A call to the page will not be answered now: a dialog or a sign-in box holds it, or the page closed
        itself."""
        return self.dialog is not None or bool(self.auth) or self.ended

    def event(self, method: str, params: dict) -> None:
        """On the reading thread: what the page did."""
        if method in ("Page.frameStartedLoading", "Page.frameRequestedNavigation", "Page.frameStartedNavigating"):
            if params.get("frameId") == self.target:
                self.loading, self.loading_since = True, time.monotonic()
        elif method == "Page.frameStoppedLoading" and params.get("frameId") == self.target:
            self.loading = False
        elif method == "Page.frameNavigated":
            frame = params["frame"]
            self.frames.add(frame["id"])
            if not frame.get("parentId"):
                self.context, self.url = None, frame.get("url", self.url)
                self.document += 1
                self.requests.clear()
        elif method == "Page.frameAttached":
            self.frames.add(params["frameId"])
        elif method == "Network.requestWillBeSent":
            request, number = params.get("request") or {}, params.get("requestId")
            if params.get("type") in BUSY_TYPES:
                self.requests[number] = time.monotonic()
            redirect = params.get("redirectResponse")
            if params.get("type") == "Document" and params.get("frameId") == self.target and not redirect:
                self.network, self._request_at, self.mime = [], {}, ""  # a new page: its own requests
            if redirect and number in self._request_at:
                self.network[self._request_at[number]]["status"] = redirect.get("status")
            self._request_at[number] = len(self.network)
            self.network.append({"method": request.get("method", "GET"), "url": request.get("url", ""),
                                 "type": params.get("type", "Other")})
        elif method == "Network.responseReceived":
            response = params.get("response") or {}
            if params.get("requestId") in self._request_at:
                self.network[self._request_at[params["requestId"]]].update(status=response.get("status"),
                                                                            mime=response.get("mimeType", ""))
            if params.get("type") == "Document" and params.get("frameId") == self.target:
                self.mime = response.get("mimeType", "")
        elif method in ("Network.loadingFinished", "Network.loadingFailed"):
            self.requests.pop(params.get("requestId"), None)
            if method == "Network.loadingFailed" and params.get("requestId") in self._request_at:
                self.network[self._request_at[params["requestId"]]]["error"] = (
                    "cancelled" if params.get("canceled") else params.get("blockedReason") or params.get("errorText"))
        elif method in ("Runtime.consoleAPICalled", "Runtime.exceptionThrown"):
            if self.console is not None:
                self.console.append((method, params))
        elif method == "Page.javascriptDialogClosed":
            self.dialog = None
        elif method == "Extension.authRequired":  # Chrome's sign-in box, held by the extension for her
            number = params.get("requestId")
            box = {"host": str(params.get("host") or ""), "port": params.get("port") or 0,
                   "realm": str(params.get("realm") or ""), "proxy": bool(params.get("proxy"))}
            refused = number in self.signed
            self.signed.discard(number)
            found = next((b for b in self.auth if all(b[key] == value for key, value in box.items())), None)
            if found is None:
                found = {**box, "url": str(params.get("url") or ""), "scheme": str(params.get("scheme") or ""),
                         "ids": [], "refused": False}
                self.auth.append(found)
            found["ids"].append(number)
            found["refused"] = found["refused"] or refused
        elif method == "Extension.authEnded":  # its request went (the page moved on)
            number = params.get("requestId")
            self.signed.discard(number)
            for box in list(self.auth):
                if number in box["ids"]:
                    box["ids"].remove(number)
                    if not box["ids"]:
                        self.auth.remove(box)
        elif method == "Page.fileChooserOpened":
            self.chooser_node = params.get("backendNodeId")
            self.chooser.set()
        elif method == "Input.dragIntercepted":
            self.drag = params.get("data")
        elif method == "Inspector.targetCrashed":
            self.crashed = True


class Browser:
    def __init__(self, brain):
        self.brain = brain
        self.folder = brain.home / "browser"
        self._lock = threading.RLock()
        self._reaching = threading.Lock()  # one call at a time opens the user's Chrome
        self.link: Optional[Wire] = None  # the user's Chrome, through the extension (extension.py)
        from .extension import Bridge

        self.bridge = Bridge(self, brain.config.values()["browser_extension_port"])
        self.owners: Dict[str, dict] = {}  # "app/session" -> {"next", "current", "tabs": {name: Tab}}
        self._by_target: Dict[str, Tab] = {}
        self._by_session: Dict[str, Tab] = {}
        self._frame_sessions: Dict[str, Tab] = {}  # a frame of another site's session -> its tab
        self._frame_keys = itertools.count(1)
        self._downloads: Dict[str, dict] = {}
        self._events: "queue.Queue" = queue.Queue()  # Chrome's own events, handled off the reading thread
        self._load()

    # ============== What there is ==============

    def command(self) -> Optional[str]:
        """The user's Chrome, to open when it is not running."""
        return find_browser(self.brain.config.values()["browser_command"])

    def status(self) -> dict:
        command = self.command() or ""
        with self._lock:
            tabs = sum(len(owner["tabs"]) for owner in self.owners.values())
        return {"command": command, "version": version_of(command) if command else "",
                "chrome": {**self.bridge.status(), "connected": self.link is not None, "tabs": tabs}}

    def _load(self) -> None:
        try:
            saved = json.loads((self.folder / "tabs.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for key, owner in saved.items():
            tabs = {}
            for name, tab in owner.get("tabs", {}).items():
                tabs[name] = Tab(key, name, tab.get("url") or "about:blank", tab.get("title", ""))
                tabs[name].restore = tab.get("url") if tab.get("url") not in (None, "", "about:blank") else None
                tabs[name].target = tab.get("target")  # it may still be open in the user's Chrome
            self.owners[key] = {"next": owner.get("next", len(tabs)), "current": owner.get("current"), "tabs": tabs}

    def _save(self) -> None:
        data = {key: {"next": owner["next"], "current": owner["current"],
                      "tabs": {name: {"url": tab.restore or tab.url, "title": tab.title, "target": tab.target}
                               for name, tab in owner["tabs"].items()}}
                for key, owner in self.owners.items() if owner["tabs"]}
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = self.folder / "tabs.json.tmp"
            temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self.folder / "tabs.json")
        except OSError as exc:
            logger.warning("Could not keep the browser's tabs: %s", exc)

    # ============== The user's Chrome ==============

    def start(self) -> None:
        """The brain starts: the user's Chrome can connect through the extension from now on."""
        threading.Thread(target=self._handle_events, name="browser-events", daemon=True).start()
        self.bridge.start()

    def close(self) -> None:
        """The brain stops: the extension lets go of her tabs in the user's Chrome (they stay open there)."""
        with self._lock:
            if self.link:
                self.link.close()
        self.bridge.close()

    def _let_go(self) -> None:
        """Her tabs have no page now: at the next call each is taken up again where it is still open in the user's
        Chrome, else opened again at its address."""
        for owner in self.owners.values():
            for tab in owner["tabs"].values():
                tab.restore = tab.restore or (tab.url if tab.session and tab.url != "about:blank" else None)
                target = tab.target
                tab._reset()
                tab.target = target
        for table in (self._by_target, self._by_session, self._frame_sessions, self._downloads):
            table.clear()

    def linked(self, wire: Wire) -> None:
        """The user's Chrome connected through the extension (a newer connection takes over: the bridge closes
        the old one)."""
        with self._lock:
            old, self.link = self.link, wire
            if old:
                self._let_go()

    def unlinked(self, wire: Wire, disconnected: bool = False) -> None:
        """``disconnected``: the user pressed Disconnect in the extension, which she hears when she tries."""
        with self._lock:
            if self.link is not wire:
                return
            self.link = None
            self._let_go()
            for owner in self.owners.values():
                for tab in owner["tabs"].values():
                    if not disconnected:
                        tab.news.append(LINK_LOST)

    def _not_linked(self) -> ToolError:
        return ToolError(UNPLUGGED if self.bridge.disconnected else NOT_LINKED)

    def connect_chrome(self, wait: float = 15.0) -> dict:
        """The panel's Connect, and her call when Chrome is not connected: the extension's page in the user's
        Chrome, given the code (a Chrome that was not running starts with it, blocked while the extension loads,
        and the extension picks it up; the page closes itself once connected). The status once that Chrome
        connected, or ``wait`` s went by; ``chrome.took``: whether it did."""
        if not self.bridge.code():
            raise BrainError("no_bridge", f"The extension cannot connect: {self.bridge.error}", http_status=409)
        command = self.command()
        if not command:
            raise BrainError("no_browser", "There is no Chrome or Edge on this computer", http_status=409)
        before, asked = self.link, time.monotonic()
        profile = [f"--profile-directory={name}" for name in (profiles_with_extension(command) or [])[:1]]
        desktops.start([command, *profile, self.bridge.connect_url()])  # on the user's screen: it is theirs
        # it connected, or the Chrome already connected says its page opened
        took = lambda: self.link not in (None, before) or self.bridge.confirmed > asked  # noqa: E731
        while not took() and time.monotonic() < asked + wait:
            time.sleep(0.2)
        status = self.status()
        status["chrome"]["took"] = took()
        return status

    def _reach(self) -> None:
        """The user's Chrome connected, opened for it when it is not (outside the lock: connecting takes it). Never
        after the user pressed Disconnect: that is theirs to undo."""
        with self._reaching:
            if self.link:
                return
            if self.bridge.disconnected:
                raise ToolError(UNPLUGGED)
            if profiles_with_extension(self.command() or "") == []:
                raise ToolError(NOT_ADDED)
            try:
                self.connect_chrome(CONNECT_WAIT)
            except BrainError as exc:
                raise ToolError(f"You cannot use the user's Chrome: {exc.message}.")
            if not self.link:
                raise ToolError(NOT_LINKED)

    # ============== Events ==============

    def _event(self, session: Optional[str], method: str, params: dict) -> None:
        """On the extension's reading thread: a page's events at once, Chrome's own to the events thread."""
        if not session:
            if method == "Target.detachedFromTarget" and params.get("reason") != "target_closed":
                method = "Extension.canceled"  # let go of, and still open there
            if method in ("Target.targetDestroyed", "Target.detachedFromTarget"):  # at once: a call may wait on it
                ended = self._by_target.get(params.get("targetId") or "") or self._by_session.get(
                    params.get("sessionId") or "")
                if ended and not ended.closing:
                    ended.ended = True
            self._events.put((method, params))
            return
        tab = self._by_session.get(session) or self._frame_sessions.get(session)
        if tab is None:
            return
        if method == "Target.attachedToTarget":  # a frame of another site, in a process of its own
            info = params.get("targetInfo") or {}
            if info.get("type") == "iframe":
                frame = Frame(params["sessionId"], info["targetId"], session, next(self._frame_keys))
                tab.remote[frame.session] = frame
                self._frame_sessions[frame.session] = tab
                self._events.put(("frame", {"session": frame.session}))  # its own frames of other sites too
        elif method == "Target.detachedFromTarget":
            tab.remote.pop(params.get("sessionId"), None)
            self._frame_sessions.pop(params.get("sessionId"), None)
        elif session != tab.session:
            return
        elif method == "Page.javascriptDialogOpening":
            kind, message = params.get("type", "alert"), params.get("message", "")
            if kind in ("alert", "beforeunload"):  # nothing to decide: closed, and told
                tab.news.append(f"The page showed a message: \"{message}\" (closed)." if kind == "alert" else
                                "The page asked to stay as it had changes unsaved: it was left.")
                self._events.put(("answer", {"session": session}))
            else:
                tab.dialog = {"type": kind, "message": message, "default": params.get("defaultPrompt", "")}
        else:
            tab.event(method, params)

    def _handle_events(self) -> None:
        while not self.brain.stopping.is_set():
            try:
                method, params = self._events.get(timeout=1)
            except queue.Empty:
                continue
            try:
                with self._lock:
                    self._browser_event(method, params)
            except (BrowserGone, CdpError, ToolError):
                pass
            except Exception:
                logger.exception("Browser event %s", method)

    def _browser_event(self, method: str, params: dict) -> None:
        wire = self.link
        if wire is None:
            return
        if method == "answer":
            self._quietly(wire.call, "Page.handleJavaScriptDialog", {"accept": True}, params["session"], 5)
        elif method == "frame":
            self._quietly(wire.call, "Target.setAutoAttach", AUTO_ATTACH, params["session"], 5)
        elif method == "Extension.canceled":  # Cancel on the user's Chrome's bar: her tabs there stay open
            tab = self._by_session.pop(params.get("sessionId") or "", None)
            if tab:
                for session in tab.remote:
                    self._frame_sessions.pop(session, None)
                target = tab.target
                tab._reset()
                tab.target = target
                if params.get("reason") == "canceled_by_user":
                    tab.news.append(CANCELED)
        elif method == "Target.targetCreated":
            info = params["targetInfo"]
            opener = self._by_target.get(info.get("openerId") or "")
            if info.get("type") == "page" and opener and info["targetId"] not in self._by_target:
                self._adopt(opener, info["targetId"])
        elif method == "Target.targetInfoChanged":
            info = params["targetInfo"]
            tab = self._by_target.get(info["targetId"])
            if tab and (tab.url, tab.title) != (info.get("url") or tab.url, info.get("title") or ""):
                tab.url, tab.title = info.get("url") or tab.url, info.get("title") or ""
                self._save()
        elif method == "Target.targetDestroyed":
            tab = self._by_target.get(params["targetId"])
            if tab is not None:
                self._closed_itself(tab)
        elif method == "Browser.downloadWillBegin":
            tab = next((t for t in self._by_target.values()
                        if params.get("frameId") == t.target or params.get("frameId") in t.frames), None)
            name = Path(params.get("suggestedFilename") or "download").name or "download"
            self._downloads[params["guid"]] = {"tab": tab, "name": name, "done": False}
            if tab:
                tab.news.append(f"A download of {name} began.")
        elif method == "Browser.downloadProgress":
            download = self._downloads.get(params["guid"])
            if download and params.get("state") in ("completed", "canceled"):
                download["done"] = True
                # it went where the user's downloads go: it is moved from there
                self._downloaded(params["guid"], params["state"], params.get("filePath") or "")

    def _closed_itself(self, tab: Tab) -> None:
        """The page closed itself (a sign-in window that is done): it is no tab of hers any more (under the lock;
        once, from the event or from the call that saw it)."""
        self._by_target.pop(tab.target, None)
        self._by_session.pop(tab.session, None)
        owner = self.owners.get(tab.owner)
        if owner and owner["tabs"].get(tab.name) is tab and not tab.closing:
            del owner["tabs"][tab.name]
            if owner["current"] == tab.name:
                owner["current"] = next(reversed(owner["tabs"]), None)
            for other in owner["tabs"].values():
                other.news.append(f"Tab {tab.name} ({tab.title or tab.url}) {CLOSED}.")
            self._save()

    @staticmethod
    def _quietly(work, *args) -> None:
        try:
            work(*args)
        except Exception:
            pass

    def _downloaded(self, guid: str, state: str, path: str) -> None:
        """A finished download of hers goes from where the user's Chrome put it to the conversation's working
        folder, under its own name (what is left of a cancelled one is Chrome's)."""
        download = self._downloads.pop(guid, {})
        tab = download.get("tab")
        if not tab:
            return
        name = download["name"]
        if state != "completed":
            tab.news.append(f"The download of {name} was cancelled.")
            return
        if not tab.folder or not path:
            tab.news.append(f"Downloaded {name}" + (f" to {path}." if path else "."))
            return
        target, number = tab.folder / name, 1
        while target.exists():
            target = tab.folder / f"{Path(name).stem} ({number}){Path(name).suffix}"
            number += 1
        try:
            tab.folder.mkdir(parents=True, exist_ok=True)
            shutil.move(path, target)
        except OSError as exc:
            tab.news.append(f"{name} downloaded to {path} but could not be put in {tab.folder}: {exc}")
            return
        tab.news.append(f"Downloaded {name} to {target}.")

    def _adopt(self, opener: Tab, target: str) -> None:
        """A page the opener opened (a link to a new tab, a sign-in window): the conversation's next tab."""
        owner = self.owners.get(opener.owner)
        if owner is None:
            return
        tab = self._new_tab(opener.owner)
        try:
            self._attach(tab, target)
        except (CdpError, BrowserGone, ToolError):
            del owner["tabs"][tab.name]
            return
        owner["current"] = tab.name
        tab.folder = opener.folder
        opener.news.append(f"It opened a new tab, {tab.name}: the tab your next calls go to.")
        self._save()

    # ============== Tabs ==============

    def _owner(self, key: str) -> dict:
        return self.owners.setdefault(key, {"next": 0, "current": None, "tabs": {}})

    def _new_tab(self, key: str) -> Tab:
        owner = self._owner(key)
        owner["next"] += 1
        tab = Tab(key, f"t{owner['next']}")
        owner["tabs"][tab.name] = tab
        return tab

    def _attach(self, tab: Tab, target: str) -> None:
        """Her hold on a tab of the user's Chrome; its window is the user's to move and size."""
        wire = self.link
        if wire is None:
            raise self._not_linked()
        session = wire.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        tab.target, tab.session, tab.wire = target, session, wire
        self._by_target[target], self._by_session[session] = tab, tab
        wire.call("Page.enable", session=session)
        wire.call("Network.enable", session=session)
        wire.call("Emulation.setFocusEmulationEnabled", {"enabled": True}, session)  # each page is the one in front
        wire.call("Target.setAutoAttach", AUTO_ATTACH, session)  # its frames of other sites
        tab.window = wire.call("Browser.getWindowForTarget", {"targetId": target})["windowId"]

    def _live(self, tab: Tab) -> None:
        """A page for the tab (under the lock); its address comes back in ``using``, outside the lock."""
        if tab.session and tab.target in self._by_target and not tab.crashed:
            return
        wire = self.link
        if wire is None:
            raise self._not_linked()
        if tab.target and not tab.session and not tab.crashed:  # still open there: taken up again
            target = tab.target
            tab._reset()
            try:
                self._attach(tab, target)
                tab.restore = None
                return
            except (CdpError, ToolError):  # it was closed meanwhile: a new one at its address
                self._by_target.pop(target, None)
                tab._reset()
                tab.restore = tab.restore or (tab.url if tab.url != "about:blank" else None)
        if tab.target:  # a page that crashed: a new one in its place
            self._by_target.pop(tab.target, None)
            self._by_session.pop(tab.session, None)
            for session in tab.remote:
                self._frame_sessions.pop(session, None)
            self._quietly(wire.call, "Target.closeTarget", {"targetId": tab.target})
            tab.restore = tab.restore or (tab.url if tab.url != "about:blank" else None)
        tab._reset()
        # a tab in her one window, which stays behind what the user is using: it never takes their keys
        target = wire.call("Target.createTarget", {"url": "about:blank", "background": True})["targetId"]
        self._attach(tab, target)

    def _front(self, tab: Tab) -> None:
        """The tab she acts in or pictures is the one in front in her window: one behind gets about a frame a
        second, each click or key waits for one, and a picture for many (40 s measured). Reading needs none of this
        (focus emulation keeps it awake). Her window stays behind what the user is using."""
        # shortcut: her call in another of her tabs at the same moment may put it behind again; a lock if agents clash
        self._quietly(tab.wire.call, "Extension.front", {"targetId": tab.target}, None, 10)

    def _shown_window(self, tab: Tab) -> None:
        """A minimized window paints nothing, so a picture of it waits forever: it comes back (behind what the user
        is using), with the tab in front in it. Reading and acting need none of this."""
        if tab.window is None:
            return
        self._front(tab)
        state = tab.wire.call("Browser.getWindowBounds", {"windowId": tab.window})["bounds"].get("windowState")
        if state == "minimized":
            tab.wire.call("Browser.setWindowBounds", {"windowId": tab.window, "bounds": {"windowState": "normal"}})
            time.sleep(0.3)  # until it paints

    @contextlib.contextmanager
    def using(self, ctx, name: str = "", create: bool = False, new: bool = False):
        """The conversation's tab ``name`` (or its current one; ``create``: one if there is none; ``new``: a new
        one), live in the user's Chrome (opened for it if need be) and held for a call."""
        from .toolkits.files import cwd

        key = _key(ctx.app, ctx.session)
        name = self._name(name)
        tab: Optional[Tab] = None
        handed = False
        try:
            with self._lock:  # which tab, before Chrome is opened for it
                owner = self._owner(key)
                tab = None if new else owner["tabs"].get(name or owner["current"] or "")
                if tab is None and not new:
                    if name:
                        raise ToolError(f"There is no tab {name}. {self._tabs_line(key) or 'You have no tabs.'}")
                    if not create:
                        raise ToolError("You have no tab open: open a page with browser_open.")
                if tab is not None and tab.ended:  # it closed itself since her last call
                    self._closed_itself(tab)
                    raise ToolError(f"Tab {tab.name} {CLOSED}. {self._tabs_line(key) or 'You have no tabs.'}")
            self._reach()
            with self._lock:
                owner = self._owner(key)
                if tab is None:
                    tab = self._new_tab(key)
                owner["current"] = tab.name
                tab.folder = cwd(ctx)
                self._live(tab)
                self._save()
            with tab.lock:
                if tab.handed:  # she acts there again: its next sign-in boxes are hers (the user's may be open)
                    handed, tab.handed = True, False
                    self._quietly(tab.wire.call, "Extension.ownAuth", {"targetId": tab.target}, None, 10)
                if tab.restore:
                    url, tab.restore = tab.restore, None
                    self._navigate(tab, url)
                yield tab
        except BrowserGone:
            raise ToolError(GONE)
        except CdpError as exc:
            if handed:  # Chrome takes no command for a page under its own sign-in box
                raise ToolError(HANDED.format(name=tab.name))
            raise ToolError(f"The browser refused: {exc}")

    @staticmethod
    def _name(name: str) -> str:
        name = str(name or "").strip().lower()
        return f"t{name}" if name.isdigit() else name

    @classmethod
    def _meant(cls, steps, tab: str) -> str:
        """The tab an act works in: the one its first step names, when that step is for a whole tab (close t2)."""
        first = steps[0] if isinstance(steps, list) and steps and isinstance(steps[0], dict) else {}
        whole = str(first.get("action", "")).strip().lower() in WHOLE_TAB
        return cls._name(first["target"]) if whole and first.get("target") else tab

    def _tabs_line(self, key: str, besides: Optional[Tab] = None) -> str:
        tabs = [t for t in self._owner(key)["tabs"].values() if t is not besides]
        if not tabs:
            return ""
        return ("Your tabs: " if besides is None else "Your other tabs: ") + "; ".join(
            f"{t.name} {t.title or t.url}" for t in tabs)

    def forget(self, app: str, session: str) -> None:
        """A conversation (or agent) is gone: its tabs close."""
        with self._lock:
            owner = self.owners.pop(_key(app, session), None)
            if not owner:
                return
            self._save()
            for tab in owner["tabs"].values():
                tab.closing = True
                if tab.target and tab.wire:
                    self._quietly(tab.wire.call, "Target.closeTarget", {"targetId": tab.target})

    def seen(self, run: dict, arguments: dict) -> dict:
        """A browser call as the rules and the user see it: the site it acts on, and what each id is."""
        owner = self.owners.get(_key(run["app"], run["session"])) or {"tabs": {}, "current": None}
        tab = owner["tabs"].get(self._name(self._meant(arguments.get("steps"), arguments.get("tab")))
                                or owner["current"] or "")
        if arguments.get("url"):
            site = site_of(arguments.get("url"))
        else:
            site = site_of(tab.restore or tab.url) if tab else ""
        shown = {**arguments, "site": site, "chrome": "user"}  # the user's own Chrome, with their sign-ins
        if isinstance(arguments.get("steps"), list):
            shown["steps"] = [{**step, **({"about": tab.labels[_id(step["target"])]}
                                          if tab and _id(step.get("target")) in tab.labels else {})}
                              if isinstance(step, dict) else step for step in arguments["steps"]]
        return shown

    # ============== Pages ==============

    def _eval(self, tab: Tab, expression: str, timeout: float = 30.0, value: bool = True,
              frame: Optional[Frame] = None):
        """``expression`` in the brain's own world of the page, or of one of its frames of another site
        (installed there first, giving out ids from where the tab's are, so every world's ids differ); None when a
        dialog of the page opened meanwhile."""
        world = frame or tab
        if tab.ended:
            raise ToolError(f"Tab {tab.name} {CLOSED}.")
        if tab.dialog or tab.auth:
            raise ToolError(self._held_line(tab))
        if frame and tab.remote.get(frame.session) is not frame:
            raise ToolError(FRAME_GONE)
        for _ in range(4):
            try:
                if world.context is None:
                    made = tab.wire.call("Page.createIsolatedWorld", {"frameId": world.target, "worldName": WORLD},
                                          world.session)
                    world.context = made["executionContextId"]
                    installed = tab.wire.call("Runtime.evaluate", {
                        "expression": f"({PAGE_JS})({tab.next_id})", "contextId": world.context,
                        "returnByValue": True}, world.session, until=tab.held)
                    if installed is None:
                        if tab.ended:
                            raise ToolError(f"Tab {tab.name} {CLOSED}.")
                        return None
                    tab.next_id = max(tab.next_id, installed.get("result", {}).get("value") or 0)
                reply = tab.wire.call("Runtime.evaluate", {
                    "expression": f"(__milk.sync({tab.next_id}), {expression})", "contextId": world.context,
                    "returnByValue": value, "awaitPromise": True}, world.session, timeout, until=tab.held)
            except CdpError as exc:  # the page changed under the call: its new document gets the world again
                if frame and "session" in str(exc).lower():
                    tab.remote.pop(frame.session, None)
                    raise ToolError(FRAME_GONE)
                if tab.ended or "session" in str(exc).lower():
                    tab.ended = True
                    raise ToolError(f"Tab {tab.name} {CLOSED}.")
                if any(word in str(exc).lower() for word in ("context", "frame", "target")):
                    world.context = None
                    time.sleep(0.1)
                    continue
                raise ToolError(f"The page could not be read: {exc}")
            if reply is None:
                if tab.ended:
                    raise ToolError(f"Tab {tab.name} {CLOSED}.")
                return None
            if "exceptionDetails" in reply:
                details = reply["exceptionDetails"]
                text = (details.get("exception") or {}).get("description") or details.get("text", "")
                if "__milk" in text:  # a new document came between the two calls
                    world.context = None
                    continue
                raise ToolError(f"The page could not be read: {text.splitlines()[0] if text else 'an error'}")
            return reply["result"].get("value") if value else reply["result"]
        raise ToolError("The page kept changing while it was read: try again.")

    def _mark(self, tab: Tab, parent: Optional[Frame] = None) -> None:
        """Each frame of another site in a world gets its key on its iframe element there, so the world's view
        says where the frame's own view goes."""
        world = parent or tab
        for frame in list(tab.remote.values()):
            if frame.parent != world.session:
                continue
            try:
                if world.context is None:
                    self._eval(tab, "0", frame=parent)
                if frame.marked == world.context:
                    continue
                owner = tab.wire.call("DOM.getFrameOwner", {"frameId": frame.target}, world.session, 5)
                node = tab.wire.call("DOM.resolveNode", {"backendNodeId": owner["backendNodeId"],
                                                          "executionContextId": world.context}, world.session, 5)
                handle = node["object"]["objectId"]
                tab.wire.call("Runtime.callFunctionOn", {
                    "objectId": handle, "functionDeclaration": "function(key) { __milk.mark(this, key) }",
                    "arguments": [{"value": frame.key}]}, world.session, 5)
                self._quietly(tab.wire.call, "Runtime.releaseObject", {"objectId": handle}, world.session, 5)
                frame.marked = world.context
            except (CdpError, ToolError, KeyError, TypeError):
                continue  # gone, or not loaded yet: the view says it is not readable

    def _frame_of(self, tab: Tab, key: int) -> Optional[Frame]:
        return next((frame for frame in tab.remote.values() if frame.key == key), None)

    def _in_frames(self, tab: Tab, text: str, kind: str, full: bool, boxes: bool = False) -> str:
        """Each frame of another site's own view (``kind`` view or read) where it goes in ``text``."""
        def each(match):
            indent, frame = match.group(1), self._frame_of(tab, int(match.group(2)))
            try:
                inner = self._frame_text(tab, frame, kind, full, boxes=boxes) if frame else ""
            except ToolError:
                inner = ""
            if not inner.strip():
                return indent + "(nothing readable in it now: a picture shows it)"
            return "\n".join(indent + line for line in inner.splitlines())
        return FRAME.sub(each, text)

    def _frame_text(self, tab: Tab, frame: Frame, kind: str, full: bool, boxes: bool = False) -> str:
        self._mark(tab, frame)
        if kind == "read":
            return self._in_frames(tab, self._eval(tab, "__milk.read()", frame=frame) or "", kind, full)
        options = {"full": full, "boxes": boxes, "origin": self._origin(tab, frame)}
        data = self._eval(tab, f"__milk.view({json.dumps(options)})", frame=frame)
        if not data or data.get("gone"):
            return ""
        self._took(tab, data, frame)
        return self._in_frames(tab, data["text"], kind, full, boxes)

    def _origin(self, tab: Tab, frame: Optional[Frame]) -> List[float]:
        """Where a frame of another site's window is in the tab's, for the boxes its view gives (0, 0: unknown)."""
        try:
            return list(self._offset(tab, frame))
        except ToolError:
            return [0, 0]

    def _took(self, tab: Tab, data: dict, frame: Optional[Frame]) -> None:
        """What a view in a world gave out: ids, and what each is."""
        tab.next_id = max(tab.next_id, data["next"])
        tab.labels.update(data["labels"])
        for number in data["labels"]:
            if frame:
                tab.where[str(number)] = frame
            else:
                tab.where.pop(str(number), None)

    def _world_of(self, tab: Tab, target) -> Optional[Frame]:
        """The frame of another site an id is in (None: the page's own)."""
        frame = tab.where.get(_id(target))
        return frame if frame and tab.remote.get(frame.session) is frame else None

    def _offset(self, tab: Tab, frame: Optional[Frame]):
        """Where a frame of another site's own top left is in the tab's window."""
        x = y = 0.0
        while frame:
            parent = tab.remote.get(frame.parent)  # None: the page's own world
            here = self._eval(tab, f"__milk.offsetOf({frame.key})", frame=parent)
            if not here:
                raise ToolError(FRAME_GONE)
            x, y, frame = x + here[0], y + here[1], parent
        return x, y

    def _quiet_for(self, tab: Tab) -> Optional[float]:
        """Milliseconds since the page (or one of its frames of other sites) last changed."""
        quiet = self._eval(tab, "__milk.changed()", timeout=3)
        for frame in list(tab.remote.values()):
            if quiet is not None and frame.context is not None:
                try:
                    quiet = min(quiet, self._eval(tab, "__milk.changed()", timeout=3, frame=frame) or 0)
                except ToolError:
                    pass
        return quiet

    def _input(self, tab: Tab, method: str, params: dict) -> None:
        """An event as from the user's own mouse or keyboard; a dialog it opens ends the wait for it."""
        if tab.ended:
            return
        try:
            tab.wire.call(method, params, tab.session, until=tab.held)
        except CdpError as exc:
            if "session" not in str(exc).lower():
                raise
            tab.ended = True  # the click closed the page (a sign-in window that is done)

    def _busy(self, tab: Tab) -> bool:
        """The page is loading, downloading, or waiting for a request that changes it when it comes back."""
        now = time.monotonic()
        for request, since in list(tab.requests.items()):
            if now - since > 60:
                tab.requests.pop(request, None)
        downloading = any(d["tab"] is tab and not d["done"] for d in list(self._downloads.values()))
        return (tab.loading and now - tab.loading_since < LONG_LOAD) or downloading or \
            any(now - since < LONG_REQUEST for since in list(tab.requests.values()))

    def _settle(self, tab: Tab, budget: float = SETTLE, after: bool = True) -> bool:
        """Until the page has loaded, stopped changing and shows something (False: still busy after ``budget``
        seconds). ``after`` an act it waits at least QUIET too: what the act started late (a timer, then a request)
        shows by then. A page that shows nothing yet is waited for up to BLANK: an app that draws itself once its
        scripts ran."""
        start = time.monotonic()
        time.sleep(GRACE)
        while True:
            now = time.monotonic()
            if tab.dialog or tab.auth or tab.crashed or tab.ended or not tab.session:
                return True
            if not self._busy(tab) and (not after or now - start >= QUIET):
                try:
                    quiet = self._quiet_for(tab)
                    # busy again: a request it made while it was asked (its event came before the answer)
                    if (quiet is None or quiet / 1000 >= QUIET) and not self._busy(tab) and (
                            now - start >= BLANK or not self._eval(tab, "__milk.blank()", timeout=3)):
                        return True
                except ToolError:
                    pass
            if now - start > budget:
                return False
            time.sleep(0.05)

    def _navigate(self, tab: Tab, url: str) -> str:
        if not re.match(r"[a-z][a-z0-9+.-]*:", url, re.I):
            url = "https://" + url
        tab.loading, tab.loading_since = True, time.monotonic()
        try:
            reply = tab.wire.call("Page.navigate", {"url": url}, tab.session, timeout=60, until=tab.held) or {}
        except CdpError as exc:
            tab.loading = False
            raise ToolError(f"{url} could not be opened: {exc}")
        error = reply.get("errorText")
        if error and error != "net::ERR_ABORTED":  # aborted: it became a download, or the page went on elsewhere
            tab.loading = False
            raise ToolError(f"{url} could not be opened ({error}).")
        return "" if self._settle(tab, 30) else "The page is still loading."

    def _view(self, tab: Tab, find: str = "", part: str = "", texts: bool = False, boxes: bool = False) -> dict:
        """The page as text with ids, its frames of other sites in it (only the lines with ``find``; only the
        part ``part``; ``texts``: every piece of text with an id too, to point at for browser_review; ``boxes``:
        where each thing with an id is in the window)."""
        frame, full = self._world_of(tab, part) if part else None, bool(find or part or texts)
        self._mark(tab, frame)
        options = {"full": full, "part": _id(part), "texts": bool(texts), "boxes": bool(boxes),
                   "origin": self._origin(tab, frame) if frame else [0, 0]}
        data = self._eval(tab, f"__milk.view({json.dumps(options)})", frame=frame)
        if data is None:
            return {"text": "", "labels": {}, "title": tab.title, "url": tab.url, "next": tab.next_id}
        if data.get("gone"):
            raise ToolError(f"{part} is not on the page any more: view it again.")
        self._took(tab, data, frame)
        data["text"] = self._in_frames(tab, data["text"], "view", full, boxes)
        if find:
            data["text"] = _find(data["text"], find)
        if not frame:
            tab.title, tab.url = data["title"], data["url"]
        self._sight(tab, data["text"])
        return data

    def _sight(self, tab: Tab, text: str) -> None:
        """The debug view "see what she sees" (the brain's panel switches it): what she was given drawn over the
        page for the user, its ids and their boxes; out of her pictures (_screenshot)."""
        see = bool(self.brain.config.values().get("browser_see"))
        if not see and not tab.seeing:
            return
        seen = None
        if see:
            ids = sorted({int(n) for n in re.findall(r"\be(\d+)\b", text) if n not in tab.where})
            seen = {"ids": ids}
        self._quietly(self._eval, tab, f"__milk.sight({json.dumps(seen)})")
        tab.seeing = see

    def _screenshot(self, tab: Tab, params: dict, timeout: float = 30.0, until=None) -> Optional[dict]:
        """Page.captureScreenshot, without the debug view drawn over the page: that is the user's, not hers."""
        if tab.seeing:
            self._quietly(self._eval, tab, "__milk.veil(true)")
        try:
            return tab.wire.call("Page.captureScreenshot", params, tab.session, timeout, until=until)
        finally:
            if tab.seeing:
                self._quietly(self._eval, tab, "__milk.veil(false)")

    def _head(self, tab: Tab) -> List[str]:
        lines = [f"{tab.name} · {tab.title or '(no title)'} · {tab.url}"]
        lines += [f"Meanwhile: {news}" for news in tab.news]
        tab.news = []
        if tab.dialog or tab.auth:
            lines.append(self._held_line(tab))
        return lines

    @staticmethod
    def _held_line(tab: Tab) -> str:
        """What holds the page: a dialog of the page, or Chrome's own sign-in box (HTTP auth)."""
        if tab.dialog or not tab.auth:
            dialog = tab.dialog or {}
            return (f"A dialog of the page waits ({dialog.get('type')}): \"{dialog.get('message', '')}\". Answer it "
                    "with the step dialog (accept: true or false; text: a prompt's answer): the page does nothing "
                    "until then.")
        box = tab.auth[0]
        who = f"The proxy {_host(box)}" if box["proxy"] else _host(box)
        realm = f", \"{box['realm']}\"" if box["realm"] else ""
        again = "It refused the username and password it was given. " if box["refused"] else ""
        return (f"{again}{who} asks for a sign-in in Chrome's own box ({box['scheme'] or 'HTTP'} auth{realm}), not on "
                "the page: the page waits until it is answered. Ask the user for them with browser_secrets (targets "
                "auth.username and auth.password), then sign in with the step auth ({\"action\": \"auth\", \"user\": "
                "\"<the username's name>\", \"secret\": \"<the password's name>\"}; text in place of user: a username "
                "you know); {\"action\": \"auth\", \"accept\": false} cancels it (the site gets no sign-in); the step "
                "show gives it to the user, to sign in in Chrome's box themselves.")

    def _whole(self, tab: Tab, data: dict, note: str = "") -> str:
        """The page as a whole, for open and view."""
        tab.seen = (tab.document, data["text"].splitlines())
        if tab.mime == "application/pdf":
            note = (note + " " if note else "") + ("This tab shows a PDF: the step save (text: a name ending .pdf) "
                                                   "keeps the document itself.")
        lines = (self._head(tab) + ([note] if note else []) + [data["text"] or "(The page shows nothing.)"]
                 + self._asks(tab, data))
        other = self._tabs_line(tab.owner, besides=tab)
        return "\n".join(lines + ([other] if other else []))

    def _asks(self, tab: Tab, data: dict) -> List[str]:
        """That a page asks for a password, and whose that is (a login her device keeps for it comes first): once for
        each page, when it first does."""
        if not data.get("asks") or tab.asked == tab.document:
            return []
        tab.asked = tab.document
        kept = [login for login in self.brain.device.logins() if login.on(origin_of(tab.url))]
        if kept:
            return [KEPT.format(kept=", ".join(f"{login.name} ({login.username})" for login in kept))]
        return [ASKS]

    def _changes(self, tab: Tab, document: int, data: dict) -> tuple:
        """What an act changed in the page's words (the page as a whole when it is another page or most of it
        changed), and whether none did."""
        lines = data["text"].splitlines()
        before = tab.seen
        tab.seen = (tab.document, lines)
        same = before and before[0] == document and tab.document == document
        return sight.words_changed(before[1] if same else None, lines, "page")

    # ============== The tools ==============

    def open(self, ctx, url: str = "", new_tab: bool = False) -> str:
        url = str(url or "").strip()
        if not url:
            raise ToolError("url is empty: give the address to open (https://...).")
        with self.using(ctx, create=True, new=new_tab) as tab:
            note = self._navigate(tab, url)
            if tab.dialog or tab.auth:  # the page waits for it: what holds it, and how to answer
                return tab.scrub("\n".join(self._head(tab)))
            return self._whole(tab, self._view(tab), note)

    def view(self, ctx, tab: str = "", find: str = "", part: str = "", picture: bool = False,
             texts: bool = False, boxes: bool = False) -> ToolResult:
        with self.using(ctx, tab) as page:
            if page.dialog or page.auth:
                return ToolResult(page.scrub("\n".join(self._head(page))))
            data = self._view(page, find=find, part=part, texts=texts, boxes=boxes)
            if find or part or texts:
                text = data["text"] or (f"Nothing on the page has {find!r}." if find else "(It shows nothing.)")
                text = "\n".join(self._head(page) + [text])
            else:
                text = self._whole(page, data)
            text = page.scrub(text)
            if not picture:
                return ToolResult(text)
            self._not_holding(page, "picture")
            image, caption = self._picture(page)
            return ToolResult(text + "\n" + caption, images=[image])

    def _size(self, tab: Tab) -> List[int]:
        """The tab's window in page pixels: [width, height]."""
        return self._eval(tab, "[innerWidth, innerHeight]", timeout=5) or list(WINDOW)

    def _picture(self, tab: Tab):
        """A picture of the tab's window in page pixels (a pixel of it is a pixel of the page: a point, a box, what a
        script measures), and its caption."""
        from PIL import Image

        self._shown_window(tab)
        shot = self._screenshot(tab, {"format": "png"})
        width, height = self._size(tab)
        with Image.open(io.BytesIO(base64.b64decode(shot["data"]))) as taken:
            picture = taken.convert("RGB")
        if picture.size != (width, height):  # Chrome draws in the screen's pixels (more, at a scale over 100%)
            picture = picture.resize((width, height), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        picture.save(output, format="PNG")
        image = transport.encode_image("data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii"),
                                       self.brain.config.values()["image_pixels"])
        with Image.open(io.BytesIO(base64.b64decode(image.split(",", 1)[1]))) as sent:
            shown = sent.width
        if shown == width:
            return image, (f"The picture is the tab's window now, {width}x{height} page pixels: a point \"x,y\" in it "
                           "is a step's target, as are the boxes of the view (boxes=true).")
        scale = shown / width
        return image, (f"The picture is the tab's window now, drawn at {scale:.2f} of its {width}x{height} page "
                       f"pixels: a point is in page pixels, its place in the picture divided by {scale:.2f}.")

    def read(self, ctx, tab: str = "", offset: int = 0) -> str:
        with self.using(ctx, tab) as page:
            self._mark(page)
            text = self._in_frames(page, self._eval(page, "__milk.read()") or "", "read", True)
            if not text.strip() and page.mime == "application/pdf":
                text = ("This tab shows a PDF, which is drawn rather than written into the page: the step save (text: "
                        "a name ending .pdf) keeps the document itself.")
            start = max(0, int(offset or 0))
            part = text[start:start + READ_CHARS] or "(Nothing to read here.)"
            if start + READ_CHARS < len(text):
                part += (f"\n\n[Characters {start}-{start + READ_CHARS} of {len(text)}. Go on with "
                         f"offset={start + READ_CHARS}.]")
            return page.scrub("\n".join(self._head(page) + [part]))

    def _not_holding(self, tab: Tab, what: str) -> None:
        """No picture, script or saved copy of a page that holds what the user typed for her: it could show it."""
        held = tab.holds()
        if held:
            raise ToolError(HOLDS.format(names=", ".join(sorted(held)), what=what))

    def script(self, ctx, code: str, tab: str = "") -> str:
        with self.using(ctx, tab) as page:
            self._not_holding(page, "script")
            document = page.document
            def run(expression: str):  # in the page's own world, so it reaches the page's variables
                try:
                    return page.wire.call("Runtime.evaluate", {"expression": expression, "returnByValue": True,
                                                               "awaitPromise": True, "replMode": True,
                                                               "userGesture": True}, page.session, SCRIPT,
                                          until=page.held)
                except NoAnswer:
                    raise ToolError(f"The script still ran after {SCRIPT:.0f} s, so what it gives is lost. To wait for a "
                                    "page, use browser_act's step wait (text: words that will show, or a target).")
                except CdpError as exc:
                    raise ToolError(f"The script could not run: {exc}")

            reply = run(code)
            if reply and "Illegal return statement" in str(reply.get("exceptionDetails") or ""):
                reply = run(f"await (async () => {{\n{code}\n}})()")  # a return at its top: a function's body
            if reply is None:
                return "\n".join(self._head(page))
            if "exceptionDetails" in reply:
                details = reply["exceptionDetails"]
                raise ToolError("The script failed: " + ((details.get("exception") or {}).get("description")
                                                          or details.get("text", "")))
            result = reply["result"]
            value = result.get("value", result.get("description", result.get("type")))
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=1, default=str)
            self._settle(page, 5)
            if page.document != document:
                text += f"\n(The page changed: it is {page.url} now. View it before you act.)"
            return "\n".join(self._head(page)[1:] + [text])

    def log(self, ctx, kind: str = "console", tab: str = "", find: str = "") -> str:
        """The page's console (its messages and errors) or its network requests, since it loaded."""
        kind = str(kind or "console").strip().lower()
        if kind not in ("console", "network"):
            raise ToolError("kind is console (the page's messages and errors) or network (its requests).")
        with self.using(ctx, tab) as page:
            if kind == "network":
                lines = [f"{r['method']} {r.get('error') or r.get('status') or '(waiting)'} {r['type'].lower()} "
                         f"{r['url']}" + (f" ({r['mime']})" if r.get("mime") else "") for r in list(page.network)]
            else:
                # the console keeps what the page said: Runtime tells it all when enabled, for a moment only
                page.console = []
                try:
                    page.wire.call("Runtime.enable", session=page.session, until=page.held)
                    for _, params in list(page.console):  # objects as JSON while they are still there
                        for arg in params.get("args", []):
                            if arg.get("objectId") and arg.get("type") == "object" and \
                                    arg.get("subtype") in (None, "array") and not arg.get("preview"):
                                try:
                                    shown = page.wire.call("Runtime.callFunctionOn", {
                                        "objectId": arg["objectId"], "returnByValue": True, "functionDeclaration":
                                        "function() { try { return JSON.stringify(this); } catch (e) { return "
                                        "String(this); } }"}, page.session, 5)
                                    arg.update(type="string", value=shown["result"].get("value") or "")
                                except (CdpError, ToolError):
                                    pass
                finally:
                    self._quietly(page.wire.call, "Runtime.disable", None, page.session, 5)
                    said, page.console = page.console, None
                lines = [self._console_line(method, params) for method, params in said]
            if find:
                lines = [line for line in lines if find.lower() in line.lower()]
            empty = (f"Nothing with {find!r}." if find else
                     "Nothing in the console since the page loaded." if kind == "console" else
                     "No requests since the page loaded.")
            return page.scrub("\n".join(self._head(page) + (lines or [empty])))

    @staticmethod
    def _console_line(method: str, params: dict) -> str:
        if method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails") or {}
            text = (details.get("exception") or {}).get("description") or details.get("text", "")
            where = f" ({details['url']}:{details.get('lineNumber', 0) + 1})" if details.get("url") else ""
            return f"[uncaught error] {text}{where}"
        kind = params.get("type", "log")
        text = " ".join(_remote(arg) for arg in params.get("args", []))
        frames = (params.get("stackTrace") or {}).get("callFrames") or []
        where = ""
        if kind in ("error", "warning", "assert", "trace") and frames and frames[0].get("url"):
            where = f" ({frames[0]['url']}:{frames[0].get('lineNumber', 0) + 1})"
        return f"[{kind}] {text}{where}"

    def act(self, ctx, steps: list, tab: str = "", picture: bool = False) -> ToolResult:
        if not isinstance(steps, list) or not steps:
            raise ToolError("steps is empty: give the steps to do, e.g. [{\"action\": \"click\", \"target\": \"e5\"}]"
                            + (". A picture alone is browser_view's (picture=true)." if picture else "."))
        notes: List[str] = []
        with self.using(ctx, self._meant(steps, tab)) as page:
            self._front(page)
            if page.seen is None and not (page.dialog or page.auth):  # nothing to compare with yet: what it shows now
                page.seen = (page.document, self._view(page)["text"].splitlines())
            glance = self._glance(page)
            document, site = page.document, site_of(page.url)
            for number, step in enumerate(steps, 1):
                step = step if isinstance(step, dict) else {"action": str(step)}
                action = str(step.get("action", "")).strip().lower()
                target = step.get("target")
                said = f"{number}. {action}" + (f" {target}" if target else "") + \
                    (f" ({page.labels[_id(target)]})" if target and _id(target) in page.labels else "")
                secret = step.get("secret") if action == "fill" else None
                if secret is not None:  # what it typed is never said: only where, and whose name
                    said = f"{number}. fill {target} (secret {str(secret).strip().lower()})"
                if action == "fill" and step.get("login") is not None:
                    said = f"{number}. fill {target} (login {step['login']}, {step.get('part')})"
                if action == "auth":  # nor what it signed in with
                    said = f"{number}. auth"
                rest = f"Steps {number + 1}-{len(steps)} did not run" if number < len(steps) else ""
                try:
                    if action in WHOLE_TAB and target and self._name(target) != page.name:
                        raise ToolError(f"this call works in {page.name}: {action} {target} in a call of its own.")
                    if action == "show":
                        return ToolResult("\n".join(notes + [f"{said}: " + self.show(ctx, page)] +
                                                    ([rest + ": go on once the user is done."] if rest else [])))
                    if action == "close":
                        notes.append(f"{said}: " + self._close_tab(page))
                        return ToolResult("\n".join(notes + ([rest + "."] if rest else []) + self._after_close(page)))
                    note = self._step(ctx, page, action, step, last=number == len(steps))
                except ToolError as exc:
                    notes.append(f"{said}: {exc}")
                    if rest:
                        notes.append(rest + ".")
                    break
                if secret is not None:
                    notes.append(said.replace(". fill ", ". filled ", 1) + (f"; {note}" if note else ""))
                else:
                    notes.append(f"{said}: {note or 'done'}")
                coming = steps[number] if number < len(steps) and isinstance(steps[number], dict) else {}
                if page.dialog and str(coming.get("action", "")).strip().lower() != "dialog":  # unless she answers it
                    if rest:
                        notes.append(rest + ": the dialog waits.")
                    break
                if page.auth and str(coming.get("action", "")).strip().lower() != "auth":
                    if rest:
                        notes.append(rest + ": Chrome's sign-in box waits.")
                    break
                if page.ended:
                    if rest:
                        notes.append(rest + ".")
                    break
                # what was allowed was for the site it started on; a step for the whole tab does nothing to a site
                if rest and site_of(page.url) != site and \
                        str(coming.get("action", "")).strip().lower() not in WHOLE_TAB:
                    notes.append(f"{rest}: the tab went to another site ({site_of(page.url)}), so act again there.")
                    break
            if page.ended:
                with self._lock:
                    self._closed_itself(page)
                return ToolResult("\n".join(notes + [f"Tab {page.name} {CLOSED}."] + self._after_close(page)))
            if page.dialog or page.auth:
                return ToolResult(page.scrub("\n".join(self._head(page) + notes)))
            data = self._view(page)
            words, still = self._changes(page, document, data)
            # what changed that words do not show: a board, a canvas, a video
            painted = self._repainted(page, glance, still, picture) if page.document == document else []
            if still and painted:  # it is not true that nothing changed
                words = words.replace("Nothing changed on the page.", "").strip()
            lines = self._head(page) + notes + ([words] if words else []) + self._asks(page, data) + painted
            images = []
            if picture and page.holds():
                lines.append("(No picture: this page holds what you are not to see, which a picture could show.)")
            elif picture:
                image, caption = self._picture(page)
                lines.append(caption)
                images.append(image)
            return ToolResult(page.scrub("\n".join(lines)), images)

    def _glance(self, tab: Tab):
        """A small grey picture of the tab's window (a pixel of it is GLANCE page pixels each way), to tell where
        the window changed; None when none can be taken (a minimized window paints nothing)."""
        import numpy
        from PIL import Image

        if tab.held():
            return None
        try:
            if tab.window is not None and tab.wire.call("Browser.getWindowBounds", {"windowId": tab.window}, None,
                                                        5)["bounds"].get("windowState") == "minimized":
                return None
            shot = self._screenshot(tab, {"format": "jpeg", "quality": 70}, 10, until=tab.held)
            width, height = self._size(tab)
        except (CdpError, ToolError, KeyError, TypeError):
            return None
        if not shot:
            return None
        with Image.open(io.BytesIO(base64.b64decode(shot["data"]))) as taken:
            small = taken.convert("L").resize((max(1, width // GLANCE), max(1, height // GLANCE)),
                                              Image.Resampling.BOX)
        return numpy.asarray(small, dtype=numpy.int16)

    @staticmethod
    def _regions(before, after) -> List[tuple]:
        """Where the window changed between two glances: (x, y, width, height) in page pixels, the biggest change
        first. Changed pixels are joined in blocks of four glance pixels that touch; specks (a caret) are not
        changes."""
        import numpy

        if before is None or after is None or before.shape != after.shape:
            return []
        changed = numpy.abs(after - before) > SHADE
        height, width = changed.shape
        rows, columns = -(-height // 4), -(-width // 4)
        padded = numpy.zeros((rows * 4, columns * 4), dtype=bool)
        padded[:height, :width] = changed
        counts = padded.reshape(rows, 4, columns, 4).sum(axis=(1, 3))
        seen, found = numpy.zeros(counts.shape, dtype=bool), []
        for row, column in zip(*numpy.nonzero(counts)):
            if seen[row, column]:
                continue
            seen[row, column] = True
            stack, cells, total = [(row, column)], [], 0
            while stack:
                y, x = stack.pop()
                cells.append((y, x))
                total += int(counts[y, x])
                for near_y, near_x in itertools.product((y - 1, y, y + 1), (x - 1, x, x + 1)):
                    if 0 <= near_y < rows and 0 <= near_x < columns and counts[near_y, near_x] and \
                            not seen[near_y, near_x]:
                        seen[near_y, near_x] = True
                        stack.append((near_y, near_x))
            if total >= SPECK:
                block = 4 * GLANCE
                top, left = min(c[0] for c in cells) * block, min(c[1] for c in cells) * block
                bottom = min((max(c[0] for c in cells) + 1) * block, height * GLANCE)
                right = min((max(c[1] for c in cells) + 1) * block, width * GLANCE)
                found.append((total, (left, top, right - left, bottom - top)))
        return [place for _, place in sorted(found, key=lambda item: -item[0])]

    def _repainted(self, tab: Tab, glance, still: bool, pictured: bool) -> List[str]:
        """What an act changed that its words do not show, where and what is there: when no words changed, every
        change of the window's picture; otherwise only what words can never show (a canvas, a video). A drawing's
        change is seen only in a picture: the act that made it can bring one (live, she viewed after each move)."""
        regions = self._regions(glance, self._glance(tab))
        said, drawn = [], False
        for x, y, width, height in regions[:REGIONS]:
            what = self._what_at(tab, x + width / 2, y + height / 2)[0]
            drawn = drawn or what.startswith(("canvas", "video"))
            if still or what.startswith(("canvas", "video")):
                said.append(f"@{round(x + width / 2)},{round(y + height / 2)} {width}x{height} ({what})")
        if not said:
            return []
        more = f"; and {len(regions) - REGIONS} smaller" if len(regions) > REGIONS else ""
        seen = " What is drawn shows in a picture: picture=true on an act brings one with its reply." \
            if drawn and not pictured else ""
        return [("No words changed, but its picture did at " if still else "Its picture changed too at ") +
                "; ".join(said) + more + "." + seen]

    def _after_close(self, closed: Tab) -> List[str]:
        with self._lock:
            owner = self._owner(closed.owner)
            current = owner["tabs"].get(owner["current"] or "")
        return [f"Now in {current.name} · {current.title or current.url}"] if current else ["You have no tab open now."]

    def _close_tab(self, tab: Tab) -> str:
        with self._lock:
            owner = self._owner(tab.owner)
            owner["tabs"].pop(tab.name, None)
            tab.closing = True
            if owner["current"] == tab.name:
                owner["current"] = next(reversed(owner["tabs"]), None)
            self._save()
            if tab.target and tab.wire:
                self._quietly(tab.wire.call, "Target.closeTarget", {"targetId": tab.target})
        return f"{tab.name} closed"

    def show(self, ctx, tab: Tab) -> str:
        """Her tab in front in the user's Chrome, for them to do what is theirs (a sign-in, a check, a payment);
        she goes on there once they are done."""
        if ctx.run["kind"] != "turn":
            raise ToolError(LEAD_ONLY)
        boxes = self._hand_sign_ins(tab)
        self._quietly(tab.wire.call, "Target.activateTarget", {"targetId": tab.target})
        return SHOWN.format(urls=f"{tab.name} ({tab.url})") + (
            f" Chrome's sign-in box for {', '.join(_host(box) for box in boxes)} is theirs to answer there." if boxes
            else "")

    # ============== Chrome's own sign-in boxes (HTTP auth), which the extension holds for her ==============

    def _hand_sign_ins(self, tab: Tab) -> List[dict]:
        """The tab's waiting sign-in boxes to the user (the step show): Chrome shows them as it would, and its
        next ones too until her next call there. Chrome may take no command for the page under its box (her calls
        say whose it is). A box nobody gave the user stays hers, across turns: the tab stays hers. The boxes."""
        boxes, tab.auth = tab.auth, []
        ids = [number for box in boxes for number in box["ids"]]
        if ids and tab.wire:
            self._quietly(tab.wire.call, "Extension.answerAuth", {"requestIds": ids, "theirs": True}, None, 10)
            tab.handed = True
        return boxes

    def _sign_in(self, ctx, tab: Tab, step: dict) -> str:
        """Chrome's sign-in box answered: with the username and password the user typed for her (browser_secrets,
        the targets auth.username and auth.password; a username she knows may be text), or cancelled. Each value
        is checked to be for this box of this tab, and goes once."""
        if not tab.auth:
            raise ToolError("No sign-in box waits in this tab.")
        box = tab.auth[0]
        if step.get("accept", True) in (False, "false", "no", 0):
            tab.auth.remove(box)
            tab.wire.call("Extension.answerAuth", {"requestIds": box["ids"], "cancel": True}, None, 10)
            return f"cancelled: {_host(box)} gets no sign-in"
        names = [str(step.get(key) or "").strip().lower() for key in ("secret", "user")]
        if not names[0] or (not names[1] and step.get("text") is None):
            raise ToolError("auth needs the password the user typed (secret: its name in browser_secrets), and the "
                            "username: user (its name, if they typed it) or text (one you know).")
        taken: list = []  # artifacts.Secret
        try:
            for name, part in zip(names, ("password", "username")):
                if not name:
                    continue
                secret = self.brain.artifacts.take(ctx.app, ctx.session, name)
                taken.append(secret)
                bound = secret.binding
                if bound.get("sign_in") != part:
                    raise ToolError(f"not signed in: {name} is for {bound['label']}, not the {part} of a sign-in box")
                if (tab.owner, tab.name) != (bound["owner"], bound["tab"]):
                    raise ToolError(f"not signed in: {name} is for tab {bound['tab']}")
                if bound["box"] != _box_key(box):
                    raise ToolError(f"not signed in: {name} is for the sign-in box of {bound['site']}, and this one is "
                                    f"{_host(box)}'s")
            password = taken[0].reveal()
            username = taken[1].reveal() if len(taken) > 1 else str(step.get("text"))
            tab.auth.remove(box)  # before the answer: a refusal asks again at once, and is a box of its own
            tab.signed.update(box["ids"])
            tab.wire.call("Extension.answerAuth", {"requestIds": box["ids"], "username": username,
                                                   "password": password}, None, 10)
            for secret in taken:
                value = password if secret is taken[0] else username
                if len(_plain(value)[0]) >= SCRUBBED:
                    tab.marks[secret.name] = Mark(value)  # a page that echoes it shows dots
            del password, username
        except (ToolError, CdpError, BrowserGone) as exc:
            for secret in taken:
                self.brain.artifacts.used(secret, str(exc))
            raise
        for secret in taken:
            self.brain.artifacts.used(secret)  # gone: zeroed
        return f"signed in to {_host(box)} with what the user typed"

    # ============== What the user types for her, and the orders they check (artifacts.py) ==============

    def _paying(self, ctx, tab: Tab, label: str, what: str = "") -> None:
        """What pays is pressed only for the order the user approved in this turn on this tab, while the page still
        shows exactly that order (read again now, as the panel read it)."""
        if not pays(label):
            return
        said = f"{what} {label}".strip() if what else label
        approval = self.brain.artifacts.approved(ctx, tab.name)
        if approval is None:
            raise ToolError(PAYING.format(what=said))
        if not self.brain.artifacts.unchanged(approval, approval.read_on(tab)):
            raise ToolError(UNAPPROVED.format(what=said))
        tab.paying = tab.document  # the dialog this press opens ("Confirm payment of ...?") may be accepted

    def _page_call(self, tab: Tab, frame: Optional[Frame], method: str, *args):
        """__milk.<method>(*args) with the arguments as values, never written into the code sent (a value the user
        typed is in no expression, so in no error either)."""
        world = frame or tab
        self._eval(tab, "0", frame=frame)  # the world is there (made again for a new document)
        try:
            handle = tab.wire.call("Runtime.evaluate", {"expression": "__milk", "contextId": world.context},
                                   world.session, 10)["result"]["objectId"]
            try:
                reply = tab.wire.call("Runtime.callFunctionOn", {
                    "objectId": handle, "functionDeclaration": f"function(...a) {{ return this.{method}(...a); }}",
                    "arguments": [{"value": arg} for arg in args], "returnByValue": True}, world.session, 30,
                    until=tab.held)
            finally:
                self._quietly(tab.wire.call, "Runtime.releaseObject", {"objectId": handle}, world.session, 5)
        except (CdpError, KeyError, TypeError):
            raise ToolError("the page changed under it")
        if reply is None:
            raise ToolError(self._held_line(tab))
        if "exceptionDetails" in reply:  # never its words: they could quote what was passed
            raise ToolError("the page refused it")
        return reply["result"].get("value")

    def ask_secrets(self, ctx, fields, tab: str = "") -> str:
        """The user types what she must not see into a panel; each value is for one field of the page."""
        if ctx.run["kind"] != "turn":
            raise ToolError(LEAD_ASKS)
        if not isinstance(fields, list) or not fields:
            raise ToolError('fields is empty: e.g. [{"name": "card_number", "target": "e14", "purpose": "your card '
                            'number, to pay for the order"}].')
        asked, names = [], set()
        with self.using(ctx, tab) as page:
            for field in fields:
                field = field if isinstance(field, dict) else {}
                name = str(field.get("name") or "").strip().lower()
                if not SECRET_NAME.fullmatch(name) or name in names:
                    raise ToolError(f"{name or 'A field'} needs a name of its own: letters, digits and _ "
                                    "(card_number, password).")
                names.add(name)
                target = str(field.get("target") or "").strip()
                part = SIGN_IN.get(target.lower())
                if part:  # Chrome's sign-in box: bound to it (who asks, the realm), not to a field of the page
                    if not page.auth:
                        raise ToolError(f"{target} is the {part} of Chrome's sign-in box, and none waits in this tab.")
                    box = page.auth[0]
                    label = f"the {part} in Chrome's sign-in box" + (f" (\"{box['realm']}\")" if box["realm"] else "")
                    asked.append({
                        "name": name, "purpose": str(field.get("purpose") or "").strip()[:300], "target": target.lower(),
                        "label": label, "site": _host(box), "frame_site": "",
                        "binding": {"owner": page.owner, "tab": page.name, "sign_in": part, "box": _box_key(box),
                                    "site": _host(box), "label": label}})
                    continue
                place = self._point(page, target)
                if place.get("point") or not place.get("editable"):
                    raise ToolError(f"{target} ({place['label']}) is not a field to type into: name the field.")
                frame = place.get("frame")
                signed = self._eval(page, f"__milk.signature({_id(target)})", frame=frame)
                if not signed:
                    raise ToolError(f"{target} is not on the page any more: view it again.")
                where = origin_of(page.url)
                asked.append({
                    "name": name, "purpose": str(field.get("purpose") or "").strip()[:300],
                    "target": f"e{_id(target)}", "label": place["label"], "site": site_of(page.url),
                    "frame_site": site_of(signed["origin"]) if frame else "",
                    "binding": {"owner": page.owner, "tab": page.name, "document": page.document,
                                "target": _id(target), "frame": frame.session if frame else None, "origin": where,
                                "signature": signed, "label": place["label"]}})
            tab_name, url = page.name, page.url
        return self.brain.artifacts.secrets(ctx, tab_name, url, asked)

    def _fill_secret(self, ctx, tab: Tab, target, name) -> str:
        """What the user typed for ``name``, into the field it was asked for, after checking it is still that field
        on that page: once, then it is gone."""
        name = str(name or "").strip().lower()
        secret = self.brain.artifacts.take(ctx.app, ctx.session, name)
        try:
            bound = secret.binding
            if bound.get("sign_in"):
                raise ToolError(f"not typed: {name} is for Chrome's sign-in box: answer it with the step auth")
            element = _id(target)
            if not element or element != bound["target"]:
                raise ToolError(f"not typed: {name} is for e{bound['target']} ({bound['label']}), not {target}")
            if (tab.owner, tab.name) != (bound["owner"], bound["tab"]):
                raise ToolError(f"not typed: {name} is for tab {bound['tab']}")
            if tab.document != bound["document"] or origin_of(tab.url) != bound["origin"]:
                raise ToolError("not typed: page changed (the tab is on another page now)")
            frame = self._world_of(tab, target)
            if (frame.session if frame else None) != bound["frame"]:
                raise ToolError("not typed: page changed (the field is in another frame)")
            try:
                place = self._point(tab, target)
            except ToolError:
                raise ToolError("not typed: page changed (the field is not there now)")
            if not place.get("editable"):
                raise ToolError("not typed: page changed (it is not a field now)")
            now = self._eval(tab, f"__milk.signature({element})", frame=frame)
            if now != bound["signature"]:
                raise ToolError("not typed: page changed (the field is another one now)")
            value = secret.reveal()
            note = self._type_unseen(tab, frame, element, name, value)
            del value
        except ToolError as exc:
            self.brain.artifacts.used(secret, str(exc))
            raise
        self.brain.artifacts.used(secret)  # gone: zeroed
        return note

    def _type_unseen(self, tab: Tab, frame: Optional[Frame], element: str, name: str, value: str) -> str:
        """``value`` into a field without her seeing it: from then on replies show ``name`` where the page echoes it, and
        no picture, script or copy is made while the page holds it."""
        typed = self._page_call(tab, frame, "fillSecret", element, name, value) or {}
        if typed.get("error"):
            raise ToolError(f"not typed: {typed['error']}")
        if len(_plain(value)[0]) >= SCRUBBED:
            tab.marks[name] = Mark(value)
        tab.typed = (tab.document, tab.holds() | {name})
        return "the page shows it in its own way" if typed.get("reshaped") else ""

    def _fill_login(self, tab: Tab, target, name, part) -> str:
        """A part of a login her device keeps, only into a field that is itself on the login's site, whatever page
        shows it; its password only into a password's field, where the page does not show it."""
        logins = self.brain.device.logins()
        login = next((login for login in logins if login.name == name), None)
        if login is None:
            raise ToolError(f"not typed: your device keeps no login {name!r}. It has: "
                            f"{', '.join(login.name for login in logins) or 'none'}.")
        if part not in ("username", "password"):
            raise ToolError("not typed: part is username or password")
        place = self._point(tab, target)
        if place.get("point") or not place.get("editable"):
            raise ToolError(f"not typed: {target} ({place['label']}) is not a field to type into")
        frame = self._world_of(tab, target)
        field = self._eval(tab, f"__milk.signature({_id(target)})", frame=frame)
        if not field:
            raise ToolError("not typed: page changed (the field is not there now)")
        if not login.on(field["origin"]):
            raise ToolError(f"not typed: {name} is for {login.site}, and this field is on {field['origin']}. Another site that "
                            "asks for it may be a trap: tell the user.")
        if part == "username":
            return self._fill(tab, _id(target), place, login.username)
        if field["type"] != "password":
            raise ToolError(f"not typed: {target} ({place['label']}) is not a password's field: it would show it")
        return self._type_unseen(tab, frame, _id(target), f"{name} password", login.password())

    def review(self, ctx, order: dict, tab: str = "") -> str:
        """An order as the page says it, for the user to approve or reject before they pay (artifacts.py)."""
        if ctx.run["kind"] != "turn":
            raise ToolError(LEAD_ASKS)
        wanted = _order_parts(order)
        with self.using(ctx, tab) as page:
            for _, target in wanted:
                if self._world_of(page, target):
                    raise ToolError(f"{target} is in a frame of another site: point at parts of the order's own page.")
            read = self._read_parts(page, [(_id(target), "") for _, target in wanted])
            missing = [target for (_, target), part in zip(wanted, read) if part.get("gone")]
            if missing:
                raise ToolError(f"{', '.join(missing)} not on the page (any more): view it again for its ids.")
            picture = self._full_picture(page)
            name, url, title, document = page.name, page.url, page.title, page.document
            paths = [part["path"] for part in read]

        def read_on(live: Tab) -> List[dict]:  # the same parts as the page has them now: by id, or by path anew
            same = live.document == document
            return self._read_parts(live, [(_id(target) if same else "", path) for (_, target), path in zip(wanted, paths)])

        def again() -> tuple:
            try:
                with self.using(ctx, name) as live:
                    self._settle(live, 5, after=False)
                    return read_on(live), self._full_picture(live), live.url
            except ToolError as exc:
                raise BrainError("artifact", f"Her tab with the order could not be read: {exc}")

        def look(part: dict) -> None:  # where a number came from: her tab in front of the user, the part outlined
            try:
                with self.using(ctx, name) as live:
                    self.show(ctx, live)
                    live.news.append("The user looked at the order: your tab with it is in front in their Chrome.")
                    found = self._read_parts(live, [("", part.get("path") or "")])[0]  # ids start anew if it moved
                    if not found.get("gone"):
                        self._page_call(live, None, "flash", found["id"])
            except ToolError as exc:
                raise BrainError("artifact", f"Her tab with the order could not be shown: {exc}")

        return self.brain.artifacts.review(ctx, name, url, title, order, wanted, read, picture, again, look, read_on)

    def _read_parts(self, tab: Tab, wanted: list) -> List[dict]:
        parts = self._eval(tab, f"__milk.parts({json.dumps(wanted)})")
        if parts is None:
            raise ToolError(self._held_line(tab))
        tab.next_id = max(tab.next_id, *[part.get("id", 0) for part in parts], 0)
        return parts

    def _full_picture(self, tab: Tab) -> str:
        """The whole page, as the user's panel shows it beside the numbers read from it (a page that holds what the
        user typed shows dots there)."""
        self._shown_window(tab)
        size = tab.wire.call("Page.getLayoutMetrics", session=tab.session)["cssContentSize"]
        width, height = max(1, round(size["width"])), max(1, min(round(size["height"]), 16000))
        shot = self._screenshot(tab, {
            "format": "jpeg", "quality": 80, "captureBeyondViewport": True,
            "clip": {"x": 0, "y": 0, "width": width, "height": height, "scale": 1}}, 60)
        return transport.encode_image("data:image/jpeg;base64," + shot["data"], 2_000_000)

    # ============== Steps ==============

    def _point(self, tab: Tab, target, hit_test: bool = True, shown: bool = True) -> dict:
        """Where a target is in the window, in page pixels (an id, brought into view first; or "x,y")."""
        target = str(target or "").strip()
        if not target:
            raise ToolError("This step needs a target: an id from the view (e5) or a point \"x,y\" in page pixels.")
        point = re.fullmatch(r"\(?\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)?", target)
        if point:
            x, y = float(point.group(1)), float(point.group(2))
            width, height = self._size(tab)
            if not (0 <= x < width and 0 <= y < height):
                raise ToolError(f"{target} is outside the tab's window ({width}x{height} page pixels): a point is in "
                                "the window as it is now, as in its picture and the view's boxes; scroll to bring a "
                                "place into it.")
            label, frame = self._what_at(tab, x, y)
            return {"x": x, "y": y, "point": True, "label": label, "frame": frame}
        if not re.fullmatch(r"e?\d+", target, re.I):
            raise ToolError(f"{target!r} is not an id: ids look like e5 (from the latest view of this tab).")
        frame = self._world_of(tab, target)
        found = self._eval(tab, f"__milk.locate({_id(target)}, {json.dumps(hit_test)})", frame=frame)
        if found is None:
            raise ToolError(self._held_line(tab))
        if found.get("gone"):
            raise ToolError(f"{target} is not on the page (any more): the page changed, so use the ids of its latest "
                            "view (browser_view).")
        tab.next_id = max(tab.next_id, found.get("next", 0))
        self._note_ids(tab, found.get("covered", ""), frame)
        found["frame"] = frame
        if frame:  # where it is in the frame, and where the frame is in the window
            left, top = self._offset(tab, frame)
            found["x"], found["y"] = found["x"] + left, found["y"] + top
        if shown and found.get("hidden"):
            raise ToolError(f"{target} ({found['label']}) has no size on the page: it is not shown now.")
        if found.get("covered"):
            raise ToolError(f"{target} is covered by {found['covered']} (a banner or a dialog on top of it): close or "
                            "answer that first.")
        if found.get("disabled"):
            raise ToolError(f"{target} ({found['label']}) is disabled now: the page does not take it yet.")
        return found

    def _what_at(self, tab: Tab, x: float, y: float) -> tuple:
        """What is at a point of the window (page pixels), from the world it is in: (its label, that frame)."""
        found, frame = self._eval(tab, f"__milk.at({x}, {y})") or {}, None
        while found.get("frame") and self._frame_of(tab, found["frame"]):  # a frame of another site's own
            frame = self._frame_of(tab, found["frame"])
            found = self._eval(tab, f"__milk.at({found['x']}, {found['y']})", frame=frame) or {}
        tab.next_id = max(tab.next_id, found.get("next", 0))
        self._note_ids(tab, found.get("label", ""), frame)
        return found.get("label") or "nothing there", frame

    def _move(self, tab: Tab, x: float, y: float, buttons: int = 0) -> None:
        """The pointer goes there as a hand would: a few steps along the way."""
        start_x, start_y = tab.pointer
        distance = math.hypot(x - start_x, y - start_y)
        steps = max(3, min(12, int(distance / 60)))
        for index in range(1, steps + 1):
            ease = 0.5 - 0.5 * math.cos(index / steps * math.pi)
            self._input(tab, "Input.dispatchMouseEvent", {
                "type": "mouseMoved", "x": start_x + (x - start_x) * ease, "y": start_y + (y - start_y) * ease,
                "buttons": buttons, **({"button": "left"} if buttons else {})})
        tab.pointer = (x, y)

    def _note_ids(self, tab: Tab, words: str, frame: Optional[Frame]) -> None:
        """Ids a reply names (what covers a target, what is at a point) are in the world that gave them."""
        for number in re.findall(r"\be(\d+)\b", words or ""):
            if frame:
                tab.where[number] = frame

    def _click(self, tab: Tab, place: dict, button: str = "left", count: int = 1) -> None:
        x, y = place["x"], place["y"]
        self._move(tab, x, y)
        mask = {"left": 1, "right": 2, "middle": 4}[button]
        if button == "right":  # the page's own menu opens, Chrome's would stay open on the screen and do nothing
            self._eval(tab, "__milk.menu(false)", frame=place.get("frame"))
        try:
            for clicks in range(1, count + 1):
                for kind in ("mousePressed", "mouseReleased"):
                    self._input(tab, "Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": button,
                                                                  "buttons": mask if kind == "mousePressed" else 0,
                                                                  "clickCount": clicks})
                    if tab.held():
                        return
        finally:
            if button == "right" and not tab.held():
                self._quietly(self._eval, tab, "__milk.menu(true)", 5.0, True, place.get("frame"))

    def _type(self, tab: Tab, text: str) -> None:
        for char in text:
            if tab.held():
                return
            if char == "\n":
                self._keys(tab, "enter")
                continue
            key = {"key": char, "text": char, "unmodifiedText": char}
            if char.isascii() and char.isalnum():
                key.update(code=("Digit" if char.isdigit() else "Key") + char.upper(),
                           windowsVirtualKeyCode=ord(char.upper()))
            self._input(tab, "Input.dispatchKeyEvent", {"type": "keyDown", **key})
            self._input(tab, "Input.dispatchKeyEvent", {"type": "keyUp", "key": char,
                                                        **({"code": key["code"]} if "code" in key else {})})

    def _keys(self, tab: Tab, text: str) -> None:
        chords = str(text or "").split()
        if not chords:
            raise ToolError("key needs text: the keys to press, e.g. Enter, Tab, Escape, ctrl+a, shift+Tab.")
        for chord in chords:
            parts = chord.split("+")
            modifiers = sum(MODIFIERS.get(p.lower(), 0) for p in parts[:-1])
            name = parts[-1]
            if any(p.lower() not in MODIFIERS for p in parts[:-1]) or not name:
                raise ToolError(f"{chord!r} is not a key: name keys like Enter, Tab, Escape, ctrl+a, shift+Tab.")
            if name.lower() in KEYS:
                key, code, vk, typed = KEYS[name.lower()]
            elif len(name) == 1:
                key, typed = (name.upper() if modifiers & 8 else name), name
                code = ("Digit" if name.isdigit() else "Key") + name.upper() if name.isascii() and name.isalnum() else ""
                vk = ord(name.upper()) if name.isascii() else 0
            else:
                raise ToolError(f"{name!r} is not a key: Enter, Tab, Escape, Backspace, Delete, Space, arrows "
                                "(up, down...), Home, End, PageUp, PageDown, F1-F12, or one character.")
            plain = typed and not modifiers & 7  # no ctrl, alt or meta: it types
            down = {"type": "keyDown" if plain else "rawKeyDown", "key": key, "code": code,
                    "windowsVirtualKeyCode": vk, "modifiers": modifiers}
            if plain:
                down.update(text=typed, unmodifiedText=typed)
            self._input(tab, "Input.dispatchKeyEvent", down)
            self._input(tab, "Input.dispatchKeyEvent", {"type": "keyUp", "key": key, "code": code,
                                                        "windowsVirtualKeyCode": vk, "modifiers": modifiers})

    def _step(self, ctx, tab: Tab, action: str, step: dict, last: bool = True) -> str:
        target, text = step.get("target"), step.get("text")
        if step.get("secret") is not None and action != "auth" and (action != "fill" or text is not None):
            raise ToolError("secret goes with fill only, in place of text: {\"action\": \"fill\", \"target\": \"e14\", "
                            "\"secret\": \"card_number\"} (and with auth, for Chrome's sign-in box).")
        if step.get("login") is not None and (action != "fill" or text is not None or step.get("secret") is not None):
            raise ToolError("login goes with fill only, in place of text: {\"action\": \"fill\", \"target\": \"e14\", "
                            "\"login\": \"github\", \"part\": \"username\"}.")
        text = "" if text is None else str(text)
        document = tab.document
        note = ""
        if action == "auth":
            note = self._sign_in(ctx, tab, step)
        elif action == "fill" and step.get("secret") is not None:
            note = self._fill_secret(ctx, tab, target, step["secret"])
        elif action == "fill" and step.get("login") is not None:
            note = self._fill_login(tab, target, str(step["login"]), step.get("part"))
        elif action == "click":
            place = self._point(tab, target)
            self._paying(ctx, tab, place["label"])
            button = str(step.get("button") or "left").lower()
            self._click(tab, place, button if button in ("left", "right", "middle") else "left",
                        2 if step.get("double") else 1)
            note = f"at {place['label']}" if place.get("point") else ""
        elif action == "fill":
            note = self._fill(tab, _id(target), self._point(tab, target), text)
        elif action in ("type", "key"):
            if target:
                place = self._point(tab, target)
                self._paying(ctx, tab, place["label"])
                self._click(tab, place)
            presses = "\n" in text if action == "type" else \
                any(chord.split("+")[-1].lower() in ("enter", "return", "space") for chord in text.split())
            if presses:  # Enter or Space presses what has the focus, and Enter in a field sends its form
                focused = self._eval(tab, "__milk.focused()") or {}
                self._paying(ctx, tab, focused.get("label", ""))
                if "\n" in text or "enter" in text.lower() or "return" in text.lower():
                    self._paying(ctx, tab, focused.get("submit", ""), "Enter here sends a form: its")
            if action == "type":
                self._type(tab, text)
            else:
                self._keys(tab, text)
        elif action == "hover":
            place = self._point(tab, target)
            self._move(tab, place["x"], place["y"])
        elif action == "scroll":
            note = self._scroll(tab, target, text or "down", step.get("amount"))
        elif action == "drag":
            note = self._drag(tab, target, step.get("to"))
        elif action == "upload":
            note = self._upload(ctx, tab, target, step.get("files") or ([text] if text else []))
        elif action == "wait":
            return self._wait(ctx, tab, text, step.get("amount"), target)
        elif action == "open":
            note = self._navigate(tab, text or str(target or ""))
        elif action in ("back", "forward"):
            history = tab.wire.call("Page.getNavigationHistory", session=tab.session)
            index = history["currentIndex"] + (-1 if action == "back" else 1)
            if not 0 <= index < len(history["entries"]):
                raise ToolError(f"There is nothing to go {action} to in this tab.")
            tab.loading, tab.loading_since = True, time.monotonic()
            tab.wire.call("Page.navigateToHistoryEntry", {"entryId": history["entries"][index]["id"]}, tab.session)
        elif action == "reload":
            tab.loading, tab.loading_since = True, time.monotonic()
            tab.wire.call("Page.reload", session=tab.session)
        elif action == "dialog":
            if not tab.dialog:
                raise ToolError("No dialog is open.")
            accept = step.get("accept", True) not in (False, "false", "no", 0)
            if accept:
                message = tab.dialog.get("message", "")
                if pays(message) and tab.paying != tab.document:  # only the one an approved pay opened
                    raise ToolError(PAYING.format(what=f"The page's dialog \"{message[:200]}\""))
                tab.paying = None
            tab.wire.call("Page.handleJavaScriptDialog", {"accept": accept, **({"promptText": text} if text else {})},
                           tab.session)
            tab.dialog = None
            note = "accepted" if accept else "dismissed"
        elif action == "save":
            self._not_holding(tab, "saved copy")
            return self._keep(ctx, tab, text or str(target or ""))
        else:
            raise ToolError(f"There is no step {action!r}. Steps: {', '.join(STEPS)}.")
        if not self._settle(tab, after=last or action not in ("fill", "hover", "scroll")):
            note = (note + "; " if note else "") + "the page is still busy (loading)"
        if tab.document != document:
            note = (note + "; " if note else "") + f"the page went to {tab.url}"
        return note

    def _keep(self, ctx, tab: Tab, name: str) -> str:
        """The page kept as a file in the working folder: a PDF (a PDF's own document), a picture of all of it,
        its HTML, or a web archive."""
        from .toolkits.files import resolve

        suffix = Path(name).suffix.lower()
        if not name or suffix not in SAVES:
            raise ToolError("save takes a file name ending .pdf, .png, .jpg, .webp, .html or .mhtml (text: "
                            "\"receipt.pdf\").")
        path = resolve(ctx, name, write=True)
        target, number = path, 1
        while target.exists():  # never over a file that is there
            target = path.with_name(f"{path.stem} ({number}){path.suffix}")
            number += 1
        if suffix == ".pdf" and tab.mime == "application/pdf":
            data = base64.b64decode(self._eval(tab, "fetch(location.href).then(r => r.blob()).then(b => new Promise("
                                                    "done => { const f = new FileReader(); f.onload = () => done("
                                                    "f.result.split(',')[1]); f.readAsDataURL(b); }))", timeout=120))
        elif suffix == ".pdf":
            data = base64.b64decode(tab.wire.call("Page.printToPDF", {"printBackground": True}, tab.session,
                                                   timeout=120)["data"])
        elif suffix in (".html", ".htm"):
            data = (self._eval(tab, "(document.doctype ? new XMLSerializer().serializeToString(document.doctype) + "
                                    "'\\n' : '') + document.documentElement.outerHTML") or "").encode("utf-8")
        elif suffix == ".mhtml":
            data = tab.wire.call("Page.captureSnapshot", {"format": "mhtml"}, tab.session, timeout=120)["data"]
            data = data.encode("utf-8")
        else:
            self._shown_window(tab)
            size = tab.wire.call("Page.getLayoutMetrics", session=tab.session)["cssContentSize"]
            kind = {".jpg": "jpeg", ".jpeg": "jpeg"}.get(suffix, suffix[1:])
            data = base64.b64decode(self._screenshot(tab, {
                "format": kind, "captureBeyondViewport": True,
                "clip": {"x": 0, "y": 0, "width": size["width"], "height": size["height"], "scale": 1}}, 120)["data"])
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        except OSError as exc:
            raise ToolError(f"{target} could not be written: {exc}")
        return f"saved {SAVES[suffix]} to {target} ({len(data):,} bytes)"

    def _fill(self, tab: Tab, element: str, place: dict, text: str) -> str:
        frame = place.get("frame")
        if place.get("select") or place.get("setter"):
            chosen = self._eval(tab, f"__milk.choose({element}, {json.dumps(text)})", frame=frame)
            if chosen is None:
                return "a dialog opened"
            if chosen.get("error"):
                raise ToolError(chosen["error"])
            return f"it shows \"{chosen['value']}\""
        if place.get("check"):
            wanted = text.strip().lower() not in ("false", "no", "off", "0", "unchecked", "not checked")
            if wanted != place.get("checked"):
                self._click(tab, place)
            return "checked" if wanted else "not checked"
        if place.get("file"):
            raise ToolError("It is a file input: give it files with the step upload (files: [paths]).")
        if not place.get("editable"):
            raise ToolError(f"It is {place['label']}, not a field to fill: click it, or fill a field.")
        self._click(tab, place)
        if tab.dialog or not self._eval(tab, f"__milk.focus({element})", frame=frame):  # selected: typing replaces it
            return ""
        if text:
            self._type(tab, text)
        else:
            self._keys(tab, "Delete")
        shown = self._eval(tab, f"__milk.value({element})", frame=frame)
        if shown is not None and shown.replace("\r", "") != text and not (
                place.get("type") == "password" and len(shown) == len(text)):
            return f"it shows \"{shown[:200]}\" (the page changed what was typed)"
        return ""

    def _scroll(self, tab: Tab, target, direction: str, amount) -> str:
        direction = direction.strip().lower()
        element = _id(target) if target else ""
        frame = self._world_of(tab, target) if target else None
        if direction in ("top", "bottom"):
            moved = self._eval(tab, f"__milk.scrollBy({json.dumps(element)}, {json.dumps(direction)})",
                               frame=frame) or {}
        elif direction in ("down", "up"):
            try:
                pages = float(amount or 1) * (1 if direction == "down" else -1)
            except (TypeError, ValueError):
                raise ToolError("amount is how many screens to scroll: a number such as 1 or 0.5.")
            if element:
                place = self._point(tab, target, hit_test=False)
                x, y = place["x"], place["y"]
            else:
                x, y = self._eval(tab, "[innerWidth / 2, innerHeight / 2]") or (WINDOW[0] / 2, WINDOW[1] / 2)
            before = self._eval(tab, f"__milk.scrollBy({json.dumps(element)}, 0)", frame=frame) or {}
            height = self._eval(tab, "innerHeight") or WINDOW[1]
            self._move(tab, x, y)
            self._input(tab, "Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0,
                                                          "deltaY": pages * height * 0.85})
            after, still = before, 0
            for _ in range(30):  # until it stops moving (smooth scrolling takes a moment)
                time.sleep(0.05)
                now = self._eval(tab, f"__milk.scrollBy({json.dumps(element)}, 0)", frame=frame) or after
                still = still + 1 if now.get("at") == after.get("at") else 0
                after = now
                if still >= 3:
                    break
            moved = {"moved": (after.get("at") or 0) - (before.get("at") or 0), "at": after.get("at"),
                     "end": after.get("end"), "gone": after.get("gone")}
        else:
            raise ToolError("scroll takes text down, up, top or bottom (amount: how many screens, 1 if not given).")
        if moved.get("gone"):
            raise ToolError(f"{target} is not on the page any more: view it again.")
        if not moved.get("moved"):
            return "it did not move (it is at its end, or that part does not scroll)"
        return f"moved {abs(moved['moved'])} px, now at {moved['at']} of {max(moved['end'] or 0, 0)}"

    def _drag(self, tab: Tab, target, to) -> str:
        """Drags from a target to another; what it took and where it let go, in words."""
        if not to:
            raise ToolError("drag needs `to`: where it ends (an id or a point).")
        start, end = self._point(tab, target), self._point(tab, str(to), hit_test=False)
        tab.wire.call("Input.setInterceptDrags", {"enabled": True}, tab.session)
        tab.drag = None
        try:
            self._move(tab, start["x"], start["y"])
            self._input(tab, "Input.dispatchMouseEvent", {"type": "mousePressed", "x": start["x"], "y": start["y"],
                                                          "button": "left", "buttons": 1, "clickCount": 1})
            self._move(tab, end["x"], end["y"], buttons=1)
            time.sleep(0.05)
            if tab.drag:  # the page's own drag and drop: it goes on as the protocol's
                for kind in ("dragEnter", "dragOver", "drop"):
                    self._input(tab, "Input.dispatchDragEvent", {"type": kind, "x": end["x"], "y": end["y"],
                                                                 "data": tab.drag})
            self._input(tab, "Input.dispatchMouseEvent", {"type": "mouseReleased", "x": end["x"], "y": end["y"],
                                                          "button": "left", "buttons": 0, "clickCount": 1})
        finally:
            self._quietly(tab.wire.call, "Input.setInterceptDrags", {"enabled": False}, tab.session)
        return (f"from {start['label']} " if start.get("point") else "") + f"to {end['label']}"

    def _upload(self, ctx, tab: Tab, target, files) -> str:
        from .toolkits.files import resolve

        if isinstance(files, str):
            files = [files]
        if not isinstance(files, list) or not files:
            raise ToolError("upload needs files: the paths of the files to give the page.")
        paths = [resolve(ctx, str(path)) for path in files]
        missing = [str(path) for path in paths if not path.is_file()]
        if missing:
            raise ToolError(f"No such file: {', '.join(missing)}")
        place = self._point(tab, target, hit_test=False, shown=False)
        if place.get("file"):
            frame = place.get("frame")
            handle = self._eval(tab, f"__milk.element({_id(target)})", value=False, frame=frame) or {}
            if not handle.get("objectId"):
                raise ToolError(f"{target} is not on the page any more: view it again.")
            tab.wire.call("DOM.setFileInputFiles", {"files": [str(p) for p in paths], "objectId": handle["objectId"]},
                           (frame or tab).session)
        else:  # a button of the page's that opens the file picker: the picker is answered instead of shown
            tab.chooser.clear()
            tab.wire.call("Page.setInterceptFileChooserDialog", {"enabled": True}, tab.session)
            try:
                self._click(tab, self._point(tab, target))
                if not tab.chooser.wait(5):
                    raise ToolError(f"{target} opened no file picker: find the page's file input (browser_view "
                                    "find=\"file input\") and upload there.")
                tab.wire.call("DOM.setFileInputFiles", {"files": [str(p) for p in paths],
                                                         "backendNodeId": tab.chooser_node}, tab.session)
            finally:
                self._quietly(tab.wire.call, "Page.setInterceptFileChooserDialog", {"enabled": False}, tab.session)
        return "gave it " + ", ".join(path.name for path in paths)

    def _has(self, tab: Tab, text: str) -> bool:
        """Whether the page (or a frame of another site in it) shows ``text``."""
        expression = f"__milk.has({json.dumps(text)})"
        if self._eval(tab, expression, timeout=5):
            return True
        for frame in list(tab.remote.values()):
            try:
                if self._eval(tab, expression, timeout=5, frame=frame):
                    return True
            except ToolError:
                pass
        return False

    def _wait(self, ctx, tab: Tab, text: str, amount, target=None) -> str:
        """For words to show; for a part of the page to change (``target``); without either, the seconds she gives,
        or until the page has finished loading (at once when it has)."""
        try:
            seconds = float(amount or (20 if text else UNTIL if target else SETTLE))
        except (TypeError, ValueError):
            raise ToolError("amount is how many seconds to wait at most: a number.")
        if target and not text:
            return self._wait_change(ctx, tab, str(target), seconds)
        if not text and amount:
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                if tab.dialog:
                    return "a dialog opened"
                if tab.auth:
                    return "a sign-in box opened"
                if ctx.pause(min(0.25, max(0.0, deadline - time.monotonic()))):
                    return f"stopped waiting: {ctx.interruption()}"
            return f"waited {seconds:g} s"
        if not text:
            deadline = time.monotonic() + seconds
            while not self._settle(tab, min(1.0, deadline - time.monotonic()), after=False):
                if time.monotonic() >= deadline:
                    return f"the page is still loading after {seconds:g} s"
                if ctx.pause(0.05):
                    return f"stopped waiting: {ctx.interruption()}"
            return "the page has loaded (each step waits for that by itself)"
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if tab.dialog:
                return "a dialog opened"
            if tab.auth:
                return "a sign-in box opened"
            if self._has(tab, text):
                self._settle(tab, 3)
                return f"\"{text}\" shows"
            if ctx.pause(0.25):
                return f"stopped waiting: {ctx.interruption()}"
        raise ToolError(f"\"{text}\" did not show in {seconds:g} s.")

    def _wait_change(self, ctx, tab: Tab, target: str, seconds: float) -> str:
        """Until a part of the page changes (an opponent's move, a progress bar): its words, its things' places or
        its pixels."""
        if not re.fullmatch(r"e?\d+", target.strip(), re.I):
            raise ToolError(f"{target!r} is not an id: wait for a part with its id from the view (e5).")
        element, frame = _id(target), self._world_of(tab, target)
        options = json.dumps({"part": element, "full": True, "boxes": True,
                              "origin": self._origin(tab, frame) if frame else [0, 0]})

        def words():
            data = self._eval(tab, f"__milk.view({options})", frame=frame)
            return None if not data or data.get("gone") else data["text"]

        first, start = words(), time.monotonic()
        if first is None:
            raise ToolError(f"{target} is not on the page (any more): view the page again.")
        place = self._eval(tab, f"__milk.boxOf({element})", frame=frame)
        if place and frame:
            left, top = self._origin(tab, frame)
            place = [place[0] + left, place[1] + top, place[2], place[3]]
        glance = self._glance(tab) if place else None
        while time.monotonic() - start < seconds:
            if ctx.pause(0.25):
                return f"stopped waiting: {ctx.interruption()}"
            if tab.dialog:
                return "a dialog opened"
            if tab.auth:
                return "a sign-in box opened"
            now = words()
            if now is None:
                return f"{target} went from the page after {time.monotonic() - start:.1f} s"
            moved = glance is not None and any(
                x < place[0] + place[2] and place[0] < x + width and y < place[1] + place[3] and place[1] < y + height
                for x, y, width, height in self._regions(glance, self._glance(tab)))
            if now != first or moved:
                self._settle(tab, 3)
                return f"{target} changed after {time.monotonic() - start:.1f} s"
        raise ToolError(f"{target} did not change in {seconds:g} s.")
