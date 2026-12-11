"""The per-environment manifest file, fern.toml."""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import tomli_w

MANIFEST_NAME = "fern.toml"


class ManifestError(Exception):
    pass


@dataclass
class InstalledMod:
    slug: str
    name: str
    source: str
    project_id: str
    version_id: str
    version: str
    filename: str
    url: str | None = None
    sha1: str | None = None
    sha256: str | None = None
    published: str = ""
    pinned: bool = False
    disabled: bool = False  # file renamed to *.jar.disabled so the game skips it
    dependency: bool = False  # installed automatically as someone's dependency
    depends_on: list[str] = field(default_factory=list)  # project ids

    @classmethod
    def from_dict(cls, data: dict) -> "InstalledMod":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, [], False, "")}

    @property
    def disk_name(self) -> str:
        return self.filename + ".disabled" if self.disabled else self.filename


@dataclass
class Manifest:
    path: Path
    name: str
    minecraft: str
    loader: str
    mods_dir: str = "mods"
    side: str | None = None  # "client" / "server" for mod environments; None = both
    mods: list[InstalledMod] = field(default_factory=list)

    @property
    def root(self) -> Path:
        return self.path.parent

    @property
    def mods_path(self) -> Path:
        return self.root / self.mods_dir

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        try:
            data = tomllib.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            raise ManifestError(f"{path} が見つかりません。`fern init` で作成してください。") from None
        except tomllib.TOMLDecodeError as e:
            raise ManifestError(f"{path} の読み込みに失敗しました: {e}") from None
        env = data.get("environment", {})
        try:
            m = cls(
                path=path,
                name=env.get("name", path.parent.name),
                minecraft=env["minecraft"],
                loader=env["loader"],
                mods_dir=env.get("mods_dir", "mods"),
                side=env.get("side") or None,
            )
        except KeyError as e:
            raise ManifestError(f"{path}: [environment] に {e.args[0]} がありません") from None
        m.mods = [InstalledMod.from_dict(d) for d in data.get("mods", [])]
        return m

    def save(self) -> None:
        self.mods.sort(key=lambda m: m.name.lower())
        env = {"name": self.name, "minecraft": self.minecraft, "loader": self.loader, "mods_dir": self.mods_dir}
        if self.side:
            env["side"] = self.side
        data = {
            "environment": env,
            "mods": [m.to_dict() for m in self.mods],
        }
        tmp = self.path.with_suffix(".toml.tmp")
        tmp.write_text(tomli_w.dumps(data), "utf-8")
        tmp.replace(self.path)

    def find(self, key: str) -> InstalledMod | None:
        key_l = key.lower()
        for m in self.mods:
            if key_l in (m.slug.lower(), m.project_id.lower(), m.name.lower(), m.filename.lower()):
                return m
        return None

    def by_project(self, project_id: str) -> InstalledMod | None:
        return next((m for m in self.mods if m.project_id == project_id), None)


def find_manifest(start: Path) -> Path | None:
    for d in (start, *start.parents):
        p = d / MANIFEST_NAME
        if p.exists():
            return p
    return None
