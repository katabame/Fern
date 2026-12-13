"""Core operations on a mod environment: search, resolve, install, update, remove, scan, sync.

Source priority: Modrinth is always tried first. CurseForge is only used when Modrinth has
no matching project or no file compatible with the environment, or when explicitly requested.
"""

import asyncio
import dataclasses
import hashlib
import re
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from fern.config import Config
from fern.hashing import curseforge_fingerprint, sha1_file, sha256_file
from fern import server as server_sw
from fern.manifest import MANIFEST_NAME, InstalledMod, Manifest, ServerInstall
from fern.models import (
    CURSEFORGE, HANGAR, MODRINTH, SIDE_LABEL, SIDES, Dependency, ModFile, Project, content_label, default_dir, is_plugin_loader,
    side_conflict,
)
from fern.sources import SourceError, compatible_loaders, hangar, make_client
from fern.sources.curseforge import CurseForge
from fern.sources.hangar import Hangar
from fern.sources.modrinth import Modrinth
from fern.i18n import tr

Progress = Callable[[str], None]

_PREFIXES = {
    "mr": MODRINTH, "modrinth": MODRINTH, "cf": CURSEFORGE, "curseforge": CURSEFORGE, "hg": HANGAR, "hangar": HANGAR,
}
_URL_PATTERNS = [
    (re.compile(r"modrinth\.com/(?:mod|plugin|datapack|project)/([^/?#]+)"), MODRINTH),
    (re.compile(r"curseforge\.com/minecraft/mc-mods/([^/?#]+)"), CURSEFORGE),
    (re.compile(r"hangar\.papermc\.io/[^/?#]+/([^/?#]+)"), HANGAR),
]


def _match_url(ref: str) -> tuple[str, str] | None:
    """(source, slug or id) for a Modrinth / CurseForge / Hangar project URL."""
    for pattern, source in _URL_PATTERNS:
        if m := pattern.search(ref):
            return source, m.group(1)
    return None


class FernError(Exception):
    pass


@dataclass
class Change:
    kind: str  # "install" | "update" | "switch" (to a chosen version, older or newer)
    file: ModFile
    project: Project
    old: InstalledMod | None = None
    dependency: bool = False
    reason: str = ""
    depends_on: list[str] = field(default_factory=list)
    pin: bool = False  # pin the mod once it's in place

    @property
    def downgrade(self) -> bool:
        return bool(self.old and self.old.published and self.file.published and self.file.published < self.old.published)


@dataclass
class Plan:
    changes: list[Change] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def downloadable(self) -> list[Change]:
        return [c for c in self.changes if c.file.url]

    @property
    def manual(self) -> list[Change]:
        return [c for c in self.changes if not c.file.url]

    def __bool__(self) -> bool:
        return bool(self.changes)


@dataclass
class MigrationPlan:
    minecraft: str
    loader: str
    plan: Plan = field(default_factory=Plan)
    unchanged: list[InstalledMod] = field(default_factory=list)  # current file already works on the target
    unavailable: list[InstalledMod] = field(default_factory=list)  # no file for the target anywhere
    server: ServerInstall | None = None  # the server build to switch to, when the server is managed
    server_missing: bool = False  # the server software has no build for the target: can't migrate


@dataclass
class MigrationResult:
    errors: list[str] = field(default_factory=list)
    backup: Path | None = None
    rolled_back: bool = False
    disabled: list[InstalledMod] = field(default_factory=list)
    removed: list[InstalledMod] = field(default_factory=list)


UNAVAILABLE_ACTIONS = ("disable", "remove", "keep")
SERVER_BACKUP = "server"  # subfolder of a backup holding replaced server files


@dataclass
class ScanResult:
    added: list[InstalledMod] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    missing: list[InstalledMod] = field(default_factory=list)
    # registered, but the project says it doesn't run on the environment's side: (mod, reason)
    wrong_side: list[tuple[InstalledMod, str]] = field(default_factory=list)


@dataclass
class RemoveResult:
    removed: list[InstalledMod] = field(default_factory=list)
    orphans: list[InstalledMod] = field(default_factory=list)
    not_found: list[str] = field(default_factory=list)


def init_environment(
    root: Path, name: str, minecraft: str, loader: str, mods_dir: str | None = None, side: str | None = None
) -> Manifest:
    """Create fern.toml. ``mods_dir`` defaults to "plugins" for server platforms, "mods" otherwise.

    ``side`` ("client" / "server") makes a mod environment leave out mods that don't run there;
    it is ignored for plugin environments, which are always servers.
    """
    path = root / MANIFEST_NAME
    if path.exists():
        raise FernError(tr('{path} は既に存在します', path=path))
    if side and side not in SIDES:
        raise FernError(tr('side は {items} のいずれかです', items=' / '.join(SIDES)))
    if is_plugin_loader(loader):
        side = None
    m = Manifest(
        path=path, name=name, minecraft=minecraft, loader=loader, mods_dir=mods_dir or default_dir(loader), side=side
    )
    m.mods_path.mkdir(parents=True, exist_ok=True)
    m.save()
    return m


class Fern:
    def __init__(self, manifest: Manifest, config: Config | None = None, client: httpx.AsyncClient | None = None):
        self.manifest = manifest
        self.config = config or Config.load()
        self.client = client or make_client()
        self.mr = Modrinth(self.client)
        self.cf = CurseForge(self.client, self.config.curseforge_api_key)
        self.hg = Hangar(self.client)
        self._projects: dict[tuple[str, str], Project] = {}
        self._project_lookups: dict[tuple[str, str], asyncio.Future[Project | None]] = {}
        self._sem = asyncio.Semaphore(8)

    async def close(self) -> None:
        await self.client.aclose()

    async def __aenter__(self) -> Fern:
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    @property
    def mc(self) -> str:
        return self.manifest.minecraft

    @property
    def loader(self) -> str:
        return self.manifest.loader

    @property
    def label(self) -> str:
        return content_label(self.loader)

    @property
    def side(self) -> str | None:
        return None if is_plugin_loader(self.loader) else self.manifest.side

    @property
    def use_hangar(self) -> bool:
        return hangar.supports(self.loader)

    @property
    def use_curseforge(self) -> bool:
        # Plugin environments use Modrinth only: CurseForge's Bukkit plugin listings
        # carry no platform tags, so compatibility can't be checked the same way.
        return self.cf.available and not is_plugin_loader(self.loader)

    def src(self, name: str) -> Modrinth | CurseForge | Hangar:
        return {MODRINTH: self.mr, CURSEFORGE: self.cf, HANGAR: self.hg}[name]

    def _source_error(self, source: str) -> str | None:
        """Why ``source`` can't be used in this environment."""
        if source == CURSEFORGE and is_plugin_loader(self.loader):
            return tr('プラグイン環境では CurseForge は使えません')
        if source == HANGAR and not self.use_hangar:
            return tr('Hangar は paper / purpur / velocity / waterfall の環境でのみ使えます')
        return None

    # ------------------------------------------------------------------ search

    async def search(self, query: str, source: str | None = None, limit: int = 20) -> tuple[list[Project], list[str]]:
        """Modrinth results first, then CurseForge (mods) or Hangar (plugins) results not already listed.

        A project URL is looked up directly instead, giving that one project.
        """
        warnings: list[str] = []
        results: list[Project] = []
        if url := _match_url(query.strip()):
            return await self._lookup_url(query.strip(), *url)
        if source and (why := self._source_error(source)):
            return [], [why]
        if source in (None, MODRINTH):
            try:
                results += await self.mr.search(query, self.mc, self.loader, limit, side=self.side)
            except SourceError as e:
                warnings.append(str(e))

        async def add_unseen(found) -> None:
            try:
                seen = {_norm(p.slug) for p in results} | {_norm(p.name) for p in results}
                results.extend(p for p in await found if _norm(p.slug) not in seen and _norm(p.name) not in seen)
            except SourceError as e:
                warnings.append(str(e))

        if source in (None, CURSEFORGE) and not is_plugin_loader(self.loader):
            if self.cf.available:
                await add_unseen(self.cf.search(query, self.mc, self.loader, limit))
            elif source == CURSEFORGE:
                warnings.append(tr('CurseForge API キーが未設定です'))
        if source in (None, HANGAR) and self.use_hangar:
            await add_unseen(self.hg.search(query, self.mc, self.loader, limit))
        for p in results:
            self._projects[(p.source, p.id)] = p
        return results, warnings

    async def _lookup_url(self, url: str, source: str, ident: str) -> tuple[list[Project], list[str]]:
        if why := self._source_error(source):
            return [], [why]
        try:
            p = await self.project(source, ident)
        except SourceError as e:
            return [], [str(e)]
        if not p:
            return [], [tr('{ref} が見つかりません', ref=url)]
        return [p], []

    async def project(self, source: str, project_id: str) -> Project | None:
        key = (source, project_id)
        if key in self._projects:
            return self._projects[key]
        # Lookups run in parallel (several mods often share a dependency): share one request.
        if (lookup := self._project_lookups.get(key)) is None:
            lookup = self._project_lookups[key] = asyncio.ensure_future(self.src(source).get_project(project_id))
            lookup.add_done_callback(lambda _: self._project_lookups.pop(key, None))
        p = await asyncio.shield(lookup)
        if p is None:
            return None
        self._projects[key] = p
        self._projects[(source, p.id)] = p
        return p

    async def resolve(self, ref: str) -> tuple[Project, bool]:
        """Turn a user reference into a project. Returns (project, explicit_source)."""
        ref = ref.strip()
        if url := _match_url(ref):
            source, ident = url
            if why := self._source_error(source):
                raise FernError(why)
            p = await self.project(source, ident)
            if not p:
                raise FernError(tr('{ref} が見つかりません', ref=ref))
            return p, True
        if ":" in ref and (prefix := ref.split(":", 1)[0].lower()) in _PREFIXES:
            source, ident = _PREFIXES[prefix], ref.split(":", 1)[1]
            if why := self._source_error(source):
                raise FernError(why)
            p = await self.project(source, ident)
            if not p:
                raise FernError(tr('{ref} が見つかりません', ref=ref))
            return p, True

        # Modrinth first: exact slug/id, then exact name match in search
        mr_hits: list[Project] = []
        try:
            if p := await self.project(MODRINTH, ref):
                return p, False
            mr_hits = await self.mr.search(ref, self.mc, self.loader, 10, side=self.side)
            if p := _exact(ref, mr_hits):
                return p, False
        except SourceError:
            pass
        other_hits: list[Project] = []
        if self.use_curseforge:
            if p := await self.cf.get_project(ref):
                return p, False
            other_hits = await self.cf.search(ref, self.mc, self.loader, 10)
        elif self.use_hangar:
            try:
                if p := await self.hg.get_project(ref):
                    return p, False
                other_hits = await self.hg.search(ref, self.mc, self.loader, 10)
            except SourceError:
                pass
        if p := _exact(ref, other_hits):
            return p, False
        if mr_hits:
            return mr_hits[0], False
        if other_hits:
            return other_hits[0], False
        raise FernError(tr("'{ref}' に一致する{label}が見つかりません", ref=ref, label=self.label))

    # --------------------------------------------------------------- versions

    async def pick_file(
        self, project: Project, minecraft: str | None = None, loader: str | None = None
    ) -> ModFile | None:
        """Newest file for the environment (or the given target), preferring releases."""
        mc, ld = minecraft or self.mc, loader or self.loader
        async with self._sem:
            files = await self.src(project.source).list_files(project.id, mc, ld)
        if not files:
            return None
        if not self.config.allow_prerelease:
            releases = [f for f in files if f.release_type == "release"]
            if releases:
                return releases[0]
        return files[0]

    async def _fallback_alternative(
        self, project: Project, minecraft: str | None = None, loader: str | None = None
    ) -> Project | None:
        """The same project on the fallback source: CurseForge for mods, Hangar for plugins."""
        if self.use_curseforge:
            other = self.cf
        elif self.use_hangar:
            other = self.hg
        else:
            return None
        try:
            if p := await other.get_project(project.slug):
                if _norm(p.slug) == _norm(project.slug) or _norm(p.name) == _norm(project.name):
                    return p
            hits = await other.search(project.name, minecraft or self.mc, loader or self.loader, 5)
            return _exact(project.name, hits)
        except SourceError:
            return None

    # ------------------------------------------------------------------ install

    async def plan_install(self, refs: list[str | Project]) -> Plan:
        async def prepare(ref: str | Project) -> Change | str:
            """The install for one reference, or why it can't be installed."""
            try:
                if isinstance(ref, Project):
                    project, explicit = ref, False
                else:
                    project, explicit = await self.resolve(ref)
            except (FernError, SourceError) as e:
                return str(e)
            if self._installed_match(project):
                return tr('{name} は既にインストールされています', name=project.name)
            if why := side_conflict(project, self.side):
                return tr('{name} は{why}のため、{SIDE_LABEL}環境には入れません', name=project.name, why=why, SIDE_LABEL=SIDE_LABEL[self.side])
            file = await self.pick_file(project)
            if file is None and project.source == MODRINTH and not explicit:
                if alt := await self._fallback_alternative(project):
                    if alt_file := await self.pick_file(alt):
                        project, file = alt, alt_file
            if file is None:
                return tr('{name}: {mc} / {loader} 対応のファイルがありません', name=project.name, mc=self.mc, loader=self.loader)
            file.project = project
            return Change("install", file, project)

        # Look the references up in parallel, then build the plan in the order they were given.
        plan = Plan()
        for result in await asyncio.gather(*(prepare(r) for r in refs)):
            if isinstance(result, str):
                plan.problems.append(result)
            elif not any(c.project.id == result.project.id for c in plan.changes):
                plan.changes.append(result)
        await self._expand_dependencies(plan)
        return plan

    def _installed_match(self, project: Project) -> InstalledMod | None:
        if m := self.manifest.by_project(project.id):
            return m
        slug = _norm(project.slug)
        return next((m for m in self.manifest.mods if _norm(m.slug) == slug), None)

    async def _expand_dependencies(self, plan: Plan, minecraft: str | None = None, loader: str | None = None) -> None:
        """Add the required dependencies of the planned changes, one level at a time.

        Each level's lookups run in parallel; deciding what to add stays in order, so the
        plan doesn't depend on which request finishes first.
        """
        mc, ld = minecraft or self.mc, loader or self.loader

        def fits(f: ModFile | None) -> bool:
            return f is not None and mc in f.game_versions and bool(set(compatible_loaders(ld)) & set(f.loaders))

        async def lookup(change: Change, dep: Dependency) -> tuple[Project, ModFile | None] | str | None:
            try:
                dep_file: ModFile | None = None
                project_id = dep.project_id
                if not project_id and dep.version_id and dep.source == MODRINTH:
                    dep_file = await self.mr.get_file(dep.version_id)
                    if not dep_file:
                        return None
                    project_id = dep_file.project_id
                project = await self.project(dep.source, project_id)
            except SourceError as e:
                return str(e)
            if project is None:
                return tr('{name} の依存 {project_id} が見つかりません', name=change.project.name, project_id=project_id)
            return project, dep_file

        async def pick(project: Project, dep_file: ModFile | None) -> ModFile | str | None:
            try:
                return dep_file if fits(dep_file) else await self.pick_file(project, mc, ld)
            except SourceError as e:
                return str(e)

        level = list(plan.changes)
        while level:
            needs = [(change, dep) for change in level for dep in change.file.dependencies if dep.required]
            found = await asyncio.gather(*(lookup(change, dep) for change, dep in needs))
            # new dependencies of this level, by normalized slug: project, given file, who needs it
            wanted: dict[str, tuple[Project, ModFile | None, list[Change]]] = {}
            for (change, _), result in zip(needs, found, strict=True):
                if result is None:
                    continue
                if isinstance(result, str):
                    plan.problems.append(result)
                    continue
                project, dep_file = result
                if inst := self._installed_match(project):
                    change.depends_on.append(inst.project_id)
                elif why := side_conflict(project, self.side):
                    plan.problems.append(tr('{name} の依存 {name2} は{why}のため入れません', name=change.project.name, name2=project.name, why=why))
                elif planned := next((c for c in plan.changes if _norm(c.project.slug) == _norm(project.slug)), None):
                    change.depends_on.append(planned.project.id)
                elif (slug := _norm(project.slug)) in wanted:
                    wanted[slug][2].append(change)
                else:
                    wanted[slug] = (project, dep_file, [change])

            files = await asyncio.gather(*(pick(project, dep_file) for project, dep_file, _ in wanted.values()))
            level = []
            for (project, _, users), dep_file in zip(wanted.values(), files, strict=True):
                if isinstance(dep_file, str):
                    plan.problems.append(dep_file)
                    continue
                if dep_file is None:
                    plan.problems += [
                        tr('{name} の依存 {name2} に {mc} / {ld} 対応ファイルがありません', name=u.project.name, name2=project.name, mc=mc, ld=ld)
                        for u in users
                    ]
                    continue
                dep_file.project = project
                new = Change("install", dep_file, project, dependency=True, reason=tr('{name} の依存', name=users[0].project.name))
                plan.changes.append(new)
                for u in users:
                    u.depends_on.append(project.id)
                level.append(new)

    # ------------------------------------------------------------------ updates

    async def plan_updates(self, keys: list[str] | None = None) -> Plan:
        plan = Plan()
        if keys:
            mods = []
            for k in keys:
                if m := self.manifest.find(k):
                    mods.append(m)
                else:
                    plan.problems.append(tr("'{k}' はインストールされていません", k=k))
        else:
            mods = [m for m in self.manifest.mods if not m.pinned]

        # Fast path: ask Modrinth in one request which hashes are already current.
        current: set[str] = set()
        mr_hashes = [m.sha1 for m in mods if m.source == MODRINTH and m.sha1]
        try:
            latest = await self.mr.latest_by_hash(mr_hashes, self.mc, self.loader)
            current = {h for h, f in latest.items() if any(m.sha1 == h and m.version_id == f.version_id for m in mods)}
        except SourceError as e:
            plan.problems.append(str(e))

        async def check(mod: InstalledMod) -> Change | None:
            if mod.sha1 in current:
                return None
            try:
                project = await self.project(mod.source, mod.project_id)
                if not project:
                    plan.problems.append(tr('{name}: プロジェクトが見つかりません', name=mod.name))
                    return None
                file = await self.pick_file(project)
            except SourceError as e:
                plan.problems.append(f"{mod.name}: {e}")
                return None
            if not file or file.version_id == mod.version_id:
                return None
            if mod.published and file.published and file.published <= mod.published:
                return None  # never downgrade (e.g. installed beta is newer than latest release)
            file.project = project
            return Change("update", file, project, old=mod, dependency=mod.dependency)

        results = await asyncio.gather(*(check(m) for m in mods))
        plan.changes = [c for c in results if c]
        await self._expand_dependencies(plan)
        return plan

    # -------------------------------------------------------- choose a version

    async def mod_versions(self, key: str) -> tuple[InstalledMod, list[ModFile]]:
        """Every file of an installed mod for this environment, newest first (prereleases included)."""
        mod = self._require(key)
        project = await self.project(mod.source, mod.project_id)
        if not project:
            raise FernError(tr('{name}: プロジェクトが見つかりません', name=mod.name))
        async with self._sem:
            files = await self.src(project.source).list_files(project.id, self.mc, self.loader)
        for f in files:
            f.project = project
        return mod, files

    async def plan_switch(self, key: str, version: str | ModFile, pin: bool = True) -> Plan:
        """Replace an installed mod with another of its versions (usually an older one).

        ``version`` is a file from ``mod_versions()``, or its version id / version name.
        With ``pin``, the mod is pinned afterwards so that `update` doesn't undo the switch.
        """
        if isinstance(version, ModFile):
            mod, file = self._require(key), version
        else:
            mod, files = await self.mod_versions(key)
            file = next((f for f in files if version in (f.version_id, f.version)), None)
            if not file:
                raise FernError(tr("{name} に {mc} / {loader} 用の '{version}' はありません", name=mod.name, mc=self.mc, loader=self.loader, version=version))
        if file.version_id == mod.version_id:
            raise FernError(tr('{name} は既に {version} です', name=mod.name, version=file.version))
        project = file.project or await self.project(mod.source, mod.project_id)
        plan = Plan([Change("switch", file, project, old=mod, dependency=mod.dependency, pin=pin)])
        await self._expand_dependencies(plan)
        return plan

    # ------------------------------------------------------------------ execute

    async def execute(self, plan: Plan, progress: Progress | None = None, backup: Path | None = None) -> list[str]:
        """Download and apply a plan. Returns error messages (empty on full success).

        With ``backup``, replaced jars are moved there instead of being deleted.
        """
        say = progress or (lambda _msg: None)
        mods_path = self.manifest.mods_path
        mods_path.mkdir(parents=True, exist_ok=True)
        errors: list[str] = []
        dl_sem = asyncio.Semaphore(4)

        async def apply(change: Change) -> None:
            f = change.file
            old = change.old
            if backup and old and (mods_path / old.disk_name).exists():
                # move it aside first: the new file may have the same name
                shutil.move(mods_path / old.disk_name, backup / old.disk_name)
            async with dl_sem:
                say(f"↓ {change.project.name} {f.version}")
                try:
                    await self._download(f.url, mods_path / f.filename, f.sha1, f.sha256)  # type: ignore[arg-type]
                except FernError as e:
                    errors.append(f"{change.project.name}: {e}")
                    return
            disabled = bool(old and old.disabled)
            if old:
                old_path = mods_path / old.disk_name
                if old.filename != f.filename and old_path.exists():
                    old_path.unlink()
                self.manifest.mods.remove(old)
            if disabled:
                (mods_path / f.filename).rename(mods_path / (f.filename + ".disabled"))
            depends_on = sorted(set(change.depends_on))
            self.manifest.mods.append(
                InstalledMod(
                    slug=change.project.slug,
                    name=change.project.name,
                    source=f.source,
                    project_id=f.project_id,
                    version_id=f.version_id,
                    version=f.version,
                    filename=f.filename,
                    url=f.url,
                    sha1=f.sha1,
                    sha256=f.sha256,
                    published=f.published,
                    pinned=bool(old and old.pinned) or change.pin,
                    disabled=disabled,
                    dependency=change.dependency,
                    depends_on=depends_on,
                )
            )
            say(f"✓ {change.project.name} {f.version}")

        await asyncio.gather(*(apply(c) for c in plan.downloadable))
        self.manifest.save()
        return errors

    async def _download(
        self, url: str, dest: Path, sha1: str | None = None, sha256: str | None = None, md5: str | None = None
    ) -> None:
        tmp = dest.with_name(f".{dest.name}.part")
        algo, expected = next(((a, v) for a, v in (("sha1", sha1), ("sha256", sha256), ("md5", md5)) if v), ("sha1", None))
        h = hashlib.new(algo)
        try:
            async with self.client.stream("GET", url) as r:
                if r.status_code >= 400:
                    raise FernError(tr('ダウンロード失敗 (HTTP {status_code})', status_code=r.status_code))
                with tmp.open("wb") as out:
                    async for chunk in r.aiter_bytes(1 << 16):
                        out.write(chunk)
                        h.update(chunk)
        except httpx.HTTPError as e:
            tmp.unlink(missing_ok=True)
            raise FernError(tr('ダウンロード失敗: {e}', e=e)) from e
        if expected and h.hexdigest() != expected.lower():
            tmp.unlink(missing_ok=True)
            raise FernError(tr('ハッシュが一致しません'))
        tmp.replace(dest)

    # --------------------------------------------------------------- migration

    async def plan_migration(self, minecraft: str, loader: str | None = None) -> MigrationPlan:
        """Work out what switching the environment to another Minecraft version / loader takes.

        Unlike updates, this may move to files published earlier than the installed ones
        (going back to an older Minecraft version is a normal thing to do).
        """
        loader = loader or self.loader
        mp = MigrationPlan(minecraft, loader)
        if (minecraft, loader) == (self.mc, self.loader):
            raise FernError(tr('既に {minecraft} / {loader} です', minecraft=minecraft, loader=loader))
        if is_plugin_loader(loader) != is_plugin_loader(self.loader):
            raise FernError(
                tr('{loader} ({label}) から {loader2} ({content_label}) には切り替えられません。別の環境を作成してください', loader=self.loader, label=self.label, loader2=loader, content_label=content_label(loader))
            )
        try:
            known = await self.mr.game_versions(include_snapshots=True)
        except SourceError:
            known = []
        if known and minecraft not in known:
            raise FernError(tr('Minecraft {minecraft} は存在しないバージョンです', minecraft=minecraft))

        async def check(mod: InstalledMod) -> None:
            try:
                project = await self.project(mod.source, mod.project_id)
                if not project:
                    mp.plan.problems.append(tr('{name}: プロジェクトが見つかりません', name=mod.name))
                    mp.unavailable.append(mod)
                    return
                if mod.pinned and await self._file_supports(mod, minecraft, loader):
                    mp.unchanged.append(mod)
                    return
                file = await self.pick_file(project, minecraft, loader)
                if file is None and project.source == MODRINTH:
                    # Modrinth first, then the fallback source, same as when adding
                    if alt := await self._fallback_alternative(project, minecraft, loader):
                        if file := await self.pick_file(alt, minecraft, loader):
                            project = alt
            except SourceError as e:
                mp.plan.problems.append(f"{mod.name}: {e}")
                mp.unavailable.append(mod)
                return
            if file is None:
                mp.unavailable.append(mod)
            elif file.version_id == mod.version_id:
                mp.unchanged.append(mod)
            else:
                file.project = project
                if mod.pinned:
                    mp.plan.problems.append(tr('{name} は固定されていますが、{minecraft} 用に {version} へ変更します', name=mod.name, minecraft=minecraft, version=file.version))
                mp.plan.changes.append(Change("update", file, project, old=mod, dependency=mod.dependency))

        await asyncio.gather(*(check(m) for m in self.manifest.mods))
        if self.manifest.server:
            try:
                mp.server = await self.latest_server(minecraft, loader)
            except SourceError as e:
                mp.plan.problems.append(tr('サーバー本体: {e}', e=e))
            if mp.server is None:
                mp.server_missing = True
                mp.plan.problems.append(tr('サーバー本体 {loader} に {minecraft} 用のビルドがないため切り替えられません', loader=loader, minecraft=minecraft))
        mp.plan.changes.sort(key=lambda c: c.project.name.lower())
        mp.unavailable.sort(key=lambda m: m.name.lower())
        await self._expand_dependencies(mp.plan, minecraft, loader)

        missing = {m.project_id: m for m in mp.unavailable}
        for c in mp.plan.changes:
            for pid in c.depends_on:
                if pid in missing:
                    mp.plan.problems.append(tr('{name} が必要とする {name2} は {minecraft} / {loader} にありません', name=c.project.name, name2=missing[pid].name, minecraft=minecraft, loader=loader))
        return mp

    async def _file_supports(self, mod: InstalledMod, minecraft: str, loader: str) -> bool:
        if mod.source == MODRINTH:
            f = await self.mr.get_file(mod.version_id)
        elif mod.source == HANGAR:
            f = await self.hg.get_file(mod.version_id, loader)
            # proxy builds list proxy versions, not Minecraft versions
            return bool(f and (minecraft in f.game_versions or hangar.PLATFORMS[loader] not in hangar.MC_VERSIONED))
        else:
            f = await self.cf.get_file(mod.project_id, mod.version_id)
        return bool(f and minecraft in f.game_versions and set(compatible_loaders(loader)) & set(f.loaders))

    async def migrate(
        self, mp: MigrationPlan, unavailable: str = "disable", progress: Progress | None = None
    ) -> MigrationResult:
        """Apply a migration. Replaced jars go to .fern/backups/<time>/; on any failure everything is put back."""
        if unavailable not in UNAVAILABLE_ACTIONS:
            raise FernError(tr('unavailable は {items} のいずれかです', items=', '.join(UNAVAILABLE_ACTIONS)))
        if mp.server_missing:
            raise FernError(tr('サーバー本体 {loader} に {minecraft} 用のビルドがありません', loader=mp.loader, minecraft=mp.minecraft))
        root = self.manifest.root
        backup = root / ".fern" / "backups" / f"{time.strftime('%Y%m%d-%H%M%S')}-{self.mc}-{self.loader}"
        backup.mkdir(parents=True, exist_ok=False)
        shutil.copy2(self.manifest.path, backup / MANIFEST_NAME)
        res = MigrationResult(backup=backup)

        res.errors = await self.execute(mp.plan, progress, backup=backup)
        manual = mp.plan.manual
        if manual:
            res.errors += [tr('{name}: 作者が外部ダウンロードを許可していません → {url}', name=c.project.name, url=c.project.url) for c in manual]
        if not res.errors and mp.server:
            try:
                await self.install_server(mp.server, progress, backup=backup)
            except FernError as e:
                res.errors.append(str(e))
        if res.errors:
            self._restore(backup, mp.plan)
            res.rolled_back = True
            return res

        mods_path = self.manifest.mods_path
        for mod in mp.unavailable:
            current = self.manifest.by_project(mod.project_id)
            if current is None:
                continue
            if unavailable == "remove":
                if (mods_path / current.disk_name).exists():
                    shutil.move(mods_path / current.disk_name, backup / current.disk_name)
                self.manifest.mods.remove(current)
                res.removed.append(current)
            elif unavailable == "disable" and not current.disabled:
                if (mods_path / current.disk_name).exists():
                    (mods_path / current.disk_name).rename(mods_path / (current.filename + ".disabled"))
                current.disabled = True
                res.disabled.append(current)

        self.manifest.minecraft, self.manifest.loader = mp.minecraft, mp.loader
        self.manifest.save()
        self._projects.clear()
        return res

    def _restore(self, backup: Path, plan: Plan) -> None:
        """Undo a partly applied migration from its backup."""
        mods_path = self.manifest.mods_path
        backed_up = {p.name for p in backup.iterdir()}
        for c in plan.downloadable:
            for name in (c.file.filename, c.file.filename + ".disabled"):
                if name not in backed_up:
                    (mods_path / name).unlink(missing_ok=True)
        self._restore_server(backup)
        for p in backup.iterdir():
            if p.name not in (MANIFEST_NAME, SERVER_BACKUP):
                shutil.move(p, mods_path / p.name)
        shutil.copy2(backup / MANIFEST_NAME, self.manifest.path)
        self.manifest = Manifest.load(self.manifest.path)
        shutil.rmtree(backup)

    # ------------------------------------------------------------------ server

    def server_reason(self, software: str | None = None) -> str | None:
        """Why the server software of this environment can't be managed (None when it can)."""
        if self.side == "client":
            return tr('用途がクライアントの環境ではサーバー本体を管理できません (`fern side server` で変更)')
        return server_sw.unsupported_reason(software or self.loader)

    async def latest_server(self, minecraft: str | None = None, loader: str | None = None) -> ServerInstall | None:
        software = loader or self.loader
        if why := self.server_reason(software):
            raise FernError(why)
        return await server_sw.latest(self.client, software, minecraft or self.mc, self.config.allow_prerelease)

    async def server_update(self) -> ServerInstall | None:
        """A newer build of the installed server software, if there is one."""
        current = self.manifest.server
        if not current:
            return None
        found = await self.latest_server()
        if found and server_sw.version_key(found.build) > server_sw.version_key(current.build):
            return found
        return None

    async def server_builds(self) -> list[ServerInstall]:
        """Every build of the installed (or the environment's) server software, newest first."""
        software = self.manifest.server.software if self.manifest.server else self.loader
        if why := self.server_reason(software):
            raise FernError(why)
        return await server_sw.builds(self.client, software, self.mc)

    async def server_build(self, build: str | ServerInstall) -> ServerInstall:
        """A build from ``server_builds()`` (or its build id / version), ready to install."""
        if isinstance(build, str):
            found = next((b for b in await self.server_builds() if build in (b.build, b.version)), None)
            if not found:
                raise FernError(tr("{loader} {mc} にビルド '{build}' はありません", loader=self.loader, mc=self.mc, build=build))
            build = found
        return await server_sw.complete(self.client, build)

    async def install_server(
        self, release: ServerInstall, progress: Progress | None = None, backup: Path | None = None
    ) -> ServerInstall:
        """Install (or replace the installed server with) ``release`` in the environment root.

        Replaced files go to ``<backup>/server/`` (a new .fern/backups/ folder by default) and
        are put back if anything fails.
        """
        say = progress or (lambda _msg: None)
        if why := self.server_reason(release.software):
            raise FernError(why)
        java = None
        if release.installer:
            java = server_sw.find_java()
            if not java:
                raise FernError(tr('{software} のインストーラーの実行に Java が必要です (PATH か JAVA_HOME に設定してください)', software=release.software))
        root = self.manifest.root
        old = self.manifest.server
        if old:
            if backup is None:
                build = re.sub(r"[^\w.-]", "_", old.build)
                backup = root / ".fern" / "backups" / f"{time.strftime('%Y%m%d-%H%M%S')}-server-{old.software}-{build}"
            (backup / SERVER_BACKUP).mkdir(parents=True, exist_ok=True)
            for name in old.files:
                if name not in server_sw.USER_FILES and (root / name).exists():
                    shutil.move(root / name, backup / SERVER_BACKUP / name)
        before = _top_level_files(root)
        before_dirs = {p.name for p in root.iterdir() if p.is_dir()}
        try:
            new = await self._place_server(release, java, before, say)
        except (FernError, SourceError) as e:
            # take away what the failed install left behind (e.g. a half-filled libraries/)
            for name in set(_top_level_files(root)) - set(before):
                (root / name).unlink(missing_ok=True)
            for p in root.iterdir():
                if p.is_dir() and p.name not in before_dirs:
                    shutil.rmtree(p, ignore_errors=True)
            if backup:
                self._restore_server(backup)
            raise FernError(tr('サーバー本体 ({software} {version}) の導入に失敗しました: {e}', software=release.software, version=release.version, e=e)) from e
        self.manifest.server = new
        if not is_plugin_loader(self.loader) and not self.manifest.side:
            self.manifest.side = "server"
        self.manifest.save()
        return new

    async def _place_server(
        self, release: ServerInstall, java: str | None, before: dict[str, int], say: Progress
    ) -> ServerInstall:
        root = self.manifest.root
        if not release.installer:
            say(f"↓ {release.software} {release.version}")
            await self._download(release.url, root / release.filename, **release.hashes)
            new = dataclasses.replace(release, files=[release.filename])
        else:
            tmp = root / ".fern" / "tmp"
            tmp.mkdir(parents=True, exist_ok=True)
            installer = tmp / release.filename
            say(tr('↓ {software} {version} のインストーラー', software=release.software, version=release.version))
            await self._download(release.url, installer, **release.hashes)
            kept = {n: (root / n).read_bytes() for n in server_sw.USER_FILES if (root / n).exists()}
            say(tr('⚙ {software} {version} をインストール中 (数分かかることがあります)…', software=release.software, version=release.version))
            try:
                await self._run_installer(java, installer, release.installer, root)  # type: ignore[arg-type]
            finally:
                installer.unlink(missing_ok=True)
                for name, data in kept.items():
                    (root / name).write_bytes(data)
            skip = {MANIFEST_NAME, *server_sw.USER_FILES}
            files = []
            for name, mtime in _top_level_files(root).items():
                if name in skip or before.get(name) == mtime:
                    continue
                if name.endswith(".log") and name.startswith(release.filename.removesuffix(".jar")):
                    (root / name).unlink()  # the installer's own log
                    continue
                files.append(name)
            new = dataclasses.replace(release, files=sorted(files))
        new.launch = server_sw.launch_command(new, root)
        say(f"✓ {release.software} {release.version}")
        return new

    async def _run_installer(self, java: str, installer: Path, args: list[str], cwd: Path) -> None:
        await server_sw.run_installer(java, installer, args, cwd)

    def _restore_server(self, backup: Path) -> None:
        saved = backup / SERVER_BACKUP
        if saved.is_dir():
            for p in saved.iterdir():
                shutil.move(p, self.manifest.root / p.name)
            saved.rmdir()

    def remove_server(self) -> Path | None:
        """Stop managing the server software; its files go to a backup folder (returned)."""
        old = self.manifest.server
        if not old:
            raise FernError(tr('サーバー本体は管理されていません'))
        root = self.manifest.root
        backup = root / ".fern" / "backups" / f"{time.strftime('%Y%m%d-%H%M%S')}-server-removed" / SERVER_BACKUP
        backup.mkdir(parents=True, exist_ok=True)
        for name in old.files:
            if name not in server_sw.USER_FILES and (root / name).exists():
                shutil.move(root / name, backup / name)
        self.manifest.server = None
        self.manifest.save()
        return backup.parent

    # ------------------------------------------------------------------ remove

    def remove(self, keys: list[str]) -> RemoveResult:
        res = RemoveResult()
        for k in keys:
            mod = self.manifest.find(k)
            if not mod:
                res.not_found.append(k)
                continue
            (self.manifest.mods_path / mod.disk_name).unlink(missing_ok=True)
            self.manifest.mods.remove(mod)
            res.removed.append(mod)
        res.orphans = self.orphans()
        self.manifest.save()
        return res

    def orphans(self) -> list[InstalledMod]:
        needed = {pid for m in self.manifest.mods for pid in m.depends_on}
        return [m for m in self.manifest.mods if m.dependency and m.project_id not in needed]

    def dependents(self, mod: InstalledMod) -> list[InstalledMod]:
        return [m for m in self.manifest.mods if mod.project_id in m.depends_on]

    # ------------------------------------------------------------ pin / toggle

    def set_pinned(self, key: str, pinned: bool) -> InstalledMod:
        mod = self._require(key)
        mod.pinned = pinned
        self.manifest.save()
        return mod

    async def set_side(self, side: str | None) -> list[tuple[InstalledMod, str]]:
        """Set the environment's side. Returns installed mods that don't run there, with the reason."""
        if is_plugin_loader(self.loader):
            raise FernError(tr('プラグイン環境は常にサーバー用です'))
        if side and side not in SIDES:
            raise FernError(tr('side は {items} のいずれかです', items=' / '.join(SIDES)))
        self.manifest.side = side or None
        self.manifest.save()
        return await self.side_conflicts()

    async def side_conflicts(self) -> list[tuple[InstalledMod, str]]:
        """Installed mods that don't run on the environment's side."""
        if not self.side:
            return []

        async def check(m: InstalledMod) -> str | None:
            try:
                p = await self.project(m.source, m.project_id)
            except SourceError:
                return None
            return side_conflict(p, self.side) if p else None

        reasons = await asyncio.gather(*(check(m) for m in self.manifest.mods))
        return [(m, why) for m, why in zip(self.manifest.mods, reasons) if why]

    def toggle(self, key: str) -> InstalledMod:
        mod = self._require(key)
        src = self.manifest.mods_path / mod.disk_name
        mod.disabled = not mod.disabled
        if src.exists():
            src.rename(self.manifest.mods_path / mod.disk_name)
        self.manifest.save()
        return mod

    def _require(self, key: str) -> InstalledMod:
        mod = self.manifest.find(key)
        if not mod:
            raise FernError(tr("'{key}' はインストールされていません", key=key))
        return mod

    # -------------------------------------------------------------- scan / sync

    async def scan(self, progress: Progress | None = None) -> ScanResult:
        """Register jars in the mods folder that aren't in the manifest yet."""
        say = progress or (lambda _msg: None)
        res = ScanResult()
        mods_path = self.manifest.mods_path
        known = {m.disk_name for m in self.manifest.mods}
        res.missing = [m for m in self.manifest.mods if not (mods_path / m.disk_name).exists()]
        if not mods_path.exists():
            return res
        jars = sorted(
            p for p in mods_path.iterdir()
            if p.is_file() and p.name not in known and (p.name.endswith(".jar") or p.name.endswith(".jar.disabled"))
        )
        if not jars:
            return res
        say(tr('{n} 個の未登録ファイルを照合中 (Modrinth)…', n=len(jars)))
        sha1s = {p: await asyncio.to_thread(sha1_file, p) for p in jars}
        matched: dict[Path, ModFile] = {}
        try:
            by_hash = await self.mr.identify(list(sha1s.values()))
            matched = {p: by_hash[h] for p, h in sha1s.items() if h in by_hash}
        except SourceError as e:
            say(str(e))
        rest = [p for p in jars if p not in matched]
        if rest and self.use_curseforge:
            say(tr('{n} 個を CurseForge で照合中…', n=len(rest)))
            fps = {p: await asyncio.to_thread(curseforge_fingerprint, p) for p in rest}
            try:
                by_fp = await self.cf.identify(list(fps.values()))
                matched |= {p: by_fp[fp] for p, fp in fps.items() if fp in by_fp}
            except SourceError as e:
                say(str(e))
        rest = [p for p in jars if p not in matched]
        sha256s: dict[Path, str] = {}
        if rest and self.use_hangar:
            say(tr('{n} 個を Hangar で照合中…', n=len(rest)))
            sha256s = {p: await asyncio.to_thread(sha256_file, p) for p in rest}
            try:
                by_sha256 = await self.hg.identify(list(sha256s.values()), self.loader)
                matched |= {p: by_sha256[h] for p, h in sha256s.items() if h in by_sha256}
            except SourceError as e:
                say(str(e))

        async def project_of(f: ModFile) -> Project | None:
            async with self._sem:
                return await self.project(f.source, f.project_id)

        projects = await asyncio.gather(*(project_of(f) for f in matched.values()))
        for (p, f), project in zip(matched.items(), projects, strict=True):
            if not project or self.manifest.by_project(f.project_id):
                res.unknown.append(p.name)
                continue
            disabled = p.name.endswith(".disabled")
            mod = InstalledMod(
                slug=project.slug,
                name=project.name,
                source=f.source,
                project_id=f.project_id,
                version_id=f.version_id,
                version=f.version,
                filename=p.name.removesuffix(".disabled"),
                url=f.url,
                sha1=sha1s[p] if f.source != HANGAR else None,
                sha256=sha256s.get(p),
                published=f.published,
                disabled=disabled,
                depends_on=[d.project_id for d in f.dependencies if d.required and d.project_id],
            )
            self.manifest.mods.append(mod)
            res.added.append(mod)
            if why := side_conflict(project, self.side):
                res.wrong_side.append((mod, why))
        res.unknown += [p.name for p in jars if p not in matched]
        self.manifest.save()
        return res

    async def sync(self, progress: Progress | None = None) -> tuple[int, list[str]]:
        """Download every manifest entry whose file is missing (e.g. after cloning fern.toml)."""
        say = progress or (lambda _msg: None)
        mods_path = self.manifest.mods_path
        mods_path.mkdir(parents=True, exist_ok=True)
        missing = [m for m in self.manifest.mods if not (mods_path / m.disk_name).exists()]
        errors: list[str] = []
        sem = asyncio.Semaphore(4)

        async def fetch(m: InstalledMod) -> None:
            if not m.url:
                errors.append(tr('{name}: 配布元が直接ダウンロードを許可していません。手動で {filename} を配置してください', name=m.name, filename=m.filename))
                return
            async with sem:
                say(f"↓ {m.name} {m.version}")
                try:
                    await self._download(m.url, mods_path / m.disk_name, m.sha1, m.sha256)
                    say(f"✓ {m.name}")
                except FernError as e:
                    errors.append(f"{m.name}: {e}")

        await asyncio.gather(*(fetch(m) for m in missing))
        fetched = len(missing) - len(errors)
        server = self.manifest.server
        if server and any(not (self.manifest.root / f).exists() for f in server.files or [server.filename]):
            try:
                await self.install_server(dataclasses.replace(server, files=[]), progress)
                fetched += 1
            except FernError as e:
                errors.append(str(e))
        return fetched, errors


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _exact(query: str, hits: list[Project]) -> Project | None:
    q = _norm(query)
    return next((p for p in hits if _norm(p.slug) == q or _norm(p.name) == q), None)


def _top_level_files(root: Path) -> dict[str, int]:
    return {p.name: p.stat().st_mtime_ns for p in root.iterdir() if p.is_file()}
