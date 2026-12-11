"""Mod sources. Modrinth is always consulted first; CurseForge is the fallback."""

from __future__ import annotations

import httpx

from fern import __version__

USER_AGENT = f"fern-mod-manager/{__version__}"


class SourceError(Exception):
    pass


def compatible_loaders(loader: str) -> list[str]:
    # Quilt can load Fabric mods.
    return ["quilt", "fabric"] if loader == "quilt" else [loader]


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=True,
    )
