"""Mod sources. Modrinth is always consulted first; CurseForge is the fallback."""

import httpx

from fern import __version__

USER_AGENT = f"fern-mod-manager/{__version__}"


class SourceError(Exception):
    pass


# Loaders whose files also run on the key: Quilt loads Fabric mods; Paper runs
# Spigot/Bukkit plugins; Purpur is a Paper fork; Waterfall is a BungeeCord fork.
# Folia is left on its own: plugins must declare Folia support explicitly.
_COMPATIBLE = {
    "quilt": ["quilt", "fabric"],
    "purpur": ["purpur", "paper", "spigot", "bukkit"],
    "paper": ["paper", "spigot", "bukkit"],
    "spigot": ["spigot", "bukkit"],
    "waterfall": ["waterfall", "bungeecord"],
    "shader": ["iris", "optifine", "canvas", "vanilla"],  # shader packs: any shader loader
}


def compatible_loaders(loader: str) -> list[str]:
    return _COMPATIBLE.get(loader, [loader])


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=True,
    )
