"""The per-environment manifest file, fern.toml."""

import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import tomli_w
from fern.i18n import tr
from fern.models import KIND_DIRS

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
    kind: str | None = None  # "resourcepack" / "shader" / "datapack"; None = a mod or plugin

    @classmethod
    def from_dict(cls, data: dict) -> InstalledMod:
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, [], False, "")}

    @property
    def disk_name(self) -> str:
        return self.filename + ".disabled" if self.disabled else self.filename


@dataclass
class ServerInstall:
    """The server software itself (Paper, Fabric, Forge, …), kept in the environment root."""

    software: str  # same name as the environment loader
    version: str  # shown to people, e.g. "1.21.1 #133", "loader 0.16.9"
    build: str  # compared to find updates
    url: str  # the server jar, or the installer for installer-based software
    filename: str
    hashes: dict[str, str] = field(default_factory=dict)  # sha1 / sha256 / md5
    installer: list[str] = field(default_factory=list)  # args for `java -jar <filename>`; empty = filename is the server
    launch: str = ""  # how to start the server
    release_type: str = "release"
    files: list[str] = field(default_factory=list)  # top-level files Fern placed in the root

    @classmethod
    def from_dict(cls, data: dict) -> ServerInstall:
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, [], {}, "")}


@dataclass
class Manifest:
    path: Path
    name: str
    minecraft: str
    loader: str
    mods_dir: str = "mods"
    side: str | None = None  # "client" / "server" for mod environments; None = both
    datapacks_dir: str | None = None  # set when the first data pack is added
    server: ServerInstall | None = None
    mods: list[InstalledMod] = field(default_factory=list)

    @property
    def root(self) -> Path:
        return self.path.parent

    @property
    def mods_path(self) -> Path:
        return self.root / self.mods_dir

    def dir_name(self, kind: str | None) -> str:
        """The folder, relative to the root, that holds entries of this kind."""
        if kind == "datapack":
            return self.datapacks_dir or "datapacks"
        return KIND_DIRS.get(kind or "", self.mods_dir)

    def dir_for(self, kind: str | None) -> Path:
        return self.root / self.dir_name(kind)

    def path_of(self, mod: InstalledMod) -> Path:
        """Where the entry's file is on disk (with .disabled when it is disabled)."""
        return self.dir_for(mod.kind) / mod.disk_name

    @classmethod
    def load(cls, path: Path) -> Manifest:
        try:
            data = tomllib.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            raise ManifestError(tr('{path} が見つかりません。`fern init` で作成してください。', path=path)) from None
        except tomllib.TOMLDecodeError as e:
            raise ManifestError(tr('{path} の読み込みに失敗しました: {e}', path=path, e=e)) from None
        env = data.get("environment", {})
        try:
            m = cls(
                path=path,
                name=env.get("name", path.parent.name),
                minecraft=env["minecraft"],
                loader=env["loader"],
                mods_dir=env.get("mods_dir", "mods"),
                side=env.get("side") or None,
                datapacks_dir=env.get("datapacks_dir") or None,
            )
        except KeyError as e:
            raise ManifestError(tr('{path}: [environment] に {args} がありません', path=path, args=e.args[0])) from None
        m.mods = [InstalledMod.from_dict(d) for d in data.get("mods", [])]
        if server := data.get("server"):
            m.server = ServerInstall.from_dict(server)
        return m

    def save(self) -> None:
        self.mods.sort(key=lambda m: m.name.lower())
        env = {"name": self.name, "minecraft": self.minecraft, "loader": self.loader, "mods_dir": self.mods_dir}
        if self.side:
            env["side"] = self.side
        if self.datapacks_dir:
            env["datapacks_dir"] = self.datapacks_dir
        data: dict = {"environment": env}
        if self.server:
            data["server"] = self.server.to_dict()
        data["mods"] = [m.to_dict() for m in self.mods]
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
