"""Helpers for the load / validate / save pattern each app's own config module follows."""
from __future__ import annotations

import sys
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib


class ConfigError(Exception):
    """A problem with the user's config. The message is shown to the user as-is."""


def load_toml(path, example_name="config.example.toml"):
    """Read a TOML file into a dict, turning missing files and syntax errors into ConfigError."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Config file not found: {p}\nCopy {example_name} to config.toml and edit it.")
    try:
        return tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"Could not parse {p}: {e}")


def write_text_atomic(path, text):
    """Write UTF-8 text (no BOM) via a temp file, creating the folder if needed."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    tmp.replace(p)
