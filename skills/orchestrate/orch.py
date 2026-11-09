#!/usr/bin/env python3
"""orch.py - board helper for the orchestrator team.

Usage: python orch.py <command> <run_dir> [args]
run_dir is the project's .orchestra folder; the project root is its parent.
"""
import argparse
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "templates")

STATUSES = ("todo", "working", "to-test", "testing", "passed", "failed", "needs-approval", "blocked")
HOLDING = {"working", "to-test", "testing", "failed", "needs-approval"}  # keep resource locks
OCCUPYING = {"working", "failed", "needs-approval"}  # count against `workers`


MAX_LINES = 20
MAX_LINE_CHARS = 300  # one huge line must not blow the token cap
MAX_CHECK_TIMEOUT_S = 570  # Claude Code's Bash tool stops at 600 s; give up before it does
GLOB_CHARS = set("*?[")
FAIL_LINE = re.compile(r"(?i)\b(fail|failed|error|not ok)\b|\u2717")
GIT_BASH = r"C:\Program Files\Git\bin\bash.exe"


class OrchError(Exception):
    pass


# ---------- storage ----------

def _read_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise OrchError(f"{what} not found: {path}")
    except json.JSONDecodeError as e:
        raise OrchError(f"{what} is not valid JSON ({path}): {e.msg} at line {e.lineno}")


def load_board(rd):
    board = _read_json(os.path.join(rd, "board.json"), "board")
    if not isinstance(board, dict) or not isinstance(board.get("tasks"), list):
        raise OrchError("board.json must be an object with a 'tasks' list")
    return board


def save_board(rd, board):
    fd, tmp = tempfile.mkstemp(dir=rd, prefix=".board-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(board, f, indent=2)
        f.write("\n")
    # On Windows, replace fails while another process (e.g. a tester's `check`) has the
    # board open for reading. Readers are brief, so retry for up to ~5 s.
    for attempt in range(100):
        try:
            os.replace(tmp, os.path.join(rd, "board.json"))
            return
        except PermissionError:
            if attempt == 99:
                os.remove(tmp)
                raise OrchError("board.json is locked by another process; try again")
            time.sleep(0.05)


def load_config(rd):
    return _read_json(os.path.join(rd, "config.json"), "config")


def find_task(board, tid):
    for t in board["tasks"]:
        if t["id"] == tid:
            return t
    raise OrchError(f"unknown task id: {tid}")


def _split(value):
    return [v.strip() for v in value.split(",") if v.strip()] if value else []


# ---------- scheduling ----------

def _clean_path(path):
    """Normalise a repo path: forward slashes, no `.`/`..`/`./` noise, no trailing slash."""
    p = posixpath.normpath(path.replace("\\", "/"))
    return "" if p == "." else p


def _segments(path):
    # casefold: Windows paths are case-insensitive, and over-locking is the safe side
    return [p for p in _clean_path(path).casefold().split("/") if p]


def normalise_resource(res, root):
    """Make a resource canonical for storage; reject globs; make absolute file paths repo-relative."""
    if not res.startswith("file:"):
        return res
    path = res[5:]
    if GLOB_CHARS & set(path):
        raise OrchError(f"glob not supported in resource {res}: list the files or their folder")
    if os.path.isabs(path):
        rel = os.path.relpath(path, root)
        if not rel.startswith(".."):
            path = rel
    return "file:" + _clean_path(path)


def conflicts(a, b):
    """True if resources a and b can't be held by two running tasks at once."""
    if a.startswith("file:") and b.startswith("file:"):
        sa, sb = _segments(a[5:]), _segments(b[5:])
        n = min(len(sa), len(sb))
        return sa[:n] == sb[:n]
    return a == b


def _clashes(task, held):
    return any(conflicts(r, h) for r in task["resources"] for h in held)


# ---------- commands ----------

def cmd_init(a):
    rd = a.run_dir
    if os.path.exists(os.path.join(rd, "board.json")):
        raise OrchError(f"already initialised: {rd}")
    for sub in ("briefs", "reports"):
        os.makedirs(os.path.join(rd, sub), exist_ok=True)
    shutil.copyfile(os.path.join(TEMPLATES, "config.json"), os.path.join(rd, "config.json"))
    shutil.copyfile(os.path.join(TEMPLATES, "gotchas.md"), os.path.join(rd, "gotchas.md"))
    with open(os.path.join(rd, ".gitignore"), "w", encoding="utf-8") as f:
        f.write("*\n")
    save_board(rd, {"tasks": []})


def cmd_add(a):
    board = load_board(a.run_dir)
    ids = {t["id"] for t in board["tasks"]}
    if a.id in ids:
        raise OrchError(f"duplicate task id: {a.id}")
    depends = _split(a.depends)
    for d in depends:
        if d not in ids:
            raise OrchError(f"unknown dependency {d} (add dependencies first)")
    root = _project_root(a.run_dir)
    board["tasks"].append({
        "id": a.id, "title": a.title, "status": "todo", "depends": depends,
        "resources": [normalise_resource(r, root) for r in _split(a.resources)],
        "check": a.check, "attempts": 0, "tokens": 0,
    })
    save_board(a.run_dir, board)


def _project_root(rd):
    return os.path.dirname(os.path.abspath(rd))


def _verdict_path(rd, tid):
    return os.path.join(rd, "checks", f"{tid}.txt")


def cmd_status(a):
    if a.status not in STATUSES:
        raise OrchError(f"unknown status {a.status} (one of: {', '.join(STATUSES)})")
    board = load_board(a.run_dir)
    task = find_task(board, a.id)
    verdict_file = _verdict_path(a.run_dir, a.id)
    if a.status == "passed":
        # Only a PASS recorded by `check` itself may mark a task passed, never a model's say-so.
        try:
            with open(verdict_file, encoding="utf-8") as f:
                last = f.readline().strip()
        except FileNotFoundError:
            last = "none"
        if last != "PASS":
            raise OrchError(f"{a.id} cannot be passed: last check was {last}; run `check` first")
    elif a.status in ("todo", "working", "to-test", "testing") and os.path.exists(verdict_file):
        os.remove(verdict_file)  # the work changed, so any earlier verdict is stale
    task["status"] = a.status
    save_board(a.run_dir, board)


def cmd_fail(a):
    cfg = load_config(a.run_dir)
    board = load_board(a.run_dir)
    t = find_task(board, a.id)
    t["attempts"] += 1
    t["status"] = "failed"
    save_board(a.run_dir, board)
    print("retry" if t["attempts"] < cfg["max_attempts"] else "escalate")


def cmd_tokens(a):
    board = load_board(a.run_dir)
    find_task(board, a.id)["tokens"] += a.n
    save_board(a.run_dir, board)


def cmd_ready(a):
    cfg = load_config(a.run_dir)
    tasks = load_board(a.run_dir)["tasks"]
    status = {t["id"]: t["status"] for t in tasks}
    held = [r for t in tasks if t["status"] in HOLDING for r in t["resources"]]
    room = cfg["workers"] - sum(t["status"] in OCCUPYING for t in tasks)
    picked = []
    for t in tasks:
        if len(picked) >= room:
            break
        if t["status"] != "todo" or any(status[d] != "passed" for d in t["depends"]):
            continue
        if _clashes(t, held):
            continue
        picked.append(t["id"])
        held.extend(t["resources"])
    for tid in picked:
        print(tid)
    todo = [t["id"] for t in tasks if t["status"] == "todo"]
    if not picked and todo and not any(t["status"] in HOLDING for t in tasks):
        print("STUCK: " + ",".join(todo), file=sys.stderr)
        return 2
    return 0


def cmd_next_tests(a):
    cfg = load_config(a.run_dir)
    tasks = load_board(a.run_dir)["tasks"]
    room = max(0, cfg["max_testers"] - sum(t["status"] == "testing" for t in tasks))
    for tid in [t["id"] for t in tasks if t["status"] == "to-test"][:room]:
        print(tid)


def _shell(cfg):
    shell = cfg.get("shell", "auto")
    if shell == "auto":
        return GIT_BASH if os.path.isfile(GIT_BASH) else "bash"
    return shell


def _kill_tree(proc):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, 9)


def effective_timeout(cfg):
    return min(cfg["check_timeout_s"], MAX_CHECK_TIMEOUT_S)


def _clip(line):
    return line if len(line) <= MAX_LINE_CHARS else line[:MAX_LINE_CHARS] + "..."


def cmd_check(a):
    cfg = load_config(a.run_dir)
    task = find_task(load_board(a.run_dir), a.id)
    timeout = effective_timeout(cfg)
    kw = {"start_new_session": True} if os.name != "nt" else {}
    # Output goes to a file, not a pipe: a background process the check leaves running
    # (e.g. `kubectl port-forward &`) would hold a pipe open and hang us.
    fd, out_path = tempfile.mkstemp(prefix="orch-check-", suffix=".log")
    try:
        with os.fdopen(fd, "wb") as out_file:
            try:
                proc = subprocess.Popen([_shell(cfg), "-c", task["check"]], cwd=_project_root(a.run_dir),
                                        stdout=out_file, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, **kw)
            except OSError as e:
                raise OrchError(f"cannot start shell {_shell(cfg)}: {e}")
            try:
                proc.wait(timeout=timeout)
                verdict = "PASS" if proc.returncode == 0 else f"FAIL (exit {proc.returncode})"
            except subprocess.TimeoutExpired:
                _kill_tree(proc)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
                verdict = f"FAIL (timed out after {timeout}s)"
        with open(out_path, "rb") as f:
            out = f.read().decode("utf-8", errors="replace").splitlines()
    finally:
        try:
            os.remove(out_path)
        except OSError:
            pass  # an orphaned background process may still hold it; the OS temp dir cleans up
    os.makedirs(os.path.join(a.run_dir, "checks"), exist_ok=True)
    with open(_verdict_path(a.run_dir, a.id), "w", encoding="utf-8") as f:
        f.write(verdict + "\n")
    print(verdict)
    if verdict == "PASS":
        return 0
    failing = [line for line in out if FAIL_LINE.search(line)]
    for line in (failing[:MAX_LINES] if failing else out[-MAX_LINES:]):
        print(_clip(line))
    return 1


def cmd_gotchas(a):
    wanted = {t.lower() for t in a.tags}
    path = os.path.join(a.run_dir, "gotchas.md")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        raise OrchError(f"gotchas file not found: {path}")
    for line in text.splitlines():
        m = re.match(r"\s*-\s*\[([^\]]*)\]", line)
        if m and wanted & {t.strip().lower() for t in m.group(1).split(",")}:
            print(line.strip())


def cmd_show(a):
    board = load_board(a.run_dir)
    for t in board["tasks"]:
        print(f"{t['id']}  {t['status']}  attempts={t['attempts']}  tokens={t['tokens']}  {t['title']}")
    print(f"total tokens: {sum(t['tokens'] for t in board['tasks'])}")


# ---------- CLI ----------

def build_parser():
    p = argparse.ArgumentParser(prog="orch.py", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def command(name, fn):
        sp = sub.add_parser(name)
        sp.add_argument("run_dir")
        sp.set_defaults(fn=fn)
        return sp

    command("init", cmd_init)
    sp = command("add", cmd_add)
    sp.add_argument("--id", required=True)
    sp.add_argument("--title", required=True)
    sp.add_argument("--depends", default="")
    sp.add_argument("--resources", default="")
    sp.add_argument("--check", required=True)
    sp = command("status", cmd_status)
    sp.add_argument("id")
    sp.add_argument("status")
    sp = command("fail", cmd_fail)
    sp.add_argument("id")
    sp = command("tokens", cmd_tokens)
    sp.add_argument("id")
    sp.add_argument("n", type=int)
    command("show", cmd_show)
    command("ready", cmd_ready)
    command("next-tests", cmd_next_tests)
    sp = command("check", cmd_check)
    sp.add_argument("id")
    sp = command("gotchas", cmd_gotchas)
    sp.add_argument("tags", nargs="+")
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args) or 0
    except OrchError as e:
        print(f"orch: {e}", file=sys.stderr)
        return 1
    except (KeyError, TypeError) as e:
        print(f"orch: malformed board or config: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
