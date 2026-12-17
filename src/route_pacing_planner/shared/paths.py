"""Where an app keeps its per-user files."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen():
    """True when running as a packaged exe (PyInstaller)."""
    return bool(getattr(sys, "frozen", False))


def app_data_dir(app_dir_name):
    """Per-user folder for an app's config, log and state, e.g. %APPDATA%/<app_dir_name>."""
    base = os.environ.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / app_dir_name


def default_config_path(app_dir_name, project_root=None):
    """A packaged app always uses the per-user folder. Running from source, a config.toml in
    `project_root` wins (developer convenience); otherwise the per-user folder is used too."""
    if not is_frozen() and project_root is not None:
        dev = Path(project_root) / "config.toml"
        if dev.exists():
            return dev
    return app_data_dir(app_dir_name) / "config.toml"
