"""ART compilation of Android applications on demand.

Android compiles the Java/Kotlin code of applications with ART in the
background dexopt job, which uses the profiles recorded while the apps ran.
The job waits until the device is idle, which needs an Android screen that
has been off for half an hour. In Waydroid the screen never turns off:
Waydroid freezes the whole container instead, or the screen stays on. So the
job never becomes due, and the desktop runs the same compilation when the
user asks for it:

    cmd package art dexopt-packages -r bg-dexopt   (the job's reason, packages
                                                    and background priority;
                                                    progress and a job id)
    cmd package art cleanup                        (as the job does afterwards)

ART skips an application whose profile has not changed enough since it was
last compiled, so running it again is cheap.

The privileged helper starts a detached runner and returns at once. The
runner holds an exclusive lock for its lifetime and keeps its progress and
the last result in STATE, which the cache status reports.
"""

import fcntl
import json
import os
import re
import subprocess
import time
from collections import deque

LXC_ATTACH = ("/usr/bin/lxc-attach", "--clear-env", "-P", "/var/lib/waydroid/lxc", "-n", "waydroid", "--")
ART = (*LXC_ATTACH, "/system/bin/cmd", "package", "art")
STATE = "/var/lib/waydroid-desktop/dexopt.json"
LOCK = "/run/waydroid-desktop-dexopt.lock"
ACTIONS = ("status", "start", "cancel")
STAGES = {
    "Downgrading apps": "downgrade",
    "Dexopting apps (main pass)": "main",
    "Dexopting apps (supplementary pass)": "supplementary",
    "Dexopting apps": "main",
}
PROGRESS = re.compile(r"(Downgrading apps|Dexopting apps(?: \((?:main|supplementary) pass\))?): (\d{1,3})%")
JOB = re.compile(r"'pm art cancel ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})'")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
PACKAGE_LINE = re.compile(r"\[([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+)\]")
FILE_LINE = re.compile(r"DexContainerFileDexoptResult\{.*\bstatus=([A-Z_]+), dex2oatWallTimeMillis=(-?\d+), "
                       r"dex2oatCpuTimeMillis=(-?\d+), sizeBytes=(-?\d+), sizeBeforeBytes=(-?\d+)")
FINAL = re.compile(r"Final Status: ([A-Z_]+)")
FREED = re.compile(r"Freed (\d+) bytes")
# A package's outcome over its files and passes: the most severe wins.
SEVERITY = ("SKIPPED", "PERFORMED", "CANCELLED", "FAILED")
OUTCOMES = {"SKIPPED": "skipped", "PERFORMED": "performed", "CANCELLED": "cancelled", "FAILED": "failed"}


class Output:
    """Reads `cmd package art dexopt-packages` output line by line."""

    def __init__(self):
        self.job = None
        self.stage = None
        self.percent = 0
        self.packages = {}
        self.current = None
        self.final = []
        self.cpu_ms = 0
        self.compiled_bytes = 0

    def feed(self, line):
        """Returns True when the job id or the progress changed."""
        line = line.strip()
        match = PROGRESS.fullmatch(line)
        if match:
            stage, percent = STAGES[match.group(1)], min(100, int(match.group(2)))
            changed = (stage, percent) != (self.stage, self.percent)
            self.stage, self.percent = stage, percent
            return changed
        match = JOB.search(line)
        if match and not self.job:
            self.job = match.group(1)
            return True
        match = PACKAGE_LINE.fullmatch(line)
        if match:
            self.current = match.group(1)
            self.packages.setdefault(self.current, "SKIPPED")
            return False
        match = FILE_LINE.search(line)
        if match and self.current:
            status = match.group(1)
            if status in SEVERITY and SEVERITY.index(status) > SEVERITY.index(self.packages[self.current]):
                self.packages[self.current] = status
            if status == "PERFORMED":
                self.cpu_ms += max(0, int(match.group(3)))
                self.compiled_bytes += max(0, int(match.group(4)))
            return False
        match = FINAL.fullmatch(line)
        if match:
            self.final.append(match.group(1))
            self.current = None
        return False

    def summary(self):
        counts = {name: 0 for name in OUTCOMES.values()}
        for status in self.packages.values():
            counts[OUTCOMES.get(status, "skipped")] += 1
        return {
            "packages": counts,
            "performed_packages": sorted(name for name, status in self.packages.items() if status == "PERFORMED")[:50],
            "failed_packages": sorted(name for name, status in self.packages.items() if status == "FAILED")[:10],
            "dex2oat_cpu_ms": self.cpu_ms,
            "compiled_bytes": self.compiled_bytes,
        }

    @property
    def cancelled(self):
        return "CANCELLED" in self.final or any(status == "CANCELLED" for status in self.packages.values())


def read_state():
    try:
        with open(STATE, encoding="utf-8") as file:
            value = json.load(file)
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def write_state(value):
    os.makedirs(os.path.dirname(STATE), mode=0o755, exist_ok=True)
    temporary = STATE + ".tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())
    os.chmod(temporary, 0o644)
    os.replace(temporary, STATE)


def lock_held():
    """Whether a runner holds the lock (a shared lock cannot be taken)."""
    try:
        fd = os.open(LOCK, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


def status():
    """The runner's state: None before the first run. A run whose runner is
    gone without a result (the host restarted) reads as interrupted."""
    state = read_state()
    if state and state.get("state") == "running" and not lock_held():
        state = {**state, "state": "interrupted"}
    return state


def initial_state():
    return {"state": "running", "started": time.time(), "finished": None, "stage": None, "percent": 0,
            "job": None, "error": None}


def run(state, container_state):
    """The detached runner: compiles, cleans up, and records the result in
    `state`, which start() has written."""
    output = Output()
    tail = deque(maxlen=8)
    try:
        process = subprocess.Popen([*ART, "dexopt-packages", "-r", "bg-dexopt"], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        written = 0.0
        for line in process.stdout:
            if line.strip():
                tail.append(line.strip()[:300])
            if output.feed(line):
                state.update(stage=output.stage, percent=output.percent, job=output.job)
                if time.monotonic() - written >= 1 or output.percent == 100:
                    write_state(state)
                    written = time.monotonic()
        code = process.wait()
        state.update(output.summary(), stage=output.stage, percent=output.percent, job=None)
        if output.cancelled:
            state["state"] = "cancelled"
        elif code != 0 or not output.final:
            state["state"] = "failed"
            state["error"] = ("Android 在编译过程中停止了" if container_state() != "RUNNING"
                              else "编译没有完成：" + (" / ".join(tail) or f"退出码 {code}"))
        else:
            cleanup = subprocess.run([*ART, "cleanup"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, errors="replace", timeout=900)
            freed = FREED.search(cleanup.stdout)
            state["freed"] = int(freed.group(1)) if freed else None
            state["state"] = "finished"
    except Exception as exc:  # A detached runner has nowhere else to report.
        state.update(state="failed", error=f"编译没有完成：{exc}", job=None)
    state["finished"] = time.time()
    write_state(state)


def start(container_state):
    """Starts a runner unless one runs; returns at once with the state."""
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        for attempt in range(10):
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                # A runner holds the lock for minutes, a status read for a moment.
                if attempt == 9:
                    return status()
                time.sleep(0.05)
        state = initial_state()
        write_state(state)
        pid = os.fork()
        if pid == 0:
            # The runner inherits the locked descriptor and keeps it until it exits.
            try:
                os.setsid()
                if os.fork() == 0:
                    os.chdir("/")
                    null = os.open(os.devnull, os.O_RDWR)
                    for target in (0, 1, 2):
                        os.dup2(null, target)
                    run(state, container_state)
            finally:
                # Never run the helper's exit path (or flush its stdout) twice.
                os._exit(0)
        os.waitpid(pid, 0)
        return status()
    finally:
        os.close(fd)


def cancel(container_state):
    """Cancels the running compilation inside ART; the runner records it."""
    state = status()
    if not state or state.get("state") != "running":
        return state
    job = state.get("job")
    if not isinstance(job, str) or not UUID.fullmatch(job):
        raise RuntimeError("编译正在启动，请几秒后再停止")
    if container_state() != "RUNNING":
        raise RuntimeError("Android 已暂停或未运行，无法停止编译")
    result = subprocess.run([*ART, "cancel", job], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace", timeout=60)
    if result.returncode != 0 and lock_held():
        raise RuntimeError("无法停止编译：" + result.stdout.strip()[-200:])
    for _ in range(100):
        if not lock_held():
            break
        time.sleep(0.1)
    return status()


def privileged_main(argv, container_state):
    """`waydroid-desktop-berberis dexopt status|start|cancel` (root)."""
    if len(argv) != 1 or argv[0] not in ACTIONS:
        raise ValueError("用法：waydroid-desktop-berberis dexopt status|start|cancel")
    action = argv[0]
    if action == "status":
        return status()
    if action == "start":
        state = container_state()
        if state == "FROZEN":
            raise RuntimeError("Android 已暂停（没有打开的 Android 窗口时会自动暂停），请先打开 Android 桌面")
        if state != "RUNNING":
            raise RuntimeError("Android 未运行，请先启动 Android")
        return start(container_state)
    return cancel(container_state)
