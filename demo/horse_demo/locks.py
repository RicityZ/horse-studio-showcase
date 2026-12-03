"""Cross-process locks.

FileLock  — "don't run the same job twice": file holds the owner's PID; dead PID = stale lock.
SharedLock — one GPU / one YouTube IP shared by every product: `shared/gpu.lock`, `shared/youtube.lock`.
             Queue, never fail. Stale = holder PID dead or held longer than STALE_MIN.
The real net lock also has priorities (a job that must make the next post slot jumps the queue)
and a heartbeat; this demo keeps the core idea only.
"""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

STALE_MIN = 30


_threads: dict[str, threading.Lock] = {}
_guard = threading.Lock()


def _thread_lock(path: Path) -> threading.Lock:
    """Threads of one process queue here first (a PID in the file can't tell threads apart)."""
    with _guard:
        return _threads.setdefault(str(Path(path).resolve()), threading.Lock())


def _unlink(path: Path) -> None:
    """Windows refuses to delete a file another process is reading: retry briefly."""
    for _ in range(50):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.05)


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        ctypes.windll.kernel32.CloseHandle(h)
        return True
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _try_take(path: Path) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            info = json.loads(path.read_text(encoding="utf-8"))
            stale = not _alive(int(info["pid"])) or time.time() - info["t"] > STALE_MIN * 60
        except PermissionError:
            return False                                   # someone is writing it right now
        except (ValueError, KeyError, OSError):
            stale = time.time() - path.stat().st_mtime > 5 if path.exists() else True   # half-written = not stale
        if not stale:
            return False
        _unlink(path)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)   # atomic create
    except FileExistsError:
        return False
    os.write(fd, json.dumps({"pid": os.getpid(), "t": time.time()}).encode())
    os.close(fd)
    return True


class FileLock:
    def __init__(self, path: Path):
        self.path = Path(path)

    def acquire(self) -> bool:
        return _try_take(self.path)

    def release(self) -> None:
        _unlink(self.path)


@contextmanager
def shared_lock(path: Path, on_wait=None, poll: float = 0.2):
    """Wait in line for a machine-wide resource (GPU, network IP)."""
    tl = _thread_lock(path)
    told = False
    if not tl.acquire(blocking=False):
        if on_wait:
            on_wait()
            told = True
        tl.acquire()
    try:
        while not _try_take(Path(path)):              # then other processes (other products' jobs)
            if on_wait and not told:
                on_wait()
                told = True
            time.sleep(poll)
        try:
            yield
        finally:
            _unlink(Path(path))
    finally:
        tl.release()
