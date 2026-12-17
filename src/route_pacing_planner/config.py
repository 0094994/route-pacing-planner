"""Optional defaults from config.toml. The app works without one."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .shared.config import ConfigError, load_toml
from .shared.paths import default_config_path

from .pacing import FADE_PER_KM

APP_DIR = "RoutePacingPlanner"


@dataclass
class Config:
    fade_percent_per_km: float = FADE_PER_KM * 100
    split_km: float = 10.0


def load_config(path=None):
    path = Path(path) if path else default_config_path(APP_DIR, Path(__file__).resolve().parents[2])
    if not path.exists():
        return Config()
    data, config = load_toml(path), Config()
    for name, low, high in (("fade_percent_per_km", 0, 5), ("split_km", 0.05, 1000)):
        if name in data:
            value = data[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise ConfigError(f"{name} in {path} should be a number from {low} to {high}.")
            setattr(config, name, float(value))
    return config
