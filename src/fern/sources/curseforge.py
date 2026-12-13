"""CurseForge Core API client (requires an API key)."""

import re
from html import unescape
from typing import Any

import httpx

from fern.models import CURSEFORGE, Dependency, ModFile, Project
from fern.sources import SourceError, compatible_loaders
from fern.i18n import tr

API = "https://api.curseforge.com/v1"
GAME_ID = 432  # Minecraft
CLASS_MODS = 6
LOADER_TYPES = {"forge": 1, "fabric": 4, "quilt": 5, "neoforge": 6}
LOADER_NAMES = {"Forge": "forge", "Fabric": "fabric", "Quilt": "quilt", "NeoForge": "neoforge"}
RELEASE_TYPES = {1: "release", 2: "beta", 3: "alpha"}
REL_REQUIRED, REL_OPTIONAL = 3, 2


# CurseForge sortField: 2 popularity (used for "relevance"), 6 total downloads, 3 last updated, 11 released
SORT_FIELDS = {"relevance": 2, "downloads": 6, "updated": 3, "newest": 11}


class CurseForge:
    name = CURSEFORGE
    label = "CurseForge"

    def __init__(self, client: httpx.AsyncClient, api_key: str | None) -> None:
        self.client = client
        self.api_key = api_key

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    async def _request(self, method: str, path: str, **kw: Any) -> Any:
        if not self.api_key:
            raise SourceError(tr('CurseForge API キーが未設定です (`fern config curseforge-key <KEY>`)'))
        try:
            r = await self.client.request(method, API + path, headers={"x-api-key": self.api_key}, **kw)
        except httpx.HTTPError as e:
            raise SourceError(tr('CurseForge への接続に失敗しました: {e}', e=e)) from e
        if r.status_code == 404:
            return None
        if r.status_code == 403:
            raise SourceError(tr('CurseForge API キーが無効です'))
        if r.status_code >= 400:
            raise SourceError(tr('CurseForge API エラー {status_code}: {text}', status_code=r.status_code, text=r.text[:200]))
        return r.json().get("data")

    # --- projects -------------------------------------------------------

    async def search(
        self, query: str, minecraft: str | None, loader: str | None, limit: int = 20, slug: str | None = None,
        sort: str = "relevance",
    ) -> list[Project]:
        params: dict[str, Any] = {
            "gameId": GAME_ID,
            "classId": CLASS_MODS,
            "sortField": SORT_FIELDS.get(sort, 2),
            "sortOrder": "desc",
            "pageSize": limit,
        }
        if query:
            params["searchFilter"] = query
        if slug:
            params["slug"] = slug
        if minecraft:
            params["gameVersion"] = minecraft
        if loader and loader in LOADER_TYPES:
            params["modLoaderType"] = LOADER_TYPES[loader]
        data = await self._request("GET", "/mods/search", params=params)
        return [self._project(m) for m in data or []]

    async def get_project(self, mod_id: str) -> Project | None:
        if not mod_id.isdigit():
            hits = await self.search("", None, None, limit=1, slug=mod_id)
            return hits[0] if hits else None
        data = await self._request("GET", f"/mods/{mod_id}")
        return self._project(data) if data else None

    async def get_projects(self, ids: list[str]) -> list[Project]:
        if not ids:
            return []
        data = await self._request("POST", "/mods", json={"modIds": [int(i) for i in ids]})
        return [self._project(m) for m in data or []]

    def _project(self, m: dict) -> Project:
        authors = m.get("authors") or []
        links = m.get("links") or {}
        return Project(
            source=CURSEFORGE,
            id=str(m["id"]),
            slug=m.get("slug", str(m["id"])),
            name=m.get("name", ""),
            summary=m.get("summary", ""),
            author=authors[0]["name"] if authors else "",
            downloads=int(m.get("downloadCount", 0)),
            url=links.get("websiteUrl") or f"https://www.curseforge.com/minecraft/mc-mods/{m.get('slug', '')}",
            categories=[c.get("name", "") for c in m.get("categories") or []],
            updated=m.get("dateModified", ""),
        )

    # --- files ----------------------------------------------------------

    async def list_files(self, project_id: str, minecraft: str, loader: str) -> list[ModFile]:
        out: list[ModFile] = []
        seen: set[str] = set()
        for ld in compatible_loaders(loader):
            params: dict[str, Any] = {"gameVersion": minecraft, "pageSize": 50}
            if ld in LOADER_TYPES:
                params["modLoaderType"] = LOADER_TYPES[ld]
            for f in await self._request("GET", f"/mods/{project_id}/files", params=params) or []:
                mf = self._file(f)
                if mf.version_id not in seen and f.get("isAvailable", True):
                    seen.add(mf.version_id)
                    out.append(mf)
        out.sort(key=lambda f: f.published, reverse=True)
        return out

    async def get_file(self, project_id: str, file_id: str) -> ModFile | None:
        data = await self._request("GET", f"/mods/{project_id}/files/{file_id}")
        return self._file(data) if data else None

    async def changelog(self, project_id: str, file_id: str) -> str:
        """A file's changelog as plain text (CurseForge serves HTML)."""
        return html_to_text(await self._request("GET", f"/mods/{project_id}/files/{file_id}/changelog") or "")

    def _file(self, f: dict) -> ModFile:
        sha1 = next((h["value"] for h in f.get("hashes") or [] if h.get("algo") == 1), None)
        gv = f.get("gameVersions") or []
        return ModFile(
            source=CURSEFORGE,
            project_id=str(f["modId"]),
            version_id=str(f["id"]),
            version=f.get("displayName") or f.get("fileName", ""),
            filename=f["fileName"],
            url=f.get("downloadUrl"),  # None when the author disallows third-party downloads
            sha1=sha1,
            size=f.get("fileLength", 0),
            release_type=RELEASE_TYPES.get(f.get("releaseType", 1), "release"),
            published=f.get("fileDate", ""),
            game_versions=[v for v in gv if v[:1].isdigit()],
            loaders=[LOADER_NAMES[v] for v in gv if v in LOADER_NAMES],
            dependencies=[
                Dependency(source=CURSEFORGE, project_id=str(d["modId"]), required=d.get("relationType") == REL_REQUIRED)
                for d in f.get("dependencies") or []
                if d.get("relationType") in (REL_REQUIRED, REL_OPTIONAL)
            ],
        )

    # --- fingerprints ---------------------------------------------------

    async def identify(self, fingerprints: list[int]) -> dict[int, ModFile]:
        if not fingerprints:
            return {}
        data = await self._request("POST", f"/fingerprints/{GAME_ID}", json={"fingerprints": fingerprints})
        out: dict[int, ModFile] = {}
        for match in (data or {}).get("exactMatches", []):
            f = match["file"]
            out[int(f["fileFingerprint"])] = self._file(f)
        return out


def html_to_text(html: str) -> str:
    """Rough plain text of CurseForge's HTML changelogs: line breaks and list items kept."""
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", html)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|h[1-6]|li|tr)>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "- ", text)
    text = unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    lines = [line.rstrip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
