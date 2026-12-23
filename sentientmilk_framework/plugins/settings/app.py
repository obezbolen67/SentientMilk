"""Settings: every app's notifications with their Important toggles, and the apps themselves. It knows no app: all it shows
is what the apps declare and the plugin system says about them."""

from sentientmilk_framework.lactea import USER, Action, App, Screen
from sentientmilk_framework.lactea.device import ago
from sentientmilk_framework.toolkits import ToolError

ON = {"type": "boolean", "description": "true or false"}


def _plugin(ctx, app: str) -> dict:
    found = next((plugin for plugin in ctx.brain.plugins.public() if plugin["name"] == app and plugin["app"]), None)
    if found is None:
        raise ToolError(f"There is no app {app!r}. The apps: {', '.join(p['name'] for p in _plugins(ctx))}.")
    return found


def _plugins(ctx) -> list:
    return [plugin for plugin in ctx.brain.plugins.public() if plugin["app"]]


def look(ctx, place):
    if place == "notifications":
        return _notifications(ctx)
    if place == "apps":
        return Screen("Apps", [{"type": "rows", "items": _apps(ctx)}])
    if place.startswith("app/"):
        return _app(ctx, place[4:])
    if place:
        raise ToolError("Settings has the places notifications, apps and app/<name>.")
    kinds = [(name, kind.name) for name, app in ctx.device.apps().items() for kind in app.kinds]
    count = sum(ctx.device.important(*kind) for kind in kinds)
    notifications = {"title": "Notifications", "note": f"{count} of {len(kinds)} are important",
                     "place": "notifications", "icon": "bell"}
    if ctx.by == USER:
        return Screen("Settings", [{"type": "rows", "items": [notifications]}, {"type": "rows", "title": "Apps", "items": _apps(ctx)}])
    return Screen("Settings", [{"type": "rows", "items": [
        notifications, {"title": "Apps", "note": "On or off, and their settings", "place": "apps"}]}])


def _apps(ctx) -> list:
    """A row an app; its icon is the app's own, which one that is off or broken has not loaded."""
    on = ctx.device.apps()
    return [{"title": plugin["app"], "note": plugin["error"] or plugin["description"], "place": f"app/{plugin['name']}",
             "mark": "broken" if plugin["error"] else "off" if not plugin["enabled"] else
             "" if plugin["trusted"] else "not trusted",
             **({"icon": on[plugin["name"]].icon} if plugin["name"] in on else {})} for plugin in _plugins(ctx)]


def _notifications(ctx) -> Screen:
    shown = [{"type": "text", "text": ctx.say(
        "Important: it reaches you at once. Otherwise it waits on the home screen until you look.",
        "Important: it reaches her at once. Otherwise it waits on the home screen until she looks.")}]
    for name, app in ctx.device.apps().items():
        if app.kinds:
            shown.append({"type": "toggles", "title": app.title, "items": [
                {"label": kind.title, "note": kind.about, "on": ctx.device.important(name, kind.name), "action": "important",
                 "values": {"app": name, "kind": kind.name}} for kind in app.kinds]})
    return Screen("Notifications", shown)


def _app(ctx, name: str) -> Screen:
    plugin = _plugin(ctx, name)
    facts = [["Version", plugin["version"] or "-"], ["Comes from", "SentientMilk" if plugin["builtin"] else plugin["source"] or
                                                     plugin["path"]]]
    shown = [{"type": "text", "text": plugin["description"]}] if plugin["description"] else []
    if plugin["error"]:
        shown.append({"type": "note", "tone": "bad", "text": f"It did not load: {plugin['error']}"})
    app = ctx.device.apps().get(name)
    if app and app.check:
        last = ctx.device.checked(name)
        facts.append(["Last background check", ago(last["at"]) if last["at"] else "not yet"])
        if last["running"]:
            facts.append(["Checking", f"since {ago(last['running'])}"])
        if last["problem"]:
            shown.append({"type": "note", "tone": "bad", "text": f"Its last background check failed: {last['problem']}"})
    shown.append({"type": "facts", "items": facts})
    if name != ctx.app.name:
        toggles = [{"label": "On", "on": plugin["enabled"], "action": "turn", "values": {"app": name}}]
        if not plugin["builtin"]:
            toggles.append({"label": "Trusted", "note": "Its actions no longer ask each time; any change to its files ends this",
                            "on": plugin["trusted"], "action": "trust", "values": {"app": name}})
        shown.append({"type": "toggles", "items": toggles})
    if plugin["settings"]:
        shown.append({"type": "fields", "title": "Settings", "action": "configure", "button": "Save", "values": {"app": name},
                      "as": "values", "items": [
                          {"name": key, "label": setting["label"], "note": setting["help"] + (
                              " It is set; empty leaves it." if setting.get("set") else ""),
                           "kind": "secret" if setting["secret"] else "text", "value": setting.get("value", "")}
                          for key, setting in plugin["settings"].items()]})
    buttons = []
    if app and app.kinds:
        buttons.append({"label": "Key for another program", "action": "key", "values": {"app": name}})
    if not plugin["builtin"]:
        buttons.append({"label": "Remove", "action": "remove", "values": {"app": name}, "tone": "bad"})
    if buttons:
        shown.append({"type": "buttons", "items": buttons})
    return Screen(plugin["app"], shown)


def important(ctx, app, kind, on):
    ctx.device.set_important(app, kind, on)
    named = ctx.device.apps()[app]
    return f"{named.title}, {named.kind(kind).title}: " + ("important, from the next one on." if on else
                                                           "not important, they wait on the home screen.")


def turn(ctx, app, on):
    _plugin(ctx, app)
    if app == ctx.app.name:
        raise ToolError("Settings stays on: nothing else could turn it on again.")
    ctx.brain.update_plugin(app, enabled=on)
    return f"{app} is {'on' if on else 'off'}."


def configure(ctx, app, values):
    """A secret left empty stays as it is."""
    plugin = _plugin(ctx, app)
    kept = {key for key, value in values.items() if value == "" and plugin["settings"].get(key, {}).get("secret")}
    try:
        ctx.brain.update_plugin(app, settings={key: str(value) for key, value in values.items() if key not in kept})
    except ValueError as exc:
        raise ToolError(str(exc))
    return f"The settings of {app} are saved."


def trust(ctx, app, on):
    _plugin(ctx, app)
    ctx.brain.update_plugin(app, trusted=on)
    return f"{app} is {'trusted as it is now' if on else 'not trusted: each of its actions asks'}."


def remove(ctx, app):
    if _plugin(ctx, app)["builtin"]:
        raise ToolError(f"{app} came with SentientMilk: turn it off instead.")
    ctx.brain.remove_plugin(app)
    return f"{app} is removed, with all it kept."


def key(ctx, app):
    _plugin(ctx, app)
    kinds = ", ".join(kind.name for kind in ctx.device.apps()[app].kinds)
    return Screen("Key", [
        {"type": "note", "text": "Shown only this once. A new key ends the one before."},
        {"type": "text", "text": ctx.device.new_key(app)},
        {"type": "text", "text": "Another program on this computer notifies her with it: POST /v1/lactea/notify at SentientMilk's "
                                 f"address, header Authorization: Bearer <key>, JSON with kind (one of {kinds}), title, and "
                                 "if you want text, place, thread."}])


APP = App("Settings", "gear", "which notifications are important, and your apps", look, actions=[
    Action("important", "whether a kind of notification reaches you at once", important, {"app": "App", "kind": "Kind", "on": ON}),
    Action("turn", "turn an app on or off", turn, {"app": "App", "on": ON}, ask=True),
    Action("configure", "an app's own settings", configure, {"app": "App", "values": {"type": "object"}}, users=True),
    Action("trust", "whether its actions run without asking", trust, {"app": "App", "on": ON}, users=True),
    Action("remove", "take the app off, with all it kept", remove, {"app": "App"}, users=True),
    Action("key", "a key for another program to notify as this app", key, {"app": "App"}, users=True)])
