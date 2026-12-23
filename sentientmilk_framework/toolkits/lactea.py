"""Her device, Lactea: two tools for any app on it (lactea/device.py)."""

from .. import transport
from ..lactea import Screen, blocks
from . import ToolContext, Toolkit, ToolResult, cap, tool

WORKERS = ("turn", "task", "agent")  # not a reviewer of a task: the device is hers


def _apps(profile: dict) -> str:
    """Its apps as they are now (Brain.profile)."""
    return profile.get("lactea", "")


def _what(brain, run: dict, arguments: dict) -> dict:
    """For the rules and the user: app.action, as in lactea_do(calendar.add)."""
    return {**arguments, "what": ".".join(str(arguments[key]) for key in ("app", "action") if arguments.get(key))}


def _policy(brain, arguments: dict) -> str:
    return brain.device.policy(str(arguments.get("app") or ""), str(arguments.get("action") or ""), arguments.get("values"))


def _leaves(brain, arguments: dict) -> str:
    return brain.device.leaves(str(arguments.get("app") or ""), str(arguments.get("action") or ""))


def _where(ctx: ToolContext) -> dict:
    """Whose conversation it belongs to: an agent's is the lead's, which outlives it."""
    return {"host": ctx.app, "session": ctx.run["options"].get("parent_session") or ctx.session}


def _shown(ctx: ToolContext, result) -> ToolResult:
    if isinstance(result, ToolResult):
        return result
    if not isinstance(result, Screen):
        return ToolResult(cap(ctx, result, "lactea"))
    said, images, files = f"{result.title}\n{blocks.text(result.blocks)}".strip(), [], []
    for block in result.blocks:  # what is a picture she sees as one
        if block["type"] == "picture":
            path = str(block.get("path") or "")
            try:
                images.append(block.get("url") or transport.picture_file(path, ctx.brain.config.values()["image_pixels"]))
                files.append(path)
            except (OSError, ValueError) as exc:
                said += f"\n(The picture {path} could not be opened: {exc})"
    return ToolResult(cap(ctx, said, "lactea"), images, files)


@tool(readonly=True, only_in=WORKERS, rule_arg="what", seen=_what, policy_for=_policy, args={
    "app": "Its name; empty for the home screen: what waits for you and your apps.",
    "place": "A screen of the app, as a row's [place: ...] says; empty for its first."})
def lactea_open(ctx: ToolContext, app: str = "", place: str = ""):
    """Look at your device: the home screen, or an app's screen as text."""
    return _shown(ctx, ctx.brain.device.open(app, place, **_where(ctx)))


@tool(policy="auto", only_in=WORKERS, rule_arg="what", seen=_what, policy_for=_policy, leaves=_leaves, guide=_apps, args={
    "app": "The app's name.", "action": "One of its actions.",
    "values": {"type": "object", "description": "The action's values by name; those marked ? may be left out."}})
def lactea_do(ctx: ToolContext, app: str, action: str, values: dict = None):
    """Do something in an app of your device. It need not be opened first."""
    return _shown(ctx, ctx.brain.device.do(app, action, values, **_where(ctx)))


TOOLKIT = Toolkit("lactea", "Lactea, your own device, with these apps on it (app (what it is): its actions):",
                  [lactea_open, lactea_do], part=True)
