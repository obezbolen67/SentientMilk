"""Files: read, search, find, edit and write, inside the folders the app opened to the brain."""

import base64
import codecs
import hashlib
import io
import json
import locale
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional

from . import STOPPED_BY_USER, ToolContext, ToolError, Toolkit, ToolResult, cap, tool

READ_LINES = 500  # a window; offset pages on, and a long result goes to a file (cap)
SKIPPED_DIRS = {".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache",
                ".pytest_cache", ".ruff_cache", ".tox"}
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
          ".webp": "image/webp", ".bmp": "image/bmp"}


def roots(ctx: ToolContext) -> List[Path]:
    return [Path(root).resolve() for root in ctx.profile.get("roots", [])]


def cwd(ctx: ToolContext) -> Path:
    if ctx.profile.get("cwd"):
        return Path(ctx.profile["cwd"])
    found = roots(ctx)
    return found[0] if found else ctx.run_dir()


def _inside(path: Path, root: Path) -> bool:
    path_text, root_text = os.path.normcase(str(path)), os.path.normcase(str(root)).rstrip("\\/")
    return path_text == root_text or path_text.startswith(root_text + os.sep)


def closed(home, path: Path) -> bool:
    """Inside SentientMilk's own folder (its settings and keys, plugin trust, the server's token), which no
    file tool opens nor a mention shows; the saved outputs in its runs folder and her skills are the exception."""
    home = Path(home).resolve()
    return _inside(path, home) and not _inside(path, home / "runs") and not _inside(path, home / "skills")


def private(ctx: ToolContext, path: Path) -> bool:
    return closed(ctx.brain.home, path)


def _hidden(ctx: ToolContext, path: Path) -> bool:
    """Left out of a search: SentientMilk's own folder, and a link Windows will not follow (an untrusted mount
    point) or a folder it will not open, which cannot be checked for being SentientMilk's own."""
    try:
        return private(ctx, path.resolve())
    except OSError:
        return True


def resolve(ctx: ToolContext, path: str, write: bool = False) -> Path:
    if not path or not isinstance(path, str):
        raise ToolError("path is required, e.g. path='src/app.py'")
    target = (cwd(ctx) / Path(path).expanduser()).resolve()
    if private(ctx, target):
        raise ToolError(f"{target} is in SentientMilk's own folder (its settings, keys and plugins): the file tools "
                        "cannot open it. Write plugins in a folder of your own and install them with plugin_install.")
    allowed = roots(ctx) + [ctx.run_dir(), ctx.brain.skills.folder.resolve()]  # her skills: to read and write
    if not write:
        allowed += [ctx.brain.home / "runs", ctx.brain.skills.built_in.resolve()]  # saved outputs, shipped skills
        # what the user attached in this chat, wherever it is (mentions.attachment)
        allowed += [Path(p) for p in ctx.store.session(ctx.app, ctx.session)["state"].get("attached", [])]
    if not any(_inside(target, root) for root in allowed):
        opened = ", ".join(str(root) for root in roots(ctx)) or "none"
        raise ToolError(f"{target} is outside the folders open to you here (opened: {opened}).")
    return target


def _remember_read(ctx: ToolContext, path: Path, encoding: str = "") -> None:
    """``encoding``: the one the model named for it; edits then use it too."""
    mtime = path.stat().st_mtime_ns

    def change(state):
        state.setdefault("read", {})[path.as_posix()] = mtime
        if encoding:
            state.setdefault("encodings", {})[path.as_posix()] = encoding
        return state
    ctx.store.update_session(ctx.app, ctx.session, "state", change)


def _check_fresh(ctx: ToolContext, path: Path) -> None:
    """Overwriting a whole file needs a current read: what is lost must have been seen. (An edit names the text it
    replaces: that it is there is proof enough, wherever it was seen.)"""
    seen = ctx.store.session(ctx.app, ctx.session)["state"].get("read", {}).get(path.as_posix())
    if seen is None:
        raise ToolError(f"Read {path} with files_read before overwriting it.")
    if seen != path.stat().st_mtime_ns:
        raise ToolError(f"{path} changed since you read it. Read it again, then retry.")


def syntax_problem(path: Path, text: str) -> Optional[str]:
    """Why ``text`` is not valid for the file's type, or None; unknown types always pass."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".py":
            compile(text, str(path), "exec", dont_inherit=True)
        elif suffix == ".json":
            json.loads(text)
        elif suffix == ".toml":
            import tomllib

            tomllib.loads(text)
    except SyntaxError as exc:
        lines = text.splitlines()
        line = exc.lineno or 1
        around = "\n".join(f"{n:>6}\t{lines[n - 1]}" for n in range(max(1, line - 3), min(len(lines), line + 3) + 1))
        return f"{exc.msg} at line {line}:\n{around}"
    except ImportError:
        return None  # tomllib needs Python 3.11
    except ValueError as exc:
        return str(exc)
    return None


def keep_version(ctx: ToolContext, path: Path) -> None:
    """The file as it is before its first change since the session's latest message: returning to a message
    (rewind.py) brings it back. An agent's or a task's versions belong to the chat they work for."""
    chat = (ctx.run["options"].get("profile") or {}).get("from_session") or ctx.session
    ctx.store.keep_version(ctx.app, chat, ctx.session, ctx.run["id"], ctx.run["created"], str(path),
                           lambda: path.read_bytes() if path.is_file() else None)


BOMS = ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))
# How files name their own encoding: Python's and editors' "coding: x", XML's encoding="x", HTML's charset=x.
DECLARED = re.compile(rb"(?:coding|charset)\s*[:=]\s*[\"']?([\w.-]+)", re.IGNORECASE)


def _encoding(raw: bytes, cut: bool = False) -> str:
    """The encoding of a text's bytes (``cut``: only its start, which may end inside a character): its mark, UTF-8
    when it reads as that, what it says itself, else this computer's code page (Latin-1, which reads anything, when
    even that does not fit)."""
    for mark, name in BOMS:
        if raw.startswith(mark):
            return name
    if cut:
        raw = raw[:max(raw.rfind(b"\n"), 0)] or raw
    said = DECLARED.search(raw[:1024])
    for name in ("utf-8", said[1].decode("ascii") if said else "", locale.getpreferredencoding(False)):
        try:
            if name:
                raw.decode(name)
                return name
        except (LookupError, UnicodeDecodeError):
            pass
    return "latin-1"


def text_of(raw: bytes, cut: bool = False) -> str:
    """Bytes as text to show, whatever they are in."""
    return raw.decode(_encoding(raw, cut), errors="replace")


def binary(start: bytes) -> bool:
    return b"\0" in start[:8192] and not any(start.startswith(mark) for mark, _ in BOMS)


def _read_text(path: Path, encoding: str = "") -> tuple:
    """(a text file's whole text with its own line endings, its encoding)."""
    raw = path.read_bytes()
    encoding = encoding or _encoding(raw)
    try:
        return raw.decode(encoding), encoding
    except (LookupError, UnicodeDecodeError) as exc:
        raise ToolError(f"{path} cannot be read as {encoding}: {exc}")


def _known(ctx: ToolContext, path: Path) -> str:
    """The encoding the model named for a file ("" for none: it is told from the file)."""
    return ctx.store.session(ctx.app, ctx.session)["state"].get("encodings", {}).get(path.as_posix(), "")


def _binary(path: Path) -> bool:
    with open(path, "rb") as source:
        return binary(source.read(8192))


def _newline(text: str) -> str:
    """The line ending a text mostly has."""
    windows = text.count("\r\n")
    return "\r\n" if windows > text.count("\n") - windows else "\n"


def _lines(text: str) -> List[str]:
    """Its lines as editors and ripgrep count them (splitlines also splits at form feeds and the like)."""
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    return lines[:-1] if lines[-1] == "" else lines


def _write_checked(path: Path, text: str, old: Optional[str], encoding: str = "utf-8") -> None:
    """Refuse content that breaks a file which parsed before (or a new file that does not parse), or that its
    encoding cannot hold."""
    problem = syntax_problem(path, text)
    if problem and (old is None or syntax_problem(path, old) is None):
        raise ToolError(f"Not saved: the change would make {path.name} invalid. {problem}")
    try:
        raw = text.encode(encoding)
    except LookupError:
        raise ToolError(f"There is no encoding {encoding!r}.")
    except UnicodeEncodeError as exc:
        raise ToolError(f"Not saved: {path.name} is in {encoding}, which has no {text[exc.start:exc.end]!r}. Leave it "
                        "out, or write the whole file with files_write and encoding='utf-8'.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def _closest(text: str, old: str) -> str:
    """Where a file comes closest to text that is not in it, by the lines they share: what to copy instead."""
    lines, wanted = _lines(text), [line.strip() for line in _lines(old)]
    known = {line for line in wanted if line}
    held = [line.strip() in known for line in lines]
    best, at, count = 0, 0, sum(held[:len(wanted)])
    for start in range(len(lines)):
        if count > best:
            best, at = count, start
        count += (start + len(wanted) < len(lines) and held[start + len(wanted)]) - held[start]
    if not best:
        return ""
    shown = "\n".join(f"{n:>6}\t{lines[n - 1]}" for n in range(at + 1, min(len(lines), at + len(wanted)) + 1))
    return f" The closest there is:\n{shown}"


def _snippet(text: str, index: int, length: int) -> str:
    lines = _lines(text)
    first = text.count("\n", 0, index) + 1
    last = first + text.count("\n", index, index + length)
    return "\n".join(f"{n:>6}\t{lines[n - 1]}"
                     for n in range(max(1, first - 3), min(len(lines), last + 3) + 1))


def _look(ctx: ToolContext, target: Path, part: str) -> ToolResult:
    """An image, or a part of it enlarged as far as the model sees (config ``image_pixels``)."""
    from PIL import Image

    from .. import transport

    pixels = ctx.brain.config.values()["image_pixels"]
    try:
        with Image.open(target) as image:
            width, height = image.size
            if not part:
                shown = transport.fitted(width, height, pixels)
                data = base64.b64encode(target.read_bytes()).decode("ascii")
                url = transport.encode_image(f"data:{IMAGES[target.suffix.lower()]};base64,{data}", pixels)
                return ToolResult(f"{target}: an image of {width} x {height} px, attached below " + (
                    "at its full size." if shown == (width, height) else
                    f"at {shown[0] / width:.2g} of its size. Name a part to see it sharp."), [url], [str(target)])
            numbers = re.fullmatch(r"\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*", part)
            x, y, wide, high = map(int, numbers.groups()) if numbers else (0, 0, 0, 0)
            right, bottom = min(width, x + wide), min(height, y + high)
            if right <= x or bottom <= y:
                raise ToolError(f"part is x,y,width,height inside the image, which is {width} x {height} px.")
            piece = image.convert("RGB").crop((x, y, right, bottom))
    except OSError as exc:
        raise ToolError(f"{target} could not be opened as an image: {exc}")
    scale = ((pixels or transport.IMAGE_PIXELS) / (piece.width * piece.height)) ** 0.5
    piece = piece.resize((max(1, int(piece.width * scale)), max(1, int(piece.height * scale))), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    piece.save(output, "PNG")
    return ToolResult(f"{target}, its part {x},{y},{right - x},{bottom - y} at {scale:.2g} times its size, attached below.",
                      [transport.encode_image("data:image/png;base64," + base64.b64encode(output.getvalue()).decode(), pixels)],
                      [str(target)])


@tool(readonly=True, rule_arg="path", args={
    "path": "File or folder, absolute or relative to the working folder.",
    "offset": "First line to show, from 1.", "limit": f"Lines to show (default {READ_LINES}).",
    "sha256": "Optional expected SHA-256. Compare the whole file without returning its contents.",
    "encoding": "Only when its words came out wrong: the encoding to read it in, e.g. cp1251.",
    "part": "Of an image: a part to see close up, as x,y,width,height in the image's own pixels."})
def files_read(ctx: ToolContext, path: str, offset: int = 1, limit: int = READ_LINES, sha256: str = "",
               encoding: str = "", part: str = ""):
    """Read a text file with line numbers, a window at a time; a folder lists its entries; an image is shown
    to you, whole or a part of it enlarged. Use offset and limit to page through long files. Always read a file
    before you edit it."""
    target = resolve(ctx, path)
    if sha256:
        if not isinstance(sha256, str) or not re.fullmatch("[0-9a-fA-F]{64}", sha256) or not target.is_file():
            raise ToolError("A content check requires a SHA-256 digest and a regular file.")
        digest = hashlib.sha256()
        with target.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                if ctx.attention.stopped.is_set():
                    raise ToolError("Content check interrupted.")
                digest.update(block)
        matched = digest.hexdigest() == sha256.lower()
        return ToolResult("The bytes on disk match the expected contents." if matched
                          else "The bytes on disk differ from the expected contents.", matched=matched)
    if target.is_dir():
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        listed = [entry.name + ("/" if entry.is_dir() else "") for entry in entries]
        return cap(ctx, f"{target}:\n" + "\n".join(listed))
    if not target.exists():
        raise ToolError(f"{target} does not exist. Find files with files_find.")
    if target.suffix.lower() in IMAGES:
        _remember_read(ctx, target)
        return _look(ctx, target, part)
    if _binary(target) and not encoding:
        return f"{target} is a binary file ({target.stat().st_size:,} bytes); it cannot be shown as text."
    text, found = _read_text(target, encoding or _known(ctx, target))
    lines = _lines(text)
    start = max(1, int(offset or 1))
    end = min(len(lines), start + max(1, int(limit or READ_LINES)) - 1)
    shown = [f"{n:>6}\t{line}" for n, line in zip(range(start, end + 1), lines[start - 1:end])]
    _remember_read(ctx, target, encoding)
    if not lines:
        return f"{target} is empty."
    footer = "" if start == 1 and end == len(lines) else \
        f"\n[Lines {start}-{end} of {len(lines)}." + (f" Continue with offset={end + 1}.]" if end < len(lines) else "]")
    if found != "utf-8":
        footer += f"\n[Its encoding is {found}, which your edits keep. If its words look wrong, name the right one.]"
    return cap(ctx, "\n".join(shown) + footer)




def _walk(ctx: ToolContext, base: Path):
    for folder, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS and not _hidden(ctx, Path(folder, d)))
        for name in sorted(names):
            yield Path(folder) / name


@tool(readonly=True, rule_arg="path", args={
    "pattern": "Regular expression (Python/ripgrep syntax).", "path": "Folder or file to search (default: working folder).",
    "glob": "Only files matching this glob, e.g. '*.py'.", "ignore_case": "Match case-insensitively."})
def files_search(ctx: ToolContext, pattern: str, path: str = ".", glob: str = "", ignore_case: bool = False):
    """Search file contents for a regular expression. Returns every match as path:line: text, so you can
    go straight to files_read with an offset. Skips .git, virtualenvs and caches."""
    base = resolve(ctx, path)
    try:
        regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise ToolError(f"Bad regular expression: {exc}. Escape special characters, e.g. 'foo\\(' for 'foo('.")
    matches: List[str] = []
    rg = shutil.which("rg")
    if rg:
        command = [rg, "--line-number", "--no-heading", "--color", "never", "--max-columns", "300"]
        command += (["-i"] if ignore_case else []) + (["--glob", glob] if glob else []) + ["-e", pattern, str(base)]
        home = os.path.normcase(str(Path(ctx.brain.home).resolve()))  # ripgrep skips hidden folders, not others

        def found(output: str) -> List[str]:
            return [_relative(ctx, line) for line in output.splitlines() if not os.path.normcase(line).startswith(home)]
        try:
            matches = found(_until_stopped(ctx, command))
        except _Stopped as stopped:
            raise ToolError(_how_far(base, pattern, None, found(stopped.output)))
    else:
        files = [base] if base.is_file() else _walk(ctx, base)
        searched = 0
        for file in files:
            if ctx.attention.stopped.is_set():
                raise ToolError(_how_far(base, pattern, searched, matches))
            if glob and not file.match(glob):
                continue
            try:
                if _binary(file):
                    continue
                text, _ = _read_text(file)
            except (OSError, ToolError):
                continue
            searched += 1
            for number, line in enumerate(_lines(text), 1):
                if regex.search(line):
                    matches.append(f"{_relative(ctx, str(file))}:{number}: {line.strip()[:300]}")
    if not matches:
        return f"No matches for {pattern!r} in {base}."
    return cap(ctx, "\n".join(matches), "search")


class _Stopped(Exception):
    """The user stopped a search; ``output``: what it had printed by then."""

    def __init__(self, output: str):
        super().__init__(STOPPED_BY_USER)
        self.output = output


def _how_far(base: Path, pattern: str, searched: Optional[int], matches: List[str]) -> str:
    """A stopped search, as far as it got: where it searched, how many files (when known) and what it had found.
    Told only that it was stopped, she told the user she had read every Python file on the disk
    when the receipt could not say (the audit, finding 12)."""
    files_part = f" after searching {searched} file{'s' * (searched != 1)}" if searched is not None else ""
    found = f"{len(matches)} match{'es' * (len(matches) != 1)} so far" + (":\n" + "\n".join(matches) if matches else "")
    return f"{STOPPED_BY_USER} The search for {pattern!r} in {base} was stopped{files_part}, with {found}."


def _until_stopped(ctx: ToolContext, command: list) -> str:
    """A search's output, however long it takes; the user's stop ends it (``_Stopped``, with what it had found)."""
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                               encoding="utf-8", errors="replace")
    while True:
        try:
            return process.communicate(timeout=0.2)[0]
        except subprocess.TimeoutExpired:
            if ctx.attention.stopped.is_set():
                process.kill()
                raise _Stopped(process.communicate()[0] or "")


def _relative(ctx: ToolContext, text: str) -> str:
    base = str(cwd(ctx))
    return text[len(base):].lstrip("\\/") if os.path.normcase(text).startswith(os.path.normcase(base)) else text


@tool(readonly=True, rule_arg="path", args={
    "pattern": "Glob such as '**/*.py' or 'src/*.json'.", "path": "Folder to search from (default: working folder)."})
def files_find(ctx: ToolContext, pattern: str, path: str = "."):
    """Find files by name with a glob pattern. Newest first."""
    base = resolve(ctx, path)
    found = [p for p in base.glob(pattern) if p.is_file() and not SKIPPED_DIRS.intersection(p.relative_to(base).parts)
             and not _hidden(ctx, p)]
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    if not found:
        return f"No files match {pattern!r} under {base}."
    return cap(ctx, "\n".join(_relative(ctx, str(p)) for p in found), "find")


@tool(rule_arg="path", args={
    "path": "The file to change.", "old": "Exact text to replace, including indentation; must be unique unless all=true.",
    "new": "The replacement text.", "all": "Replace every occurrence instead of exactly one."})
def files_edit(ctx: ToolContext, path: str, old: str, new: str, all: bool = False):
    """Replace exact text in a file. Include enough surrounding lines in old to make it unique.
    The file keeps its line endings and encoding. Edits that would break the syntax of a .py, .json or .toml
    file are refused and nothing changes."""
    target = resolve(ctx, path, write=True)
    if not target.is_file():
        raise ToolError(f"{target} does not exist; create it with files_write.")
    if old == new:
        raise ToolError("old and new are the same; nothing to change.")
    known = ctx.store.session(ctx.app, ctx.session)["state"].get("read", {}).get(target.as_posix()) == \
        target.stat().st_mtime_ns
    text, encoding = _read_text(target, _known(ctx, target))
    # she is shown plain lines, so a line's end in old is whichever the file has there
    found = [match.span() for match in re.finditer(
        r"\r?\n".join(map(re.escape, old.replace("\r\n", "\n").split("\n"))), text)] if old else []
    count = len(found)
    if count == 0:
        raise ToolError("old was not found. Copy it exactly from files_read output, without the line numbers."
                        + _closest(text, old))
    if count > 1 and not all:
        raise ToolError(f"old occurs {count} times. Add surrounding lines to make it unique, or set all=true.")
    new = new.replace("\r\n", "\n").replace("\n", _newline(text))
    index, updated, end = found[0][0], "", 0
    for start, stop in found:
        updated += text[end:start] + new
        end = stop
    updated += text[end:]
    keep_version(ctx, target)
    _write_checked(target, updated, text, encoding)
    if known:  # the rest of it was seen too: it may still be overwritten as a whole
        _remember_read(ctx, target)
    return f"Edited {target} ({count if all else 1} replacement{'s' if all and count > 1 else ''}):\n" + \
        _snippet(updated, index, len(new)) + _skill_status(ctx, target)


@tool(rule_arg="path", args={
    "path": "The file to create or overwrite.", "content": "The complete new content.",
    "encoding": "Only to change it: a file keeps the one it has, and a new one is utf-8."})
def files_write(ctx: ToolContext, path: str, content: str, encoding: str = ""):
    """Create a file, or overwrite one you have read, which keeps its line endings. Prefer files_edit for
    changes to existing files."""
    target = resolve(ctx, path, write=True)
    old = None
    if target.exists():
        if target.is_dir():
            raise ToolError(f"{target} is a folder.")
        _check_fresh(ctx, target)
        if not _binary(target):
            old, was = _read_text(target, _known(ctx, target))
            encoding = encoding or was
            if "\r\n" not in content:
                content = content.replace("\n", _newline(old))
    keep_version(ctx, target)
    _write_checked(target, content, old, encoding or "utf-8")
    _remember_read(ctx, target, encoding)
    lines = content.count(chr(10)) + (1 if content and not content.endswith(chr(10)) else 0)
    return f"Wrote {target} ({lines} lines)." + _skill_status(ctx, target)


def _skill_status(ctx: ToolContext, path: Path) -> str:
    """A file of a skill changed: whether the skill reads well now."""
    status = ctx.brain.skills.status(path)
    return f"\n{status}" if status else ""


TOOLKIT = Toolkit("files", "Read, search and change files in the folders opened to you.",
                  [files_read, files_search, files_find, files_edit, files_write])
