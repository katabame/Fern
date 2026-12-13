"""Hangar (hangar.papermc.io) API v1 client: plugins for Paper, Velocity and Waterfall."""

from typing import Any
from urllib.parse import quote

import httpx

from fern.models import HANGAR, Dependency, ModFile, Project
from fern.sources import SourceError
from fern.i18n import tr

API = "https://hangar.papermc.io/api/v1"
SITE = "https://hangar.papermc.io"
# Hangar platform for each environment loader. Purpur runs Paper plugins.
PLATFORMS = {"paper": "PAPER", "purpur": "PAPER", "velocity": "VELOCITY", "waterfall": "WATERFALL"}
# Proxy platforms list proxy versions (e.g. Velocity 3.4), not Minecraft versions.
MC_VERSIONED = {"PAPER"}
PAGE = 25
IDENTIFY_PAGES = 4  # how far back to look for a jar's version when scanning
RELEASE_CHANNELS = ("release", "stable")


def supports(loader: str) -> bool:
    return loader in PLATFORMS


SORTS = {"downloads": "-downloads", "updated": "-updated", "newest": "-newest"}  # relevance: Hangar's default


class Hangar:
    name = HANGAR
    label = "Hangar"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def _get(self, path: str, params: dict | None = None) -> Any:
        try:
            r = await self.client.get(API + path, params=params)
        except httpx.HTTPError as e:
            raise SourceError(tr('Hangar への接続に失敗しました: {e}', e=e)) from e
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise SourceError(tr('Hangar API エラー {status_code}: {text}', status_code=r.status_code, text=r.text[:200]))
        return r.json()

    # --- projects -------------------------------------------------------

    async def search(
        self, query: str, minecraft: str | None, loader: str | None, limit: int = 20, sort: str = "relevance"
    ) -> list[Project]:
        platform = PLATFORMS.get(loader or "")
        if loader and not platform:
            return []
        params: dict[str, Any] = {"q": query, "limit": limit}
        if order := SORTS.get(sort):
            params["sort"] = order
        if platform:
            params["platform"] = platform
            if minecraft and platform in MC_VERSIONED:
                params["version"] = minecraft
        data = await self._get("/projects", params)
        return [self._project(p) for p in (data or {}).get("result", [])]

    async def get_project(self, id_or_slug: str) -> Project | None:
        data = await self._get(f"/projects/{quote(id_or_slug, safe='')}")
        return self._project(data) if data else None

    def _project(self, p: dict) -> Project:
        ns = p.get("namespace") or {}
        owner, slug = ns.get("owner", ""), ns.get("slug") or p.get("name", "")
        return Project(
            source=HANGAR,
            id=str(p["id"]),
            slug=slug,
            name=p.get("name", slug),
            summary=p.get("description") or "",
            author=owner,
            downloads=int((p.get("stats") or {}).get("downloads", 0)),
            url=f"{SITE}/{owner}/{slug}",
            categories=[p["category"]] if p.get("category") else [],
            updated=p.get("lastUpdated", ""),
        )

    # --- versions -------------------------------------------------------

    async def _versions(
        self, project_id: str, platform: str, minecraft: str | None, offset: int = 0, channel: str | None = None
    ) -> list[dict]:
        params: dict[str, Any] = {"limit": PAGE, "offset": offset, "platform": platform}
        if minecraft and platform in MC_VERSIONED:
            params["platformVersion"] = minecraft
        if channel:
            params["channel"] = channel
        data = await self._get(f"/projects/{project_id}/versions", params)
        return (data or {}).get("result", [])

    async def list_files(self, project_id: str, minecraft: str, loader: str) -> list[ModFile]:
        platform = PLATFORMS.get(loader)
        if not platform:
            return []
        # Busy projects can fill the newest page with snapshot builds, so fetch the release
        # channel too; otherwise the stable build never becomes a candidate.
        newest = await self._versions(project_id, platform, minecraft)
        releases = await self._versions(project_id, platform, minecraft, channel="Release")
        versions = list({v["id"]: v for v in newest + releases}.values())
        files = [f for v in versions if (f := self._version(v, platform))]
        files.sort(key=lambda f: f.published, reverse=True)
        return files

    async def get_file(self, version_id: str, loader: str) -> ModFile | None:
        platform = PLATFORMS.get(loader)
        data = await self._get(f"/versions/{version_id}")
        return self._version(data, platform) if data and platform else None

    def _version(self, v: dict, platform: str) -> ModFile | None:
        dl = (v.get("downloads") or {}).get(platform)
        if not dl:
            return None
        info = dl.get("fileInfo") or {}
        channel = ((v.get("channel") or {}).get("name") or "").lower()
        deps = [
            Dependency(source=HANGAR, project_id=str(d["projectId"]), required=bool(d.get("required")))
            for d in (v.get("pluginDependencies") or {}).get(platform, [])
            if d.get("projectId") is not None  # externally hosted dependencies can't be resolved
        ]
        return ModFile(
            source=HANGAR,
            project_id=str(v["projectId"]),
            version_id=str(v["id"]),
            version=v.get("name", ""),
            # externally hosted files have no fileInfo / downloadUrl
            filename=info.get("name") or f"{v.get('name', v['id'])}.jar",
            url=dl.get("downloadUrl"),
            sha1=None,
            sha256=info.get("sha256Hash"),
            size=info.get("sizeBytes", 0),
            release_type="release" if channel in RELEASE_CHANNELS else "beta" if channel == "beta" else "alpha",
            published=v.get("createdAt", ""),
            game_versions=(v.get("platformDependencies") or {}).get(platform, []),
            loaders=[platform.lower()],
            dependencies=deps,
            changelog=v.get("description") or "",
        )

    # --- hashes ---------------------------------------------------------

    async def identify(self, sha256s: list[str], loader: str) -> dict[str, ModFile]:
        """sha256 -> version. Hangar maps a hash to its project; the version is found in recent releases."""
        platform = PLATFORMS.get(loader)
        out: dict[str, ModFile] = {}
        if not platform:
            return out
        for h in sha256s:
            project = await self._get(f"/versions/hash/{h}")
            if not project:
                continue
            for page in range(IDENTIFY_PAGES):
                versions = await self._versions(str(project["id"]), platform, None, page * PAGE)
                match = next(
                    (v for v in versions
                     if (((v.get("downloads") or {}).get(platform) or {}).get("fileInfo") or {}).get("sha256Hash") == h),
                    None,
                )
                if match:
                    if f := self._version(match, platform):
                        out[h] = f
                    break
                if len(versions) < PAGE:
                    break
        return out
