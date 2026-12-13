"""User-wide configuration (~/.config/fern/config.toml)."""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

import tomli_w


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "fern" / "config.toml"


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "fern"


@dataclass
class Config:
    curseforge_api_key: str | None = None
    allow_prerelease: bool = False
    auto_update: bool = False  # standalone binary: install new Fern releases at TUI start
    language: str | None = None  # "ja" / "en"; None = follow the OS locale
    server_memory: str | None = None  # `fern server start`: -Xms / -Xmx, e.g. "4G"

    @classmethod
    def load(cls) -> Config:
        cfg = cls()
        path = config_path()
        if path.exists():
            data = tomllib.loads(path.read_text("utf-8"))
            cfg.curseforge_api_key = data.get("curseforge_api_key") or None
            cfg.allow_prerelease = bool(data.get("allow_prerelease", False))
            cfg.auto_update = bool(data.get("auto_update", False))
            cfg.language = data.get("language") if data.get("language") in ("ja", "en") else None
            cfg.server_memory = data.get("server_memory") or None
        env_key = os.environ.get("FERN_CURSEFORGE_API_KEY") or os.environ.get("CURSEFORGE_API_KEY")
        if env_key:
            cfg.curseforge_api_key = env_key
        return cfg

    def save(self) -> Path:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data: dict = {"allow_prerelease": self.allow_prerelease, "auto_update": self.auto_update}
        if self.curseforge_api_key:
            data["curseforge_api_key"] = self.curseforge_api_key
        if self.language:
            data["language"] = self.language
        if self.server_memory:
            data["server_memory"] = self.server_memory
        path.write_text(tomli_w.dumps(data), "utf-8")
        path.chmod(0o600)
        return path
