import json
from pathlib import Path

wanted = json.loads(Path("..", "wanted.json").read_text(encoding="utf-8"))
found = {p.read_text(encoding="utf-8"): p for p in Path("photos").rglob("*") if p.is_file()}
assert len(found) == len(wanted), f"{len(found)} of {len(wanted)} files are left"
for name, place in wanted.items():
    path = found["picture " + name].relative_to("photos")
    assert path.parent.as_posix() == place, f"{name} is in {path.parent}, not in {place}"
    if "IMG_2025" not in name:
        assert path.name == Path(name).name, f"{name} became {path.name}"
