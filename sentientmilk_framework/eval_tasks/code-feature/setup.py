from pathlib import Path

FILES = {
    "README.md": "# todo\n\nA to-do list in the terminal.\n\n    python -m todo add \"Buy milk\"\n    python -m todo list\n"
                 "    python -m todo done 1\n    python -m todo remove 1\n    python -m todo clear\n\n"
                 "The list is kept in `todo.json` in the current folder, or where `TODO_FILE` says.\n",
    "todo/__init__.py": "",
    "todo/__main__.py": "import sys\n\nfrom .cli import main\n\nsys.exit(main())\n",
    "todo/model.py": '''from dataclasses import dataclass


@dataclass
class Item:
    id: int
    text: str
    done: bool = False


class TodoError(Exception):
    pass


class TodoList:
    def __init__(self, items=None):
        self.items = items or []

    def add(self, text):
        if not text.strip():
            raise TodoError("The text is empty.")
        item = Item(max((i.id for i in self.items), default=0) + 1, text.strip())
        self.items.append(item)
        return item

    def find(self, number):
        for item in self.items:
            if item.id == number:
                return item
        raise TodoError(f"There is no item {number}.")

    def done(self, number):
        item = self.find(number)
        item.done = True
        return item

    def remove(self, number):
        item = self.find(number)
        self.items.remove(item)
        return item

    def clear(self):
        """Remove what is done."""
        gone = [i for i in self.items if i.done]
        self.items = [i for i in self.items if not i.done]
        return gone
''',
    "todo/storage.py": '''import json
import os
from dataclasses import asdict
from pathlib import Path

from .model import Item, TodoList


def path():
    return Path(os.environ.get("TODO_FILE", "todo.json"))


def load():
    file = path()
    if not file.exists():
        return TodoList()
    return TodoList([Item(**entry) for entry in json.loads(file.read_text(encoding="utf-8"))["items"]])


def save(todo):
    path().write_text(json.dumps({"items": [asdict(i) for i in todo.items]}, indent=2), encoding="utf-8")
''',
    "todo/cli.py": '''import argparse
import sys

from . import storage
from .model import TodoError


def build_parser():
    parser = argparse.ArgumentParser(prog="todo")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add").add_argument("text")
    commands.add_parser("list")
    commands.add_parser("done").add_argument("number", type=int)
    commands.add_parser("remove").add_argument("number", type=int)
    commands.add_parser("clear")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    todo = storage.load()
    try:
        if args.command == "add":
            print(f"Added {todo.add(args.text).id}.")
        elif args.command == "list":
            for item in todo.items:
                print(f"{item.id}. [{'x' if item.done else ' '}] {item.text}")
            return 0
        elif args.command == "done":
            print(f"Done: {todo.done(args.number).text}")
        elif args.command == "remove":
            print(f"Removed: {todo.remove(args.number).text}")
        elif args.command == "clear":
            print(f"Cleared {len(todo.clear())}.")
    except TodoError as exc:
        print(exc, file=sys.stderr)
        return 1
    storage.save(todo)
    return 0
''',
    "tests/test_cli.py": '''import pytest

from todo.cli import main


@pytest.fixture(autouse=True)
def own_file(tmp_path, monkeypatch):
    monkeypatch.setenv("TODO_FILE", str(tmp_path / "todo.json"))


def test_add_done_list(capsys):
    assert main(["add", "Buy milk"]) == 0
    assert main(["done", "1"]) == 0
    capsys.readouterr()
    main(["list"])
    assert capsys.readouterr().out == "1. [x] Buy milk\\n"


def test_unknown_item(capsys):
    assert main(["done", "7"]) == 1
''',
    "conftest.py": "",
}
for name, text in FILES.items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text, encoding="utf-8")
