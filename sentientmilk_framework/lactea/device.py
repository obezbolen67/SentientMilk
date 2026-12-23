"""The device: which apps there are, opening them, doing things in them. She comes here through two tools, the user through
the server; an app that fails says so and harms nothing else."""

import logging
from typing import Any, Dict, Union

from ..toolkits import ToolError, ToolResult
from . import HER, Action, App, AppContext, Records, Screen, blocks

logger = logging.getLogger(__name__)


def _given(value: Any, schema: dict) -> Any:
    """A value as its action wants it, where a model wrote a yes or a number as text."""
    if isinstance(value, str):
        said = value.strip().lower()
        if schema.get("type") == "boolean" and said in ("true", "false"):
            return said == "true"
        if schema.get("type") == "integer" and said.lstrip("-").isdigit():
            return int(said)
    return value


class Device:
    def __init__(self, brain):
        self.brain, self.store = brain, brain.store

    # ============== Apps ==============

    def apps(self) -> Dict[str, App]:
        """The apps that are on, by name."""
        return self.brain.plugins.apps()

    def _find(self, name: str) -> App:
        apps = self.apps()
        if name not in apps:
            raise ToolError(f"There is no app {name!r}. The apps: {', '.join(apps) or 'none'}.")
        return apps[name]

    def records(self, app: str) -> Records:
        return Records(self.store, app)

    def context(self, app: str, by: str = HER, host: str = "", session: str = "") -> AppContext:
        found = self._find(app)
        return AppContext(self, found, self.records(app), self.brain.plugins.settings(app), by, host, session)

    def overview(self) -> str:
        """Every app with its actions, from what the apps declare: what she reads with her tools. A line an app."""
        lines = []
        for app in self.apps().values():
            actions = "; ".join(f"{action.name}({', '.join(action.values)}): {action.about}" for action in app.actions)
            lines.append(f"{app.name} ({app.about})" + (f": {actions}" if actions else ""))
        return "\n".join(lines)

    def home(self) -> Screen:
        """The home screen: every app that is on."""
        return Screen("Home", [{"type": "rows", "items": [
            {"title": app.title, "note": app.about, "place": app.name} for app in self.apps().values()]}])

    # ============== Using one ==============

    def policy(self, app: str, action: str = "") -> str:
        """Whether a use of an app runs on its own: ``auto``, ``ask``, or ``always`` ask (its code is not trusted)."""
        found = self.apps().get(app)
        if found is None:
            return "auto"  # nothing runs: the reply says there is no such app
        if not self.brain.plugins.trusted(app):
            return "always"
        does = found.action(action)
        return "ask" if does and does.ask else "auto"

    def open(self, app: str, place: str = "", by: str = HER, host: str = "", session: str = "") -> Screen:
        ctx = self.context(app, by, host, session)
        return self._run(ctx, f"opening {place or 'it'}", ctx.app.open, ctx, place)

    def do(self, app: str, action: str, values: dict = None, by: str = HER, host: str = "",
           session: str = "") -> Union[str, Screen, ToolResult]:
        ctx = self.context(app, by, host, session)
        does = ctx.app.action(action)
        if does is None:
            raise ToolError(f"{app} has no action {action!r}. It has: {', '.join(a.name for a in ctx.app.actions) or 'none'}.")
        return self._run(ctx, action, does.do, ctx, **self._values(app, does, values or {}))

    @staticmethod
    def _values(app: str, action: Action, values: dict) -> dict:
        fields = action.fields()
        said = f"{app} {action.name} takes " + (", ".join(action.values) or "no values")
        if not isinstance(values, dict):
            raise ToolError(f"values must be an object. {said}.")
        unknown = [name for name in values if name not in fields]
        missing = [name for name, schema in fields.items() if schema["required"] and values.get(name) in (None, "")]
        if unknown or missing:
            raise ToolError((f"There is no value {', '.join(unknown)}. " if unknown else "") +
                            (f"Give {', '.join(missing)}. " if missing else "") + f"{said}.")
        return {name: _given(value, fields[name]) for name, value in values.items() if value is not None}

    def _run(self, ctx: AppContext, what: str, function, *args, **kwargs):
        """The app's own code: what it returns, checked; a failure of it, told as the app's and not the caller's."""
        try:
            result = function(*args, **kwargs)
            if isinstance(result, Screen):
                return Screen(str(result.title or ctx.app.title), blocks.check(result.blocks))
            if result is None:
                return "Done."
            if isinstance(result, ToolResult):
                return result
            return str(result)
        except ToolError:
            raise
        except Exception as exc:
            logger.exception("The app %s failed at %s", ctx.app.name, what)
            raise ToolError(f"The app {ctx.app.title} failed at {what} ({type(exc).__name__}: {exc}). The fault is in the "
                            "app, not in your call.")
