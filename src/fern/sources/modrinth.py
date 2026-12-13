"""Modrinth API v2 client."""

import json
from typing import Any

import httpx

from fern.models import KIND_DIRS, MODRINTH, Dependency, ModFile, Project, is_plugin_loader
from fern.sources import SourceError, compatible_loaders
from fern.i18n import tr

API = "https://api.modrinth.com/v2"


def _kind(project_type: str | None) -> str | None:
    return project_type if project_type in KIND_DIRS else None  # resource packs and shaders


def _url(project_type: str | None, slug: str) -> str:
    return f"https://modrinth.com/{project_type if project_type in (*KIND_DIRS, 'plugin', 'datapack') else 'mod'}/{slug}"


class Modrinth:
    name = MODRINTH
    label = "Modrinth"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def _get(self, path: str, params: dict | None = None) -> Any:
        try:
            r = await self.client.get(API + path, params=params)
        except httpx.HTTPError as e:
            raise SourceError(tr('Modrinth への接続に失敗しました: {e}', e=e)) from e
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise SourceError(tr('Modrinth API エラー {status_code}: {text}', status_code=r.status_code, text=r.text[:200]))
        return r.json()

    async def _post(self, path: str, body: dict) -> Any:
        try:
            r = await self.client.post(API + path, json=body)
        except httpx.HTTPError as e:
            raise SourceError(tr('Modrinth への接続に失敗しました: {e}', e=e)) from e
        if r.status_code >= 400:
            raise SourceError(tr('Modrinth API エラー {status_code}: {text}', status_code=r.status_code, text=r.text[:200]))
        return r.json()

    # --- projects -------------------------------------------------------

    async def search(
        self, query: str, minecraft: str | None, loader: str | None, limit: int = 20, side: str | None = None,
        sort: str = "relevance", category: str | None = None, kind: str | None = None,
    ) -> list[Project]:
        project_type = kind or ("plugin" if loader and is_plugin_loader(loader) else "mod")
        facets: list[list[str]] = [[f"project_type:{project_type}"]]
        if category:
            facets.append([f"categories:{category}"])
        if side in ("client", "server") and not kind:
            # leave out only projects that say they don't run on this side
            facets.append([f"{side}_side:{v}" for v in ("required", "optional", "unknown")])
        if loader and not kind:
            facets.append([f"categories:{l}" for l in compatible_loaders(loader)])
        if minecraft:
            facets.append([f"versions:{minecraft}"])
        data = await self._get(
            "/search",
            {"query": query, "limit": limit, "index": sort, "facets": json.dumps(facets)},
        )
        hits = [self._hit(h) for h in (data or {}).get("hits", [])]
        if kind == "datapack":  # listed as "mod" projects
            for p in hits:
                p.kind, p.url = "datapack", f"https://modrinth.com/datapack/{p.slug}"
        return hits

    async def get_project(self, id_or_slug: str) -> Project | None:
        data = await self._get(f"/project/{id_or_slug}")
        # v2 reports plugins and data packs as "mod" too; loader filtering decides compatibility
        if not data or data.get("project_type") not in (None, "mod", "plugin", *KIND_DIRS):
            return None
        return self._project(data)

    async def get_projects(self, ids: list[str]) -> list[Project]:
        if not ids:
            return []
        data = await self._get("/projects", {"ids": json.dumps(ids)})
        return [self._project(p) for p in data or []]

    def _hit(self, h: dict) -> Project:
        return Project(
            source=MODRINTH,
            id=h["project_id"],
            slug=h["slug"],
            name=h["title"],
            summary=h.get("description", ""),
            author=h.get("author", ""),
            downloads=h.get("downloads", 0),
            url=_url(h.get("project_type"), h["slug"]),
            categories=h.get("display_categories") or h.get("categories", []),
            updated=h.get("date_modified", ""),
            client_side=h.get("client_side", ""),
            server_side=h.get("server_side", ""),
            kind=_kind(h.get("project_type")),
        )

    def _project(self, p: dict) -> Project:
        return Project(
            source=MODRINTH,
            id=p["id"],
            slug=p["slug"],
            name=p["title"],
            summary=p.get("description", ""),
            author="",
            downloads=p.get("downloads", 0),
            url=_url(p.get("project_type"), p["slug"]),
            categories=p.get("categories", []),
            updated=p.get("updated", ""),
            client_side=p.get("client_side", ""),
            server_side=p.get("server_side", ""),
            kind=_kind(p.get("project_type")),
        )

    # --- versions -------------------------------------------------------

    async def list_files(self, project_id: str, minecraft: str, loader: str) -> list[ModFile]:
        data = await self._get(
            f"/project/{project_id}/version",
            {
                "loaders": json.dumps(compatible_loaders(loader)),
                "game_versions": json.dumps([minecraft]),
            },
        )
        files = [f for v in data or [] if (f := self._version(v))]
        files.sort(key=lambda f: f.published, reverse=True)
        return files

    async def get_file(self, version_id: str) -> ModFile | None:
        data = await self._get(f"/version/{version_id}")
        return self._version(data) if data else None

    def _version(self, v: dict) -> ModFile | None:
        files = v.get("files") or []
        if not files:
            return None
        f = next((f for f in files if f.get("primary")), files[0])
        deps = [
            Dependency(
                source=MODRINTH,
                project_id=d.get("project_id") or "",
                version_id=d.get("version_id"),
                required=d.get("dependency_type") == "required",
            )
            for d in v.get("dependencies") or []
            if d.get("dependency_type") in ("required", "optional") and (d.get("project_id") or d.get("version_id"))
        ]
        return ModFile(
            source=MODRINTH,
            project_id=v["project_id"],
            version_id=v["id"],
            version=v.get("version_number") or v.get("name", ""),
            filename=f["filename"],
            url=f["url"],
            sha1=f.get("hashes", {}).get("sha1"),
            size=f.get("size", 0),
            release_type=v.get("version_type", "release"),
            published=v.get("date_published", ""),
            game_versions=v.get("game_versions", []),
            loaders=v.get("loaders", []),
            dependencies=deps,
            changelog=v.get("changelog") or "",
        )

    # --- hashes ---------------------------------------------------------

    async def identify(self, sha1s: list[str]) -> dict[str, ModFile]:
        """sha1 -> version for files Modrinth knows about."""
        if not sha1s:
            return {}
        data = await self._post("/version_files", {"hashes": sha1s, "algorithm": "sha1"})
        out: dict[str, ModFile] = {}
        for h, v in (data or {}).items():
            mf = self._version(v)
            if mf:
                # the matched file may not be the primary one
                for f in v.get("files", []):
                    if f.get("hashes", {}).get("sha1") == h:
                        mf.filename, mf.url, mf.sha1, mf.size = f["filename"], f["url"], h, f.get("size", 0)
                out[h] = mf
        return out

    async def latest_by_hash(self, sha1s: list[str], minecraft: str, loader: str) -> dict[str, ModFile]:
        """sha1 -> newest compatible version (may be the same version)."""
        if not sha1s:
            return {}
        data = await self._post(
            "/version_files/update",
            {
                "hashes": sha1s,
                "algorithm": "sha1",
                "loaders": compatible_loaders(loader),
                "game_versions": [minecraft],
            },
        )
        return {h: mf for h, v in (data or {}).items() if (mf := self._version(v))}

    async def game_versions(self, include_snapshots: bool = False) -> list[str]:
        data = await self._get("/tag/game_version") or []
        return [v["version"] for v in data if include_snapshots or v.get("version_type") == "release"]
