import json
from pathlib import Path

import sentientmilk_framework


def test_the_version_is_the_same_everywhere():
    """0.59.0 was nearly shipped calling itself 0.58.0: the panel tells an old running brain by this number."""
    package, version = Path(sentientmilk_framework.__file__).parent, sentientmilk_framework.__version__
    assert f'\nversion = "{version}"\n' in (package.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert json.loads((package / "extension" / "manifest.json").read_text(encoding="utf-8"))["version"] == version
