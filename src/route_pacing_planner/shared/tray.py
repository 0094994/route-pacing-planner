"""System-tray icon wrapper (pystray) plus a dispatcher that runs tray callbacks on the
Tk thread, since tkinter must only be touched from the thread that created it.

Typical use with a Tk window:
    disp = Dispatcher()
    tray = Tray("binformation", "Binformation", image, [
        MenuEntry("Open", show, default=True),
        MenuEntry("Quit", quit_app),
    ], dispatcher=disp)
    tray.start()                 # runs detached alongside Tk
    disp.attach(root)            # pumps queued callbacks on the Tk thread
Without Tk, pass dispatcher=None and call tray.run() to block on the tray loop.
"""
from __future__ import annotations

import queue
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class MenuEntry:
    label: str
    action: Optional[Callable[[], None]] = None   # None + label "-" makes a separator
    default: bool = False                          # default = what a left-click does
    checked: Optional[Callable[[], bool]] = None


SEPARATOR = MenuEntry("-")


class Dispatcher:
    """Queue of callables posted from other threads and executed on the Tk thread."""

    def __init__(self, interval_ms=200):
        self.jobs = queue.Queue()
        self.interval_ms = interval_ms
        self._root = None

    def post(self, fn):
        self.jobs.put(fn)

    def pump(self):
        """Run every queued callable now (on the calling thread)."""
        try:
            while True:
                self.jobs.get_nowait()()
        except queue.Empty:
            pass

    def attach(self, root):
        self._root = root
        self._tick()

    def _tick(self):
        self.pump()
        if self._root is not None:
            self._root.after(self.interval_ms, self._tick)


class Tray:
    def __init__(self, name, title, image, entries, dispatcher=None):
        self.name, self.title, self.image = name, title, image
        self.entries = list(entries)
        self.dispatcher = dispatcher
        self.icon = None

    @property
    def available(self):
        try:
            import pystray  # noqa: F401
            return True
        except ImportError:
            return False

    def _build(self):
        import pystray

        def wrap(fn):
            if self.dispatcher is None:
                return lambda icon, item: fn()
            return lambda icon, item: self.dispatcher.post(fn)

        items = []
        for e in self.entries:
            if e.label == "-" and e.action is None:
                items.append(pystray.Menu.SEPARATOR)
                continue
            if e.action is None:   # a status line: shown greyed out, not clickable
                items.append(pystray.MenuItem(e.label, None, enabled=False))
                continue
            kw = {"default": e.default}
            if e.checked is not None:
                kw["checked"] = (lambda f: (lambda item: f()))(e.checked)
            items.append(pystray.MenuItem(e.label, wrap(e.action), **kw))
        self.icon = pystray.Icon(self.name, self.image, self.title, pystray.Menu(*items))
        return self.icon

    def start(self):
        """Show the icon on a background thread (use alongside a Tk mainloop)."""
        self._build().run_detached()

    def run(self):
        """Show the icon and block until stop() is called (no Tk needed)."""
        self._build().run()

    def set_image(self, image):
        self.image = image
        if self.icon is not None:
            self.icon.icon = image   # pystray's image property is called `icon`

    def set_title(self, title):
        self.title = title[:127]   # Windows tooltip limit
        if self.icon is not None:
            self.icon.title = self.title

    def refresh_menu(self):
        """Re-read every entry's `checked` state. pystray only reads it when the menu is built,
        so call this after anything that changes a tick mark."""
        if self.icon is not None:
            self.icon.update_menu()

    def stop(self):
        if self.icon is not None:
            self.icon.stop()
