"""One copy per user: a named Windows mutex held for the life of the process."""
from __future__ import annotations

import sys

_handles = []  # keep mutex handles alive until the process exits


def already_running(mutex_name):
    """True if another process already holds `mutex_name` (e.g. "Local\\BinformationGui")."""
    if sys.platform != "win32":
        return False
    import ctypes
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)
    _handles.append(handle)
    return ctypes.windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS
