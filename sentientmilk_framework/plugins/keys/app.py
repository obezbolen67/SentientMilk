"""Keys: logins, their passwords encrypted for the Windows account. She signs in with one by its name and never sees its
password: it goes from here into the page (browser.py), only on the login's own site. Only the user reads or writes one."""

import base64
import ctypes
import secrets
import string
import sys

from sentientmilk_framework.lactea import HER, USER, Action, App, Login, Screen, site_address
from sentientmilk_framework.lactea.device import ago
from sentientmilk_framework.toolkits import ToolError

MARKS = "-_!@#%+="
LENGTH = 20
WHERE = "example.com; http://... only for a site without https, a port only for that port"


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _windows(function: str, given: bytes) -> bytes:
    """CryptProtectData or CryptUnprotectData: for this Windows account on this computer, without a window."""
    if sys.platform != "win32":
        raise ToolError("Keys keeps passwords with the Windows account, and this is not Windows: it cannot keep any.")
    into = _Blob()
    source = _Blob(len(given), ctypes.cast(ctypes.create_string_buffer(given, len(given)), ctypes.POINTER(ctypes.c_char)))
    if not getattr(ctypes.windll.crypt32, function)(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(into)):
        raise ToolError("Windows could not open or keep the password: one kept by another account or on another computer "
                        "has to be typed again.")
    try:
        return ctypes.string_at(into.data, into.size)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(into.data)


def _keep(password: str) -> str:
    return base64.b64encode(_windows("CryptProtectData", password.encode("utf-8"))).decode()


def _password(kept: dict) -> str:
    return _windows("CryptUnprotectData", base64.b64decode(kept["password"])).decode("utf-8")


def _login(ctx, login: str) -> dict:
    found = ctx.records.get(login)
    if found is None:
        raise ToolError(f"There is no login {login!r}: the first screen lists them.")
    return found


def _site(site: str) -> str:
    try:
        return site_address(site)
    except ValueError as exc:
        raise ToolError(str(exc))


def look(ctx, place):
    kind, _, name = place.partition("/")
    if kind == "login":
        login = _login(ctx, name)
        values = {"login": name}
        facts = {"type": "facts", "items": [["Site", login["site"]], ["Username", login["username"]], ["Whose", ctx.whose(login["by"])],
                                            ["Password", "kept, never shown to " + ctx.say("you", "her")]]}
        away = {"type": "buttons", "items": [{"label": "Delete", "action": "delete", "values": values, "tone": "bad"}]}
        if ctx.by == HER:
            return Screen(name, [facts, away])
        return Screen(name, [
            facts, {"type": "buttons", "items": [{"label": "Show the password", "action": "show", "values": values}]},
            {"type": "fields", "title": "Change it", "action": "change", "button": "Save", "values": values, "items": [
                {"name": "site", "label": "Site", "value": login["site"], "note": WHERE},
                {"name": "username", "label": "Username", "value": login["username"]},
                {"name": "password", "label": "Password", "kind": "secret", "note": "Empty keeps the one there is"}]}, away])
    if place == "new" and ctx.by == USER:
        return Screen("New login", [{"type": "fields", "action": "add", "button": "Add", "items": [
            {"name": "login", "label": "Name", "note": "What she calls it, e.g. github"},
            {"name": "site", "label": "Site", "note": WHERE}, {"name": "username", "label": "Username"},
            {"name": "password", "label": "Password", "kind": "secret"}]}])
    if place:
        raise ToolError("Keys has the places login/<name>" + (" and new." if ctx.by == USER else "."))
    return Screen("Keys", [
        *([{"type": "buttons", "items": [{"label": "New login", "place": "new", "tone": "main"}]}] if ctx.by == USER else []),
        {"type": "note", "text": ctx.say("You sign in with these by name. The user adds and changes them, in Lactea's window.",
                                         "She signs in with these, each on its own site only, and never sees a password.")},
        {"type": "rows", "items": [{"title": name, "note": f"{login['username']} on {login['site']}", "time": ago(at, ctx.now),
                                    "mark": ctx.whose(login["by"]), "place": f"login/{name}", "icon": "key"}
                                   for name, login, at in sorted(ctx.records.all())]}])


def _new(ctx, login: str, site: str, username: str, password: str) -> None:
    login = " ".join(login.split())
    if ctx.records.get(login) is not None:
        raise ToolError(f"There is a login {login!r} already: give this one another name.")
    ctx.records.put(login, {"site": _site(site), "username": username.strip(), "password": _keep(password),
                            "by": HER if ctx.by == HER else USER})


def add(ctx, login, site, username, password):
    _new(ctx, login, site, username, password)
    return f"{login} is kept."


def make(ctx, login, site, username, length=LENGTH, marks=True):
    if not 8 <= length <= 128:
        raise ToolError("length is 8 to 128.")
    kinds = [string.ascii_lowercase, string.ascii_uppercase, string.digits, *([MARKS] if marks else [])]
    chosen = [secrets.choice(kind) for kind in kinds]
    chosen += [secrets.choice("".join(kinds)) for _ in range(length - len(chosen))]
    secrets.SystemRandom().shuffle(chosen)
    _new(ctx, login, site, username, "".join(chosen))
    return (f"Made and kept: {login}, {username} on {_site(site)}, with a password of {length} characters that nobody has "
            "seen. Fill it by its name; the user can read it in Lactea's window.")


def change(ctx, login, site, username, password=""):
    kept = _login(ctx, login)
    ctx.records.put(login, {**kept, "site": _site(site), "username": username.strip(),
                            **({"password": _keep(password)} if password else {})})
    return f"{login} is changed."


def show(ctx, login):
    return Screen(login, [{"type": "text", "text": _password(_login(ctx, login))},
                          {"type": "buttons", "items": [{"label": "Done", "place": f"login/{login}"}]}])


def delete(ctx, login):
    _login(ctx, login)
    ctx.records.delete(login)
    return f"{login} is deleted."


def logins(ctx):
    return [Login(name, kept["site"], kept["username"], lambda kept=kept: _password(kept)) for name, kept, _ in ctx.records.all()]


NAME, SITE = "Its name", f"Where it is used: {WHERE}"
APP = App("Keys", "key", "logins you sign in with, never seeing the password", look, logins=logins, actions=[
    Action("make", "make a login with a new password, for an account you are about to open", make, {
        "login": "A short name for it", "site": SITE, "username": "The username or e-mail",
        "length?": {"type": "integer", "description": f"Of the password; {LENGTH} if not given"},
        "marks?": {"type": "boolean", "description": f"false: letters and digits only, for a site that refuses {MARKS}"}}),
    Action("delete", "delete a login; its password is gone for good", delete, {"login": NAME}, ask=True),
    Action("add", "keep a login", add, {"login": NAME, "site": SITE, "username": "", "password": ""}, users=True),
    Action("change", "change a login", change, {"login": NAME, "site": SITE, "username": "", "password?": ""}, users=True),
    Action("show", "show a password", show, {"login": NAME}, users=True)],
    guide="Sign in with one in browser_act: {\"action\": \"fill\", \"target\": \"e3\", \"login\": \"github\", \"part\": \"username\"}, then "
          "the same with part password for the password's field. It is typed only on the login's own site. A password the user "
          "should give you goes in Keys (they type it in Lactea's window) or in browser_secrets, never in the chat.")
