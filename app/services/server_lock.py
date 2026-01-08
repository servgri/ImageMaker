import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

LOCK_PATH = Path(__file__).resolve().parent.parent.parent / "data" / ".server.lock"


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_server_lock() -> None:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_PATH.exists():
        try:
            old_pid = int(LOCK_PATH.read_text(encoding="utf-8").strip())
        except ValueError:
            old_pid = 0
        if _pid_alive(old_pid):
            logger.error("ImageStudio already running (pid %s)", old_pid)
            sys.exit(1)
    LOCK_PATH.write_text(str(os.getpid()), encoding="utf-8")


def release_server_lock() -> None:
    if not LOCK_PATH.exists():
        return
    try:
        if int(LOCK_PATH.read_text(encoding="utf-8").strip()) == os.getpid():
            LOCK_PATH.unlink(missing_ok=True)
    except ValueError:
        LOCK_PATH.unlink(missing_ok=True)
