"""Lactea: her device. An app is a plugin whose ``plugin.json`` names it, ``"lactea": "app.py"``; that file defines
``APP``:

    from sentientmilk_framework.lactea import Action, App, Kind, Screen

    def look(ctx, place):
        return Screen("Books", [{"type": "rows", "items": [{"title": book["title"]} for _, book, _ in ctx.records.all()]}])

    def add(ctx, title):
        ctx.records.put(title, {"title": title})
        return f"{title} is on the shelf."

    APP = App("Shelf", "book", "Books you read.", look,
              actions=[Action("add", "put a book on it", add, {"title": "Its title"})],
              kinds=[Kind("due", "Due books", "A book has to go back.", important=True)])

She and the user use the same app: she opens its screens as text and calls its actions (toolkits/lactea.py), the user
sees them drawn (the kinds of block: blocks.py) and presses what the blocks offer. The device (device.py) knows no app
by name: what is here is all an app has with it.
"""

import re
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

HOME = "home"  # the device itself, used like an app
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
HER, USER, ITSELF = "her", "user", "app"  # who uses an app; itself: its check, or what it listens to


@dataclass
class Screen:
    title: str
    blocks: List[dict] = field(default_factory=list)


@dataclass
class Action:
    """Something to do in the app: ``do(ctx, **values)`` returns what to say about it, or a Screen to show next."""
    name: str
    about: str  # what it does, after "add(title): "
    do: Callable
    # its values: {name: what it is, or a JSON schema}; a name ending in "?" may be left out
    values: Dict[str, Any] = field(default_factory=dict)
    # the user is asked before she does it (rules may say otherwise: lactea_do(app.action)): true, or a function
    # (ctx, values) -> bool for what depends on what it does it to
    ask: Any = False
    # a return to a message (rewind.py) takes it back, or it changes nothing: otherwise the user is told that it stays
    undone: bool = False
    users: bool = False  # only the user does it, in the window: she is not offered it, and is refused it

    def fields(self) -> Dict[str, dict]:
        return {name.rstrip("?"): {**(said if isinstance(said, dict) else {"type": "string", "description": said}),
                                   "required": not name.endswith("?")} for name, said in self.values.items()}


@dataclass
class Kind:
    """A kind of notification the app may give. ``important``: how its toggle starts."""
    name: str
    title: str
    about: str = ""
    important: bool = False


@dataclass
class Login:
    """A sign-in an app keeps, for her browser. ``password`` gives it at the moment it is typed: she never reads it."""
    name: str
    site: str  # as site_address gives it
    username: str
    password: Callable[[], str]

    def on(self, origin: str) -> bool:
        """Whether a field on a page of this origin may have it: the site itself or a part of it (accounts.example.com)."""
        page, own = _address(origin), _address(self.site)
        return bool(page and own) and page[0] == own[0] and page[2] == own[2] and \
            (page[1] == own[1] or page[1].endswith("." + own[1]))


def _address(site: str) -> Optional[tuple]:
    """(scheme, host, port or None for the scheme's own) of a web address or a site, https unless it says otherwise."""
    try:
        parts = urllib.parse.urlsplit(site if "://" in site else f"https://{site}")
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("https", "http") or not parts.hostname:
        return None
    return parts.scheme, parts.hostname, None if port == {"https": 443, "http": 80}[parts.scheme] else port


def site_address(site: str) -> str:
    """A site as a login keeps it: example.com, without its path and www. ValueError when it is none (a bare "com" would
    be every site that ends so)."""
    found = _address(site.strip().lower())
    host = found[1].removeprefix("www.") if found else ""
    if not re.fullmatch(r"(?:[\w-]+\.)+[\w-]+|localhost", host):
        raise ValueError(f"{site!r} is not a site: write it as example.com")
    return ("http://" if found[0] == "http" else "") + host + (f":{found[2]}" if found[2] else "")


@dataclass
class App:
    title: str
    icon: str  # one of the window's icons, by name; one it has not draws the title's first letter
    about: str  # what it is, for her and the user
    open: Callable  # (ctx, place) -> Screen; place "" is its first screen, others are the app's own
    actions: List[Action] = field(default_factory=list)
    kinds: List[Kind] = field(default_factory=list)
    # what it does by itself in the background: ``check(ctx)`` every so many seconds, whether or not anyone is there
    check: Optional[Callable] = None
    every: float = 0
    # what it wants to hear of on the device: {event: f(ctx, data)}
    hears: Dict[str, Callable] = field(default_factory=dict)
    # the logins it keeps: ``logins(ctx)`` returns a list of Login. Her browser types them, each on its own site only
    logins: Optional[Callable] = None
    guide: str = ""  # how to use it, for her: comes with her tools, under its line; a note the user can change
    name: str = ""  # its plugin's: set as it loads

    def validate(self) -> None:
        """What is wrong with how it was written, said so that its author can put it right."""
        for what, value in (("title", self.title), ("about", self.about)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"the app {self.name} needs a {what}")
        for what, items in (("action", self.actions), ("kind", self.kinds)):
            names = [item.name for item in items]
            wrong = [name for name in names if not NAME.fullmatch(str(name)) or names.count(name) > 1]
            if wrong:
                raise ValueError(f"the app {self.name} has a wrong or repeated {what} name: {wrong[0]!r}")
        if not callable(self.open) or not all(callable(action.do) for action in self.actions):
            raise ValueError(f"the app {self.name}: open and each action's do must be functions")
        if self.name == HOME:
            raise ValueError(f"{HOME} is the device's own name: give the app another one")
        if self.check is not None and not (callable(self.check) and self.every > 0):
            raise ValueError(f"the app {self.name}: check is a function, and every says how many seconds apart")
        if self.logins is not None and not callable(self.logins):
            raise ValueError(f"the app {self.name}: logins must be a function")
        if not all(callable(hears) for hears in self.hears.values()):
            raise ValueError(f"the app {self.name}: hears must map events to functions")

    def action(self, name: str) -> Optional[Action]:
        return next((action for action in self.actions if action.name == name), None)

    def kind(self, name: str) -> Optional[Kind]:
        return next((kind for kind in self.kinds if kind.name == name), None)


class Records:
    """An app's own storage: JSON objects by id, in collections. No other app sees them."""

    def __init__(self, store, app: str):
        self._store, self._app = store, app

    def get(self, id: str, collection: str = "") -> Optional[dict]:
        return self._store.device_record(self._app, collection, str(id))

    def put(self, id: str, data: dict, collection: str = "") -> None:
        self._store.put_device_record(self._app, collection, str(id), data)

    def delete(self, id: str, collection: str = "") -> bool:
        return self._store.delete_device_record(self._app, collection, str(id))

    def all(self, collection: str = "") -> List[tuple]:
        """(id, data, when it was last put), the oldest first."""
        return self._store.device_records(self._app, collection)


@dataclass
class AppContext:
    """What an app's functions get first."""
    device: Any
    app: App
    records: Records
    settings: dict  # its plugin's
    by: str = HER  # who does it: "her", "user", or "app" (itself, in the background)
    host: str = ""  # the SentientMilk app and the session she does it in
    session: str = ""
    now: float = field(default_factory=time.time)

    @property
    def brain(self):
        return self.device.brain

    def say(self, to_her: str, to_the_user: str) -> str:
        """The words for whoever reads the screen: she reads of herself as "you", the user reads of her."""
        return to_her if self.by == HER else to_the_user

    def whose(self, by: str) -> str:
        """Whose something is, as the one who reads says it."""
        return "yours" if by == self.by else "the user's" if by == USER else "hers"

    def notify(self, kind: str, title: str, text: str = "", place: str = "", thread: str = "") -> int:
        """Give a notification of one of the app's kinds: whether it reaches her now is the kind's toggle.
        ``place``: the screen it leads to; ``thread``: what it belongs to (a chat, an entry), which keeps a
        conversation of its own."""
        return self.device.notify(self.app.name, kind, title, text, place, thread)
