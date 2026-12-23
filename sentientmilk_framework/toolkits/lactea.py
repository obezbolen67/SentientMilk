"""Her device, Lactea: two tools for any app on it (lactea/device.py)."""

from ..lactea import Screen, blocks
from . import ToolContext, Toolkit, ToolResult, cap, tool


def _apps(profile: dict) -> str:
    """Its apps as they are now (Brain.profile)."""
    return profile.get("lactea", "")


def _what(brain, run: dict, arguments: dict) -> dict:
    """For the rules and the user: app.action, as in lactea_do(calendar.add)."""
    return {**arguments, "what": ".".join(str(arguments[key]) for key in ("app", "action") if arguments.get(key))}


def _policy(brain, arguments: dict) -> str:
    return brain.device.policy(str(arguments.get("app") or ""), str(arguments.get("action") or ""))


def _shown(ctx: ToolContext, result) -> ToolResult:
    if isinstance(result, ToolResult):
        return result
    said = f"{result.title}\n{blocks.text(result.blocks)}".strip() if isinstance(result, Screen) else result
    return ToolResult(cap(ctx, said, "lactea"))


@tool(readonly=True, rule_arg="what", seen=_what, policy_for=_policy, args={
    "app": "Its name; empty for the home screen: what waits for you and your apps.",
    "place": "A screen of the app, as a row's [place: ...] says; empty for its first."})
def lactea_open(ctx: ToolContext, app: str = "", place: str = ""):
    """Look at your device: the home screen, or an app's screen as text."""
    device = ctx.brain.device
    return _shown(ctx, device.open(app, place, host=ctx.app, session=ctx.session) if app else device.home())


@tool(policy="auto", rule_arg="what", seen=_what, policy_for=_policy, guide=_apps, args={
    "app": "The app's name.", "action": "One of its actions.",
    "values": {"type": "object", "description": "The action's values by name; those marked ? may be left out."}})
def lactea_do(ctx: ToolContext, app: str, action: str, values: dict = None):
    """Do something in an app of your device. It need not be opened first."""
    return _shown(ctx, ctx.brain.device.do(app, action, values, host=ctx.app, session=ctx.session))


TOOLKIT = Toolkit("lactea", "Lactea, your own device, with these apps on it (app (what it is): its actions):",
                  [lactea_open, lactea_do], part=True)
