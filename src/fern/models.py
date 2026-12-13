"""Source-independent data types."""

from dataclasses import dataclass, field
from fern.i18n import tr

MODRINTH = "modrinth"
CURSEFORGE = "curseforge"
HANGAR = "hangar"
SOURCE_SHORT = {MODRINTH: "MR", CURSEFORGE: "CF", HANGAR: "HG"}
MOD_LOADERS = ("fabric", "forge", "neoforge", "quilt")
# Server platforms that load plugins (Modrinth's plugin "loaders").
PLUGIN_LOADERS = ("paper", "purpur", "folia", "spigot", "bukkit", "sponge", "velocity", "bungeecord", "waterfall")
LOADERS = MOD_LOADERS + PLUGIN_LOADERS


# What else Fern manages besides mods / plugins (from Modrinth only). Data packs are
# published as Modrinth "mod" projects with "datapack" files, so they are chosen with --type.
KINDS = ("resourcepack", "shader", "datapack")
KIND_DIRS = {"resourcepack": "resourcepacks", "shader": "shaderpacks"}  # datapack: Manifest.datapacks_dir
KIND_FILE_LOADER = {"resourcepack": "minecraft", "shader": "shader", "datapack": "datapack"}  # see compatible_loaders
CLIENT_ONLY_KINDS = ("resourcepack", "shader")
KIND_SHORT = {"resourcepack": "rp", "shader": "shader", "datapack": "dp"}  # tags in lists


def kind_label(kind: str | None, loader: str) -> str:
    """The word for one kind of entry, as shown in lists."""
    return {
        "resourcepack": tr('リソースパック'),
        "shader": tr('シェーダー'),
        "datapack": tr('データパック'),
    }.get(kind or "", "plugin" if is_plugin_loader(loader) else "mod")


# Search orders: Modrinth's index names, mapped for the other sources.
SORTS = ("relevance", "downloads", "updated", "newest")
# Modrinth's mod categories (offered by Tab completion; other values are passed through).
CATEGORIES = (
    "adventure", "cursed", "decoration", "economy", "equipment", "food", "game-mechanics", "library", "magic",
    "management", "minigame", "mobs", "optimization", "social", "storage", "technology", "transportation", "utility",
    "worldgen",
)


def is_plugin_loader(loader: str) -> bool:
    return loader in PLUGIN_LOADERS


def content_label(loader: str) -> str:
    """What the environment holds: "Mod" or "プラグイン"."""
    return tr('プラグイン') if is_plugin_loader(loader) else "Mod"


# Which side of the game a mod environment is for. Unset means no filtering.
SIDES = ("client", "server")
SIDE_LABEL = {"client": tr('クライアント'), "server": tr('サーバー')}
SIDE_FOR = {"client": tr('クライアント用'), "server": tr('サーバー用'), None: tr('指定なし (クライアント / サーバー両用)')}


def side_conflict(project: Project, side: str | None) -> str | None:
    """Why the project can't be used on ``side`` (None when it can, or when unknown)."""
    if side == "server" and project.server_side == "unsupported":
        return tr('クライアント専用')
    if side == "client" and project.client_side == "unsupported":
        return tr('サーバー専用')
    return None


def default_dir(loader: str) -> str:
    return "plugins" if is_plugin_loader(loader) else "mods"


@dataclass
class Project:
    source: str
    id: str
    slug: str
    name: str
    summary: str = ""
    author: str = ""
    downloads: int = 0
    url: str = ""
    categories: list[str] = field(default_factory=list)
    updated: str = ""
    client_side: str = ""
    server_side: str = ""
    kind: str | None = None  # see KINDS; None = a mod or plugin


@dataclass
class Dependency:
    source: str
    project_id: str
    required: bool = True
    version_id: str | None = None


@dataclass
class ModFile:
    """A concrete downloadable version of a project."""

    source: str
    project_id: str
    version_id: str
    version: str
    filename: str
    url: str | None
    sha1: str | None
    size: int = 0
    sha256: str | None = None  # Hangar publishes SHA-256 only
    release_type: str = "release"
    published: str = ""
    game_versions: list[str] = field(default_factory=list)
    loaders: list[str] = field(default_factory=list)
    dependencies: list[Dependency] = field(default_factory=list)
    changelog: str | None = None  # Markdown or plain text; None = not fetched (CurseForge)
    # filled in by the resolver so the UI can show something meaningful
    project: Project | None = None


def human_count(n: int) -> str:
    for unit, div in (("B", 1_000_000_000), ("M", 1_000_000), ("k", 1_000)):
        if n >= div:
            return f"{n / div:.1f}{unit}"
    return str(n)


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024 or unit == "GiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"
