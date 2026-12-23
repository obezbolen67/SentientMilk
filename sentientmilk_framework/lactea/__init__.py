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
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
HER, USER = "her", "user"  # who uses an app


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
    ask: bool = False  # the user is asked before she does it (rules may say otherwise: lactea_do(app.action))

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
class App:
    title: str
    icon: str  # one of the window's icons, by name; one it has not draws the title's first letter
    about: str  # what it is, for her and the user
    open: Callable  # (ctx, place) -> Screen; place "" is its first screen, others are the app's own
    actions: List[Action] = field(default_factory=list)
    kinds: List[Kind] = field(default_factory=list)
    name: str = ""  # its plugin's: set as it loads

    def check(self) -> None:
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
    by: str = HER  # who does it: "her" or "user"
    host: str = ""  # the SentientMilk app and the session she does it in
    session: str = ""
    now: float = field(default_factory=time.time)

    @property
    def brain(self):
        return self.device.brain
