"""Evaluation tasks: realistic work with an outcome a script can check, run against the configured model.

Each task gets a throw-away brain home and work folder and runs through the real HTTP API.
Kinds: "task" (a background task; check its files, a command or its report) and "chat" (turns in a
session; check replies, signals, schedules and each session's own memory). Tasks marked "holdout" catch rules that only fit the rest.
A task is a file (eval_tasks/<name>.json) or, when it brings programs, a folder: task.json, setup.py (makes what the
work folder starts with) and check.py (passes by exiting 0; it gets the replies as a JSON file). Both run in the work
folder and never lie in it.

    sentientmilk eval                 every task
    sentientmilk eval fix-failing-test --report results.json
    sentientmilk eval code --runs 3 --jobs 4      the tasks whose names start with code, side by side
    sentientmilk eval context-continuity --context-pair --report continuity.json
"""

import base64
import concurrent.futures
import io
import json
import os
import re
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from typing import List, Optional

from . import desktops
from .client import BrainClient, default_home
from .config import BrainConfig

TASKS_DIR = Path(__file__).parent / "eval_tasks"
COPIED_SETTINGS = ("provider", "api_key", "base_url", "model", "light_model", "web_search_key", "thinking_mode",
                   "thinking_tokens", "context_window", "vision", "image_pixels", "request_budget", "claude_command",
                   "claude_model", "claude_light_model", "claude_effort")
LOG = "SENTIENTMILK_EVAL_LOG"  # where an eval on the hidden desktop prints (see _out_of_sight)
FOLLOW_UP = 300  # seconds a chat's jobs and agents have, after its reply, to end and call it back
DEFAULT_TOOLKITS = ["files", "shell", "web", "todo", "agents", "schedule"]  # and memory, as every app


def load(names: Optional[List[str]] = None) -> List[dict]:
    """The tasks of these names (or whose names start with one: "code" is code-crlf, code-feature...)."""
    specs = [json.loads(path.read_text(encoding="utf-8")) | {"name": path.stem} for path in TASKS_DIR.glob("*.json")]
    specs += [json.loads(path.read_text(encoding="utf-8")) | {"name": path.parent.name, "programs": str(path.parent)}
              for path in TASKS_DIR.glob("*/task.json")]
    specs.sort(key=lambda spec: spec["name"])
    if names:
        missing = [name for name in names if not any(_named(spec, name) for spec in specs)]
        if missing:
            raise SystemExit(f"No eval tasks named {missing}. Known: {[s['name'] for s in specs]}")
        specs = [spec for spec in specs if any(_named(spec, name) for name in names)]
    return specs


def _named(spec: dict, name: str) -> bool:
    return spec["name"] == name or spec["name"].startswith(name + "-")


def _write(folder: Path, files: dict) -> None:
    for name, content in files.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="")  # as given: Windows would turn \n into \r\n


def _screenshot() -> str:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1280, 720), "white")
    ImageDraw.Draw(image).text((40, 40), "def main():\n    print('hello world')", fill="black")
    output = io.BytesIO()
    image.save(output, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode()


def _command(command: str, folder: Path) -> tuple:
    bundled = Path(sys.executable).parent / "runtime" / "python.exe"  # SentientMilk.exe runs Python from there
    command = command.replace("{python}", f'"{bundled if bundled.exists() else sys.executable}"')
    done = subprocess.run(command, shell=True, cwd=folder, capture_output=True, text=True, timeout=300,
                          encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return done.returncode == 0, (done.stdout + done.stderr)[-1500:]


def outside(command: str, folder: Path) -> Optional[str]:
    """The first place outside the task's folder that a command names, programs aside: a task works on the real
    computer, with nobody there to approve (a model's command once wrote into the user's own Documents)."""
    home = str(Path.home())
    text = re.sub(r"(?i)\$env:(userprofile|homepath|onedrive)\b|\$home\b|%userprofile%|(?<![\w.])~(?=[\\/])",
                  lambda _: home, command)
    fine = [folder, Path(sys.prefix), Path(sys.base_prefix)] + [Path(os.environ[name]) for name in (
        "ProgramFiles", "ProgramFiles(x86)", "SystemRoot") if os.environ.get(name)]
    fine += [Path(p) for name in ("python", "node", "git") if (found := shutil.which(name)) for p in [Path(found).parent]]
    for named in re.findall(r"(?i)(?<![a-z])[a-z]:[\\/](?:(?![a-z]:[\\/])[^\"'|;<>\n])*", text):
        if not any(os.path.normcase(os.path.normpath(named)).startswith(os.path.normcase(str(place))) for place in fine):
            return named.strip()
    return None


def check(spec: dict, folder: Path, replies: List[str], extra: dict) -> tuple:
    """(passed, why) for a task's ``check`` and its check.py: every given condition must hold."""
    rule = spec.get("check", {})
    program = Path(spec["programs"], "check.py") if spec.get("programs") else None
    if program and program.exists():
        said = folder.parent / "replies.json"
        said.write_text(json.dumps(replies), encoding="utf-8")
        ok, output = _command(f'{{python}} "{program}" "{said}" {extra.get("port", "")}', folder)
        if not ok:
            return False, output.strip()
    if extra.get("tool_calls", 0) > rule.get("most_tool_calls", float("inf")):
        return False, f"{extra['tool_calls']} tool calls, for something that needs {rule['most_tool_calls']}"
    if rule.get("checker_files"):
        _write(folder, rule["checker_files"])
    if "command" in rule:
        ok, output = _command(rule["command"], folder)
        if not ok:
            return False, f"command failed: {output}"
    if "file" in rule:
        path = folder / rule["file"]
        if not path.exists():
            return False, f"{rule['file']} was not written"
        if "matches" in rule and not re.search(rule["matches"], path.read_text(encoding="utf-8")):
            return False, f"{rule['file']} does not match {rule['matches']}"
    kept = extra.get("session_memory", {})  # each session's own memory, as JSON
    for session, texts in rule.get("session_memory_has", {}).items():
        for text in texts:
            if text.lower() not in kept.get(session, "").lower():
                return False, f"the memory of {session} does not mention {text!r}: {kept.get(session, '')[:300]}"
    for text in rule.get("reply_contains", []):
        if text.lower() not in (replies[-1] if replies else "").lower():
            return False, f"the last reply does not mention {text!r}"
    if "signals_ok" in rule and extra.get("signals_ok", 0) < rule["signals_ok"]:
        return False, f"signals were valid in {extra.get('signals_ok', 0)} of {len(replies)} replies"
    if "schedules" in rule and extra.get("schedules", 0) != rule["schedules"]:
        return False, f"{extra.get('schedules', 0)} schedules instead of {rule['schedules']}"
    return True, "ok"


class News:
    """What an app hears between turns: what ended after a chat's reply, which starts a turn where the app calls
    back (MilkChan), and an agent that waits for an approval, which ``approve`` answers."""

    def __init__(self, client: BrainClient, approve):
        self.ended, self.wake = [], threading.Event()
        threading.Thread(target=self._listen, args=(client, approve), daemon=True).start()

    def _listen(self, client: BrainClient, approve) -> None:
        try:
            for event in client.events("eval"):
                if event.get("type") == "agent.input_required":
                    run = event["data"]["run"]
                    for request in client.run(run).get("waiting", []):
                        answer = approve(request)
                        decision, reason = answer if isinstance(answer, tuple) else (answer, "")
                        client.answer(run, call_id=request["call_id"], decision=decision, reason=reason)
                elif event.get("type") in ("job.finished", "agent.finished", "agent.asked"):
                    self.ended.append(event)
                    self.wake.set()
        except Exception:
            pass  # the brain closed

    def take(self, brain, session: str) -> Optional[dict]:
        """The next one, waited for while something of the chat still goes on; None when nothing does."""
        deadline = time.time() + FOLLOW_UP
        while time.time() < deadline:
            if self.ended:
                return self.ended.pop(0)
            going = [j for j in brain.store.jobs("eval", time.time()) if j["status"] in ("running", "stopping")] or \
                brain.store.runs(app="eval", kind="agent", statuses=("queued", "working", "input_required"), limit=1)
            if not going and not self.wake.wait(3):  # what ended just now is still being told
                return None
            self.wake.clear()
            time.sleep(0.5 if going else 0)
        return None


def _event(notification: dict) -> dict:
    """The input an app gives its turn for one of these."""
    data = notification["data"]
    text = f"Background job {data['job']} ended with exit code {data['exit_code']}: {data['command']}" \
        if notification["type"] == "job.finished" else "An agent of yours reported: read its report in the note above."
    return {"type": "event", "name": notification["type"], "text": text, "data": data}


def run_one(spec: dict, settings: dict, *, compact_between_turns: bool = False, app: Optional[dict] = None,
            keep: Optional[Path] = None) -> dict:
    """``app``: what the app declares, on top of the task's (an app's own instructions, as MilkChan's
    scripts/eval_work.py gives); ``keep``: where the brain of every run stays, to be read."""
    from .server import start

    with socket.socket() as free:  # {port} in a task's words: one nothing else uses, as tasks run side by side
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    spec = {**spec, "turns": [turn.replace("{port}", str(port)) for turn in spec.get("turns", [])]}
    root = Path(tempfile.mkdtemp(prefix="sm-"))  # not the task's name: she sees the path, and thinks about it
    work = root / "work"
    work.mkdir()
    _write(work, spec.get("files", {}))
    if spec.get("programs") and Path(spec["programs"], "setup.py").exists():
        ok, output = _command(f'{{python}} "{Path(spec["programs"], "setup.py")}"', work)
        if not ok:
            raise RuntimeError(f"{spec['name']}'s setup.py failed: {output}")
    BrainConfig(root / "home" / "config.json").update({"browser_extension_port": 0})  # the user's brain has it
    server = start(root / "home")
    client = BrainClient(server.url, server.token)
    started = time.time()
    replies: List[str] = []
    extra: dict = {"port": port}
    error = None
    try:
        client.update_config(**settings)
        client.declare_app("eval", **{
            "name": "SentientMilk", "toolkits": spec.get("toolkits", DEFAULT_TOOLKITS),
            "environment": spec.get("environment", "You work on the user's computer, in the working folder named below."),
            **({"signals": spec["signals"]} if spec.get("signals") else {}), **(app or {})})
        client.update_session("eval", "main", cwd=str(work), roots=[str(work)])
        chat = spec.get("kind", "task") == "chat"
        # a throw-away folder: no approvals needed, except what a chat's commands do outside it (``approve``)
        client.update_app("eval", rules={"allow": [] if chat else ["*"]})

        def approve(request):
            place = outside(str((request.get("arguments") or {}).get("command", "")), root)
            return ("deny", f"Only the working folder is yours to work in here, not {place}.") if place else "allow"

        news = News(client, approve)
        if spec.get("kind", "task") == "task":
            task = client.start_task("eval", spec["prompt"], session="main", max_steps=spec.get("max_steps", 80))
            deadline = started + spec.get("timeout", 1200)
            while client.run(task["id"])["status"] not in ("completed", "failed", "cancelled"):
                if time.time() > deadline:
                    client.cancel(task["id"])
                    raise TimeoutError("the task ran out of time")
                time.sleep(2)
            run = client.run(task["id"])
            replies.append((run["result"] or {}).get("reply", ""))
            if run["status"] != "completed":
                error = (run["error"] or {}).get("message", run["status"])
            runs = [run]
        else:
            runs = []
            screenshot = _screenshot() if spec.get("screenshot") else None
            for index, prompt in enumerate(spec["turns"]):
                session = spec.get("sessions", ["main"] * len(spec["turns"]))[index]
                asked = {"text": prompt, "image": screenshot}
                while asked:
                    result = client.turn("eval", session, context={"user": "Tester"}, max_steps=spec.get("max_steps"),
                                         on_approval=approve, **asked)
                    if result["reply"]:
                        replies.append(result["reply"])
                    extra["signals_ok"] = extra.get("signals_ok", 0) + bool(result["signals"])
                    runs.append(client.run(result["run"]))
                    ended = news.take(server.brain, session) if (app or {}).get("callbacks") else None
                    asked = {"items": [_event(ended)], "reply": "optional"} if ended else None
                if compact_between_turns and index < len(spec["turns"]) - 1:
                    client.compact_session("eval", session)
            extra["schedules"] = len(client.schedules("eval"))
            extra["session_memory"] = {session: json.dumps(server.brain.session_info("eval", session)["session_memory"],
                                                           ensure_ascii=False)
                                       for session in set(spec.get("sessions", ["main"]))}
        extra["tool_calls"] = sum(e["type"] == "tool" for r in runs for e in server.brain.store.run_events(r["id"]))
        passed, why = (False, error) if error else check(spec, work, replies, extra)
    except Exception as exc:
        passed, why = False, f"{type(exc).__name__}: {exc}"
        runs = server.brain.store.runs(app="eval", limit=100)  # what there is of it still tells how it went
    events = [e for r in runs for e in server.brain.store.run_events(r["id"])]
    usage = {key: sum((r.get("usage") or {}).get(key) or 0 for r in runs)
             for key in ("calls", "prompt_tokens", "cached_tokens", "completion_tokens")}
    tools = server.brain.toolset(server.brain.profile("eval", "main"), spec.get("kind", "task")).by_name
    readonly = {name for name, item in tools.items() if item.readonly}
    compactions = sum(e["type"] == "compaction" for session in {r["session"] for r in runs}
                      for e in server.brain.store.events("eval", session))
    result = {"name": spec["name"], "holdout": spec.get("holdout", False), "passed": passed, "why": why,
              "mode": "forced_compaction" if compact_between_turns else "baseline", "compactions": compactions,
              "seconds": round(time.time() - started, 1), "steps": usage["calls"],
              "tool_calls": sum(e["type"] == "tool" for e in events),
              "mutating_tool_calls": sum(e["type"] == "tool" and e.get("name") not in readonly for e in events),
              "tool_errors": sum(e["type"] == "tool" and e.get("status") == "error" for e in events),
              "prompt_tokens": usage["prompt_tokens"], "cached_tokens": usage["cached_tokens"],
              "completion_tokens": usage["completion_tokens"], "folder": str(root), "turns": len(runs),
              "tools": dict(Counter(e["name"] for e in events if e["type"] == "tool")),
              "errors": [f"{e['name']}: {e['content'][:300]}" for e in events
                         if e["type"] == "tool" and e.get("status") == "error"],
              "reply": replies[-1] if replies else ""}
    server.close()
    if keep:
        kept = keep / f"{spec['name']}-{root.name}"
        shutil.copytree(root, kept, ignore=lambda *_: {"config.json"}, dirs_exist_ok=True)  # it holds the key
        result["folder"] = str(kept)
    if passed or keep:
        shutil.rmtree(root, ignore_errors=True)
    return result


def provider_settings(model: str = "") -> dict:
    """The user's provider as an eval's brain gets it: the configured model alone does the work (no super agents)."""
    values = BrainConfig(default_home() / "config.json").values()
    claude_code = values["provider"] == "claude_code"
    if not claude_code and not values["api_key"]:
        raise SystemExit("Set the provider key first: sentientmilk config api_key")
    settings = {key: values[key] for key in COPIED_SETTINGS}
    if claude_code:  # values() gave model and light_model Claude Code's names: the API service's stay unset
        settings.update(model="", light_model="")
    if model:
        settings["claude_model" if claude_code else "model"] = model
    return {**settings, "super_model": ""}


def _out_of_sight() -> bool:
    """Run this same command again on a hidden desktop and print what it prints; False in that second process (and
    where there are no such desktops). What a task starts or photographs is then never the user's screen: asked what
    was on it, the model took a picture of the real one with PowerShell (2026-12-22)."""
    log = os.environ.get(LOG)
    if log:
        sys.stdout = sys.stderr = open(log, "w", encoding="utf-8", buffering=1)
    if log or not desktops.WINDOWS:
        return False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "log.txt"
        path.touch()
        os.environ[LOG] = str(path)
        try:
            process = desktops.start([sys.executable, *sys.orig_argv[1:]], desktop="SentientMilkEvals", tied=True)
        finally:
            del os.environ[LOG]
        with open(path, encoding="utf-8") as printed:
            ended = False
            while not ended:
                ended = process.wait(0.5)
                print(printed.read(), end="", flush=True)
    if process.poll():
        raise SystemExit(process.poll())
    return True


def main(names: Optional[List[str]] = None, model: str = "", report: str = "", *, context_pair: bool = False,
         runs: int = 1, jobs: int = 1, keep: str = "", app: Optional[dict] = None) -> None:
    if _out_of_sight():
        return
    settings = provider_settings(model)
    results = []
    work = [(spec, compact) for spec in load(names) for _ in range(runs)
            for compact in ((False, True) if context_pair and spec.get("kind", "task") == "chat" else (False,))]
    print(f"{'task':<26} {'mode':<17} {'result':<6} {'time':>6} {'steps':>5} {'tools':>5} "
          f"{'errors':>6} {'cache':>6}  why")
    with concurrent.futures.ThreadPoolExecutor(max(1, jobs)) as pool:
        for result in pool.map(lambda item: run_one(item[0], settings, compact_between_turns=item[1], app=app,
                                                    keep=Path(keep) if keep else None), work):
            results.append(result)
            cache = f"{result['cached_tokens'] / result['prompt_tokens']:.0%}" if result["prompt_tokens"] else "-"
            print(f"{result['name'] + (' (holdout)' if result['holdout'] else ''):<26} {result['mode']:<17} "
                  f"{'PASS' if result['passed'] else 'FAIL':<6} {result['seconds']:>5}s {result['steps']:>5} "
                  f"{result['tool_calls']:>5} {result['tool_errors']:>6} {cache:>6}  "
                  f"{'' if result['passed'] else result['why'][:300] + ' (kept in ' + result['folder'] + ')'}",
                  flush=True)
    if runs > 1:
        print()
        for name in dict.fromkeys(r["name"] for r in results):
            mine = [r for r in results if r["name"] == name]
            print(f"{name:<26} {sum(r['passed'] for r in mine)}/{len(mine)} passed; median "
                  f"{statistics.median(r['seconds'] for r in mine):.0f} s, {statistics.median(r['steps'] for r in mine):.0f} "
                  f"steps, {statistics.median(r['tool_errors'] for r in mine):.0f} errors")
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed}/{len(results)} passed")
    if report:
        Path(report).write_text(json.dumps(results, indent=2), encoding="utf-8")
