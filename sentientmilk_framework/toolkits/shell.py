"""Shell: run commands. A command still running after WAIT seconds is not stopped: it goes on as a
background job, so the model gets control back without guessing durations (it cannot know a
download is slow, and asked for longer waits it always does), and gets a note when the job ends.
A model that needs the result waits for it with shell_output(wait=...); in a turn of an app that
calls back (its end starts a new turn) it waits briefly and is told to end its turn instead."""

import functools
import logging
import os
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import MESSAGE_FROM_USER, STOPPED_BY_USER, ToolContext, ToolError, Toolkit, cap, tool
from .files import cwd as working_folder
from .files import resolve

logger = logging.getLogger(__name__)

WAIT = 30  # seconds a command (or an MCP call) has before it goes on as a job: it is not stopped
QUIET = 10  # seconds without new output after which shell_output says so: slow or stuck is hers to judge
WORKING = ("queued", "working", "input_required")  # a run in these reads a note at its next step
OUTPUT_LINES = 200
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def shell_name(setting: str) -> str:
    return setting or ("powershell" if os.name == "nt" else "bash")


@functools.lru_cache
def scripts_off(name: str) -> bool:
    """PowerShell runs no script files here (Windows' execution policy, Restricted unless the user changed it)."""
    if name not in ("powershell", "pwsh") or os.name != "nt":
        return False
    try:
        policy = subprocess.run([name, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "Get-ExecutionPolicy"],
                                capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return False
    return policy in ("Restricted", "AllSigned")


def label(setting: str) -> str:
    """The shell as the model is told of it."""
    name = shell_name(setting)
    notes = []
    if name in ("powershell", "pwsh"):
        notes.append("it has no << heredocs: that text goes in stdin")
        # A log's 20:00 +0000 came out as 21:00 and was told as UTC (1 run of 4).
        notes.append("its [datetime] silently turns a time that names its zone into this computer's time; "
                     "[datetimeoffset] keeps it as written")
    if scripts_off(name):
        notes.append("it may not run script files here: a program that comes as a .ps1 and a .cmd, as npm and npx do, "
                     "is called by its .cmd name, e.g. npm.cmd test")
    return {"powershell": "Windows PowerShell 5.1", "pwsh": "PowerShell 7", "cmd": "cmd.exe"}.get(name, name) + (
        f" ({'; '.join(notes)})" if notes else "")


def command_line(setting: str, command: str) -> list:
    name = shell_name(setting)
    if name in ("powershell", "pwsh"):
        # PowerShell 5.1 writes in the console code page unless told otherwise.
        prefix = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $ProgressPreference = 'SilentlyContinue'; "
        if name == "powershell":  # UTF-8 where PowerShell 7 has it: it piped "?" for Cyrillic, > wrote UTF-16
            prefix += ("$OutputEncoding = New-Object System.Text.UTF8Encoding $false; $PSDefaultParameterValues = "
                       "@{'Out-File:Encoding' = 'utf8'; 'Get-Content:Encoding' = 'utf8'}; ")
        # Its own exit code is 1 for any failure, and `2>&1` makes a program's stderr lines errors: a program
        # that exits 0 with a warning "failed". The last program's own exit code says how it went. Set, not `exit`:
        # that drops a table PowerShell still holds back (dir | select Name, Length; python x.py showed no files).
        suffix = ("\n$ok = $?; if ($LASTEXITCODE -is [int]) { $host.SetShouldExit($LASTEXITCODE) } "
                  "elseif (-not $ok) { $host.SetShouldExit(1) }")
        return ["powershell.exe" if name == "powershell" else "pwsh", "-NoLogo", "-NoProfile", "-NonInteractive",
                "-Command", prefix + command + suffix]
    if name == "cmd":
        return ["cmd.exe", "/d", "/s", "/c", command]
    return [name, "-c", command]


def _popen(command: list, folder: Path, **kwargs) -> subprocess.Popen:
    # Output goes to a file, where Python writes the old code page (a crash on "┌" or Cyrillic) and only once a
    # buffer is full (a job seems to do nothing): this has it write as it does in a terminal.
    environment = {"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", **os.environ}
    return subprocess.Popen(command, cwd=folder, stderr=subprocess.STDOUT, env=environment,
                            creationflags=_NO_WINDOW, start_new_session=os.name != "nt", **kwargs)


def kill_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True,
                       creationflags=_NO_WINDOW)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def _folder(ctx: ToolContext, folder: str) -> Path:
    path = resolve(ctx, folder) if folder else working_folder(ctx)
    if not path.is_dir():
        raise ToolError(f"{path} is not a folder.")
    return path


def _whole(command: str, stdin: str) -> str:
    return f"{command}\n{stdin}" if stdin else command


def _seen(_brain, _run, arguments: dict) -> dict:
    """What a program is given to run is part of the command for the rules and the user's approval."""
    shown = {key: value for key, value in arguments.items() if key != "stdin"}
    return {**shown, "command": _whole(str(arguments.get("command") or ""), str(arguments.get("stdin") or ""))}


@tool(rule_arg="command", seen=_seen, args={
    "command": "The command line, in the shell named above.",
    "stdin": "Text for the command to read as its input, taken as it is, with nothing to quote or escape: the way "
             "to run code of more than a few plain words (command: python -, stdin: the code).",
    "cwd": "Folder to run in (default: the working folder).",
    "timeout": f"Seconds to wait for it, at most {WAIT}; still running then, it goes on as a background job.",
    "background": "Start it as a job and return at once: for servers, watchers and anything you know is long."})
def shell_run(ctx: ToolContext, command: str, stdin: str = "", cwd: str = "", timeout: int = WAIT,
              background: bool = False):
    """Run a command in {shell}. Output (stdout and stderr together, so no 2>&1) comes back with the exit
    code; a command still running after timeout goes on as a background job, so you can work on while it runs.
    No shell state carries over between calls: pass cwd instead of cd, and set variables in the same command.
    Prefer files_read/files_search/files_edit over cat, grep and sed, and the app's own tools for the screen
    and windows (when you have them) over a command that captures or reads the screen. Change files with
    files_write and files_edit, not with commands (Set-Content, Out-File, >, WriteAllText): the user can take
    their changes back by returning to an earlier message, but not a command's."""
    if not command.strip():
        raise ToolError("command is empty.")
    folder = _folder(ctx, cwd)
    whole = _whole(command, stdin)
    same = next((job for job in ctx.store.jobs(ctx.app, time.time(), limit=1000) if job["status"] == "running"
                 and job["command"].strip() == whole.strip() and os.path.normcase(job["cwd"] or "")
                 == os.path.normcase(str(folder))), None)
    if same:  # seen twice in a row: the same download started again while the first still ran
        raise ToolError(f"Not started: job {same['id']} runs this same command in this folder already (for "
                        f"{int(time.time() - same['started'])} s). Read it with shell_output(job={same['id']}); to "
                        f"start it afresh, stop it first with shell_stop(job={same['id']}).")
    line = command_line(ctx.brain.config.values()["shell"], command)
    log = ctx.run_dir() / f"job-{time.time_ns()}.log"  # a file, not a pipe: the command may outlive the call
    output = open(log, "wb")
    try:
        with tempfile.TemporaryFile() as given:
            given.write(stdin.encode("utf-8"))
            given.seek(0)
            process = _popen(line, folder, stdout=output, stdin=given if stdin else subprocess.DEVNULL)
    except OSError as exc:
        output.close()
        raise ToolError(f"Could not start the shell: {exc}")
    if background:
        job = _keep_as_job(ctx, whole, folder, log, process, output)
        if ctx.called_back:
            return (f"Started job {job}; you are called back when it ends (a new turn, with its last lines). End "
                    f"your turn now unless you have other work meanwhile: do not wait for it. shell_output(job={job}) "
                    "shows its output so far.")
        return f"Started job {job}. Read its output with shell_output(job={job}); you get a note when it ends."
    timeout = max(1, min(int(timeout or WAIT), WAIT))
    deadline = time.monotonic() + timeout
    while True:
        try:
            code = process.wait(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            pass
        if ctx.attention.stopped.is_set():  # the user stopped her: the command ends with her
            kill_tree(process)
            output.close()
            so_far = "\n".join(_lines(str(log))[-40:])
            _drop(log)
            return cap(ctx, f"[stopped: {STOPPED_BY_USER} The command was ended.]\n{so_far}".rstrip(), "shell")
        if ctx.attention.woken.is_set() or time.monotonic() >= deadline:
            why = MESSAGE_FROM_USER if ctx.attention.woken.is_set() else f"Still running after {timeout} s."
            job = _keep_as_job(ctx, whole, folder, log, process, output)
            so_far = "\n".join(_lines(str(log))[-40:])
            if ctx.called_back:
                return cap(ctx, f"[{why} It goes on as background job {job}, and you are called back when it ends "
                                f"(a new turn, with its last lines). End your turn now and tell the user it runs, "
                                f"unless you have other work meanwhile: do not wait for it. "
                                f"shell_output(job={job}) shows its output so far, shell_stop(job={job}) stops it."
                                f"]\n{so_far}".rstrip(), "shell")
            return cap(ctx, f"[{why} It goes on as background job {job}. You get a note "
                            f"when it ends; shell_output(job={job}) shows its output (wait=... waits for the end), "
                            f"shell_stop(job={job}) stops it. "
                            f"Work on meanwhile, or tell the user it is running.]\n{so_far}".rstrip(), "shell")
    output.close()
    text = "\n".join(_lines(str(log)))
    _drop(log)
    return cap(ctx, f"[exit code {code}]\n{text}".rstrip(), "shell")


def _drop(log: Path) -> None:
    """A log nobody reads again. A process the command left behind may still hold it (Windows refuses with
    WinError 32): it then stays in the run's folder."""
    try:
        log.unlink(missing_ok=True)
    except OSError:
        pass


def _keep_as_job(ctx: ToolContext, command: str, folder: Path, log: Path, process: subprocess.Popen,
                 output) -> int:
    """Track a running command as a job: it can be read and stopped, and its end leaves a note."""
    job = ctx.store.add_job(ctx.run["id"], ctx.app, ctx.session, command, str(folder), str(log))
    ctx.store.update_job(job, pid=process.pid)
    ctx.brain.jobs[job] = process
    threading.Thread(target=_watch, args=(ctx.brain, job, process, output), name=f"job-{job}",
                     daemon=True).start()
    return job


def _watch(brain, job: int, process: subprocess.Popen, output) -> None:
    code = process.wait()
    output.close()
    job_ended(brain, job, code)


def job_ended(brain, job: int, code: int) -> None:
    """A job is over (a command, or an MCP call that went on in the background): her note, and a callback."""
    record = brain.store.job(job)
    stopped = record["status"] == "stopping"
    brain.store.update_job(job, status="stopped" if stopped else "finished", exit_code=code, ended=time.time())
    brain.jobs.pop(job, None)
    if job in brain.quiet_jobs:
        brain.quiet_jobs.discard(job)
        return
    tail = "\n".join(_lines(record["log"])[-15:])
    app, session = record["app"], record["session"]
    note = brain.note(app, session, f"Background job {job} {'was stopped' if stopped else f'finished with exit code {code}'}: "
                                    f"{record['command']}\nLast lines:\n{tail}")
    # A run of hers still working in the session reads the note at its next step: the app calls her back
    # (a new turn) only if no step of hers came after the note by the time that run ends.
    for run in brain.store.runs(app, statuses=WORKING, session=session):
        while brain.store.run(run["id"])["status"] in WORKING and not brain.stopping.is_set():
            time.sleep(0.5)
    if brain.stopping.is_set() or brain.store.events(app, session, after=note["id"], types=("assistant",)):
        return
    brain.notify(app, session, "job.finished", {"job": job, "exit_code": code, "command": record["command"]})


def _lines(path: str) -> list:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").splitlines()
    except OSError:
        return []


def last_line(path: str) -> str:
    """A job's newest non-empty output line, read from the end of its log (which may be long)."""
    try:
        with open(path, "rb") as log:
            log.seek(0, os.SEEK_END)
            log.seek(max(0, log.tell() - 4096))
            tail = log.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    return next((line.strip() for line in reversed(tail.splitlines()) if line.strip()), "")[:300]


def _job(ctx: ToolContext, job: int) -> dict:
    record = ctx.store.job(int(job))
    if not record or record["app"] != ctx.app:
        raise ToolError(f"There is no job {job}.")
    return record


@tool(readonly=True, args={"job": "Job id from shell_run.", "since": "Skip this many lines (to read only new ones).",
                            "wait": "Seconds to wait for the job to end first; 0 reads at once."})
def shell_output(ctx: ToolContext, job: int, since: int = 0, wait: int = 0):
    """Output of a background job so far, and whether it is still running."""
    record = _job(ctx, job)
    deadline = time.time() + ctx.wait_limit(max(0, int(wait or 0)))
    woke = ""
    while record["status"] in ("running", "stopping") and time.time() < deadline:
        if ctx.pause(0.5):
            woke = ctx.interruption()
            break
        record = _job(ctx, job)
    lines = _lines(record["log"])
    start = max(0, int(since or 0))
    shown = lines[start:start + OUTPUT_LINES]
    status = record["status"] + (f", exit code {record['exit_code']}" if record["exit_code"] is not None else "")
    footer = f"[lines {start + 1}-{start + len(shown)} of {len(lines)}; job {job} is {status}]"
    quiet = _quiet(record)
    if quiet >= QUIET:
        footer += f" No new output for {_seconds(quiet)}."
    if woke:
        footer += f" Stopped waiting: {woke}"
    elif ctx.called_back and record["status"] == "running" and wait:
        footer += (" Do not wait for it: you are called back when it ends. End your turn now unless you have "
                   "other work meanwhile.")
    if start + len(shown) < len(lines):
        footer += f" More with since={start + len(shown)}."
    return cap(ctx, "\n".join(shown + [footer]), "job")


@tool(readonly=False, policy="auto", args={"job": "Job id from shell_run."})
def shell_stop(ctx: ToolContext, job: int):
    """Stop a background job and everything it started."""
    return stop(ctx.brain, _job(ctx, job))


def _quiet(record: dict) -> float:
    """Seconds a running job has written nothing."""
    if record["status"] != "running":
        return 0.0
    try:
        return time.time() - Path(record["log"]).stat().st_mtime
    except OSError:
        return time.time() - record["started"]


def _seconds(seconds: float) -> str:
    return f"{int(seconds)} s" if seconds < 120 else f"{int(seconds // 60)} min"


def stop(brain, record: dict, quiet: bool = False) -> str:
    """Stop a running job and everything it started (her tool, and the app's stop button). ``quiet``: its end
    leaves no note and tells nobody (a return to before it started)."""
    process = brain.jobs.get(record["id"])
    if record["status"] != "running" or process is None:
        return f"Job {record['id']} is not running ({record['status']})."
    if quiet:
        brain.quiet_jobs.add(record["id"])
    brain.store.update_job(record["id"], status="stopping")
    process.cancel() if hasattr(process, "cancel") else kill_tree(process)  # an MCP call, or a process
    return f"Stopped job {record['id']}."


TOOLKIT = Toolkit("shell", "Run commands on the user's computer.", [shell_run, shell_output, shell_stop])
