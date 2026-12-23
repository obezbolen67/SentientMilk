"""The guides: what she reads about using her tools and apps, each kept once, as a text the user can read and change
(guides/<name>.md; an app's own is ``App.guide``). A guide reaches her with its tool, in YOUR TOOLS. The user's
version, where there is one, takes the place of the original, which stays to go back to."""

from pathlib import Path
from typing import Callable, Dict

from .lactea import HOME, Records

FOLDER = Path(__file__).parent / "guides"
EDITED = "guides"  # the user's versions, among the device's own records


def names() -> list:
    """Those of her tools."""
    return sorted(path.stem for path in FOLDER.glob("*.md"))


def original(name: str) -> str:
    return (FOLDER / f"{name}.md").read_text(encoding="utf-8").strip()


def edited(store) -> Dict[str, str]:
    """The user's versions, by name (Brain.profile carries them to the tools)."""
    return {name: kept["text"] for name, kept, _ in Records(store, HOME).all(EDITED)}


def edit(store, name: str, text: str) -> None:
    Records(store, HOME).put(name, {"text": text.strip()}, EDITED)


def restore(store, name: str) -> bool:
    return Records(store, HOME).delete(name, EDITED)


def text(name: str, profile: dict, **values: str) -> str:
    """A guide as it goes to her, with ``{key}`` filled in for each of ``values``."""
    said = (profile.get("guides") or {}).get(name)
    said = original(name) if said is None else said
    for key, value in values.items():
        said = said.replace("{" + key + "}", value)  # not format(): the user may write braces of their own
    return said


def of(name: str) -> Callable[[dict], str]:
    """For a tool's ``guide``."""
    return lambda profile: text(name, profile)
