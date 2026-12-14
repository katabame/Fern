"""Core operations on a mod environment: search, resolve, install, update, remove, scan, sync.

Source priority: Modrinth is always tried first. CurseForge is only used when Modrinth has
no matching project or no file compatible with the environment, or when explicitly requested.
"""

import asyncio
import contextlib
import dataclasses
import functools
import hashlib
import inspect
import re
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from fern.config import Config
from fern.history import History, HistoryError, UndoResult
from fern.hashing import curseforge_fingerprint, sha1_file, sha256_file
from fern import server as server_sw
from fern.manifest import MANIFEST_NAME, InstalledMod, Manifest, ServerInstall
from fern.models import (
    CLIENT_ONLY_KINDS, CURSEFORGE, HANGAR, KIND_FILE_LOADER, KINDS, MODRINTH, SIDE_LABEL, SIDES, SORTS, Dependency, ModFile,
    Project, content_label, default_dir, is_plugin_loader, kind_label, side_conflict,
)
from fern.sources import SourceError, compatible_loaders, hangar, make_client
from fern.sources.curseforge import CurseForge
from fern.sources.hangar import Hangar
from fern.sources.modrinth import Modrinth

lazy from fern import mrpack  # imports this module
from fern.i18n import tr

Progress = Callable[[str], None]

_PREFIXES = {
    "mr": MODRINTH, "modrinth": MODRINTH, "cf": CURSEFORGE, "curseforge": CURSEFORGE, "hg": HANGAR, "hangar": HANGAR,
}
_URL_PATTERNS = [
    (re.compile(r"modrinth\.com/(?:mod|plugin|datapack|resourcepack|shader|project)/([^/?#]+)"), MODRINTH),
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
    def entry_kind(self) -> str | None:
        """Mod / plugin (None), resource pack, shader or data pack: the installed entry's, when there is one."""
        return self.old.kind if self.old else self.project.kind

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
CHANGELOG_LIMIT = 10  # versions shown at most, newest first
FILE_LIST_TTL = 300  # seconds a file list is reused for versions / changelogs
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


def recorded(fn):
    """Keep a snapshot for `fern undo` before a method that changes the environment.

    Nested calls (migrate -> execute -> install_server) share the outer snapshot, and a
    snapshot is dropped when fern.toml ends up unchanged.
    """

    @contextlib.contextmanager
    def recording(self: "Fern"):
        if self._recording:
            self._recording += 1
            try:
                yield
            finally:
                self._recording -= 1
            return
        snap = self.history.record()
        self._recording = 1
        try:
            yield
        finally:
            self._recording = 0
            self.history.discard_if_unchanged(snap)

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def wrapper(self, *args, **kwargs):
            with recording(self):
                return await fn(self, *args, **kwargs)
    else:
        @functools.wraps(fn)
        def wrapper(self, *args, **kwargs):
            with recording(self):
                return fn(self, *args, **kwargs)
    return wrapper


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
        self.history = History(manifest)
        # newest file lists, for showing versions / changelogs right after a check
        self._file_lists: dict[tuple[str, str, str, str], tuple[float, list[ModFile]]] = {}
        self._recording = 0  # nesting depth of changes being recorded (migrate -> execute)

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

    async def search(
        self, query: str, source: str | None = None, limit: int = 20, sort: str = "relevance", category: str | None = None,
        kind: str | None = None,
    ) -> tuple[list[Project], list[str]]:
        """Modrinth results first, then CurseForge (mods) or Hangar (plugins) results not already listed.

        A project URL is looked up directly instead, giving that one project. ``sort`` is one of
        ``SORTS``; sorting by downloads orders the merged list too. Categories are Modrinth's,
        so a category search asks Modrinth only.
        """
        warnings: list[str] = []
        results: list[Project] = []
        if url := _match_url(query.strip()):
            return await self._lookup_url(query.strip(), *url)
        if sort not in SORTS:
            raise FernError(tr('並び順は {choices} のいずれかです', choices=" / ".join(SORTS)))
        if kind:
            self._check_kind(kind)
            if source not in (None, MODRINTH):
                return [], [tr('リソースパック・シェーダー・データパックは Modrinth だけで扱えます')]
            source = MODRINTH
        if category:
            if source not in (None, MODRINTH):
                return [], [tr('カテゴリでの絞り込みは Modrinth だけで使えます')]
            source = MODRINTH
        if source and (why := self._source_error(source)):
            return [], [why]
        if source in (None, MODRINTH):
            try:
                results += await self.mr.search(
                    query, self.mc, self.loader, limit, side=self.side, sort=sort, category=category, kind=kind
                )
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
                await add_unseen(self.cf.search(query, self.mc, self.loader, limit, sort=sort))
            elif source == CURSEFORGE:
                warnings.append(tr('CurseForge API キーが未設定です'))
        if source in (None, HANGAR) and self.use_hangar:
            await add_unseen(self.hg.search(query, self.mc, self.loader, limit, sort=sort))
        if sort == "downloads":
            results.sort(key=lambda p: p.downloads, reverse=True)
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

    def _check_kind(self, kind: str | None) -> None:
        """Whether entries of this kind belong in this environment."""
        if kind is None:
            return
        if kind not in KINDS:
            raise FernError(tr('種類は {choices} のいずれかです', choices=" / ".join(KINDS)))
        if kind in CLIENT_ONLY_KINDS and (is_plugin_loader(self.loader) or self.side == "server"):
            raise FernError(tr('{kind}はクライアントで使うものです。サーバー環境には入れられません', kind=kind_label(kind, self.loader)))

    def _files_loader(self, kind: str | None, loader: str | None = None) -> str:
        """The loader to ask the sources for: the environment's for mods, a fixed one for packs."""
        return KIND_FILE_LOADER.get(kind or "") or loader or self.loader

    async def resolve(self, ref: str, kind: str | None = None) -> tuple[Project, bool]:
        """Turn a user reference into a project. Returns (project, explicit_source).

        With ``kind`` (resource pack, shader, data pack), only Modrinth is asked, and the
        project comes back with that kind.
        """
        project, explicit = await self._resolve(ref.strip(), kind)
        if "modrinth.com/datapack/" in ref:
            kind = kind or "datapack"
        if kind:
            if project.source != MODRINTH:
                raise FernError(tr('リソースパック・シェーダー・データパックは Modrinth だけで扱えます'))
            if kind == "datapack" and project.kind is None:
                project = dataclasses.replace(project, kind="datapack")  # data packs are "mod" projects
            elif project.kind != kind:
                raise FernError(tr('{name} は{kind}ではありません', name=project.name, kind=kind_label(kind, self.loader)))
        self._check_kind(project.kind)
        return project, explicit

    async def _resolve(self, ref: str, kind: str | None) -> tuple[Project, bool]:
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
            mr_hits = await self.mr.search(ref, self.mc, self.loader, 10, side=self.side, kind=kind)
            if p := _exact(ref, mr_hits):
                return p, False
        except SourceError:
            pass
        other_hits: list[Project] = []
        if kind:
            pass  # packs come from Modrinth only
        elif self.use_curseforge:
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
        self, project: Project, minecraft: str | None = None, loader: str | None = None, kind: str | None = None
    ) -> ModFile | None:
        """Newest file for the environment (or the given target), preferring releases.

        ``kind`` defaults to the project's; installed data packs pass theirs, as their
        projects are plain "mod" projects.
        """
        mc, ld = minecraft or self.mc, self._files_loader(kind or project.kind, loader)
        return self._choose(await self._list_files(project, mc, ld))

    async def _list_files(self, project: Project, mc: str, ld: str, fresh: bool = True) -> list[ModFile]:
        """A project's files for a target, newest first.

        Each list is kept for a few minutes: with ``fresh=False`` (versions and changelogs,
        usually asked for right after an update check) a recent one is used instead of asking
        again. Checks for updates always ask. Callers get copies, as they fill in ``project``.
        """
        key = (project.source, project.id, mc, ld)
        hit = self._file_lists.get(key)
        if fresh or not hit or time.monotonic() - hit[0] > FILE_LIST_TTL:
            async with self._sem:
                files = await self.src(project.source).list_files(project.id, mc, ld)
            hit = self._file_lists[key] = (time.monotonic(), files)
        return [dataclasses.replace(f) for f in hit[1]]

    def _choose(self, files: list[ModFile]) -> ModFile | None:
        """The file to install from a newest-first list: the newest release, unless prereleases are allowed."""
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
        if project.kind:
            return None  # packs come from Modrinth only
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

    async def plan_install(self, refs: list[str | Project], kind: str | None = None) -> Plan:
        """What adding ``refs`` takes, dependencies included. ``kind`` adds resource packs,
        shaders or data packs (Modrinth only); packs found by URL or slug are recognized anyway."""

        async def prepare(ref: str | Project) -> Change | str:
            """The install for one reference, or why it can't be installed."""
            try:
                if isinstance(ref, Project):
                    project, explicit = ref, False
                    self._check_kind(project.kind)
                else:
                    project, explicit = await self.resolve(ref, kind)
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
                return tr('{name}: {mc} / {loader} 対応のファイルがありません', name=project.name, mc=self.mc, loader=self._files_loader(project.kind))
            if project.kind:
                file.dependencies = []  # packs don't pull in mods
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
        if any(c.project.kind == "datapack" for c in plan.changes) and not self.manifest.datapacks_dir:
            self.manifest.datapacks_dir = self.default_datapacks_dir()
        return plan

    def default_datapacks_dir(self) -> str:
        """Where data packs go: the server's world on servers, a datapacks/ folder to copy from otherwise."""
        if is_plugin_loader(self.loader) or self.manifest.server or self.side == "server":
            level = "world"
            props = self.manifest.root / "server.properties"
            if props.exists():
                if m := re.search(r"(?m)^level-name=(.+)$", props.read_text("utf-8", errors="replace")):
                    level = m.group(1).strip() or level
            return f"{level}/datapacks"
        return "datapacks"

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

        level = [c for c in plan.changes if not c.entry_kind]  # packs don't pull in mods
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
        mr_hashes = [m.sha1 for m in mods if m.source == MODRINTH and m.sha1 and not m.kind]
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
                file = await self.pick_file(project, kind=mod.kind)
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
        files = await self._list_files(project, self.mc, self._files_loader(mod.kind), fresh=False)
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

    # ---------------------------------------------------------------- changelog

    async def changelog(self, key: str, target: ModFile | None = None) -> tuple[InstalledMod, list[ModFile]]:
        """What changed between the installed version of a mod and ``target``.

        ``target`` defaults to the version `update` would install. Returns the versions after
        the installed one up to the target, newest first and at most ``CHANGELOG_LIMIT``, with
        their changelogs; empty when there is nothing newer. Prereleases in between are left
        out unless they are allowed (or are the target).
        """
        mod = self._require(key)
        project = await self.project(mod.source, mod.project_id)
        if not project:
            raise FernError(tr('{name}: プロジェクトが見つかりません', name=mod.name))
        files = await self._list_files(project, self.mc, self._files_loader(mod.kind), fresh=False)
        target = target or self._choose(files)
        if target is None or target.version_id == mod.version_id:
            return mod, []
        newer = [
            f for f in files
            if f.published <= target.published and (not mod.published or f.published > mod.published)
            and (self.config.allow_prerelease or f.release_type == "release" or f.version_id == target.version_id)
        ] or [target]  # going back to an older version: just the target
        newer = newer[:CHANGELOG_LIMIT]

        async def fill(f: ModFile) -> None:
            if f.changelog is None and f.source == CURSEFORGE:
                try:
                    async with self._sem:
                        f.changelog = await self.cf.changelog(f.project_id, f.version_id)
                except SourceError:
                    f.changelog = ""

        await asyncio.gather(*(fill(f) for f in newer))
        return mod, newer

    # ------------------------------------------------------------------ execute

    @recorded
    async def execute(self, plan: Plan, progress: Progress | None = None, backup: Path | None = None) -> list[str]:
        """Download and apply a plan. Returns error messages (empty on full success).

        With ``backup``, replaced jars are moved there instead of being deleted.
        """
        say = progress or (lambda _msg: None)
        errors: list[str] = []
        dl_sem = asyncio.Semaphore(4)

        async def apply(change: Change) -> None:
            f = change.file
            old = change.old
            mods_path = self.manifest.dir_for(change.entry_kind)  # the mods folder, or the pack's
            mods_path.mkdir(parents=True, exist_ok=True)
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
                    kind=change.entry_kind,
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
                file = await self.pick_file(project, minecraft, loader, kind=mod.kind)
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
        loader = self._files_loader(mod.kind, loader)
        if mod.source == MODRINTH:
            f = await self.mr.get_file(mod.version_id)
        elif mod.source == HANGAR:
            f = await self.hg.get_file(mod.version_id, loader)
            # proxy builds list proxy versions, not Minecraft versions
            return bool(f and (minecraft in f.game_versions or hangar.PLATFORMS[loader] not in hangar.MC_VERSIONED))
        else:
            f = await self.cf.get_file(mod.project_id, mod.version_id)
        return bool(f and minecraft in f.game_versions and set(compatible_loaders(loader)) & set(f.loaders))

    @recorded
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

        for mod in mp.unavailable:
            current = self.manifest.by_project(mod.project_id)
            if current is None:
                continue
            path = self.manifest.path_of(current)
            if unavailable == "remove":
                if path.exists():
                    shutil.move(path, backup / current.disk_name)
                self.manifest.mods.remove(current)
                res.removed.append(current)
            elif unavailable == "disable" and not current.disabled:
                if path.exists():
                    path.rename(path.with_name(current.filename + ".disabled"))
                current.disabled = True
                res.disabled.append(current)

        self.manifest.minecraft, self.manifest.loader = mp.minecraft, mp.loader
        self.manifest.save()
        self._projects.clear()
        return res

    def _restore(self, backup: Path, plan: Plan) -> None:
        """Undo a partly applied migration from its backup."""
        backed_up = {p.name for p in backup.iterdir()}
        for c in plan.downloadable:
            for name in (c.file.filename, c.file.filename + ".disabled"):
                if name not in backed_up:
                    (self.manifest.dir_for(c.entry_kind) / name).unlink(missing_ok=True)
        self._restore_server(backup)
        before = Manifest.load(backup / MANIFEST_NAME)
        before.path = self.manifest.path  # its folders are relative to the environment, not the backup
        homes = {m.disk_name: before.path_of(m) for m in before.mods}
        for p in backup.iterdir():
            if p.name not in (MANIFEST_NAME, SERVER_BACKUP):
                shutil.move(p, homes.get(p.name, self.manifest.mods_path / p.name))
        shutil.copy2(backup / MANIFEST_NAME, self.manifest.path)
        self.manifest = self.history.manifest = Manifest.load(self.manifest.path)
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

    @recorded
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
                with contextlib.suppress(OSError):
                    tmp.rmdir()  # .fern may hold other things (undo history), so not left to the caller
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

    def server_start(self, memory: str | None = None) -> tuple[list[str], bool]:
        """The command that starts the installed server (`fern server start`), and whether memory was applied."""
        server = self.manifest.server
        if not server:
            raise FernError(tr('サーバー本体は管理されていません (`fern server install` で導入)'))
        memory = (memory or self.config.server_memory or "").upper() or None
        if memory and not server_sw.MEMORY.fullmatch(memory):
            raise FernError(tr('メモリは 4G や 2048M のように指定してください: {memory}', memory=memory))
        java = server_sw.find_java()
        if not java:
            raise FernError(tr('サーバーの起動に Java が必要です (PATH か JAVA_HOME に設定してください)'))
        args, applied = server_sw.start_args(server, self.manifest.root, java, memory)
        if not args or ("-jar" in args and not (self.manifest.root / args[args.index("-jar") + 1]).exists()):
            raise FernError(tr('サーバー本体のファイルがありません (`fern sync` で再取得)'))
        return args, applied

    def run_server(self, args: list[str]) -> int:
        """Run the server in this terminal until it stops (`fern server start`); its exit code."""
        try:
            return server_sw.run_foreground(args, self.manifest.root)
        except OSError as e:  # java or sh missing, not executable, …
            raise FernError(tr('サーバーを起動できませんでした: {e}', e=e)) from None

    def needs_eula(self) -> bool:
        return bool(self.manifest.server) and server_sw.needs_eula(self.manifest.server, self.manifest.root)  # type: ignore[arg-type]

    def accept_eula(self) -> None:
        server_sw.accept_eula(self.manifest.root)

    @recorded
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

    @recorded
    def remove(self, keys: list[str]) -> RemoveResult:
        res = RemoveResult()
        for k in keys:
            mod = self.manifest.find(k)
            if not mod:
                res.not_found.append(k)
                continue
            self.manifest.path_of(mod).unlink(missing_ok=True)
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

    def why(self, key: str) -> tuple[InstalledMod, list[list[InstalledMod]]]:
        """Why a mod is installed: every chain of mods that needs it.

        Each chain starts with a mod that depends on it directly and ends with one nothing
        else needs (usually one added by hand). An empty list means nothing needs the mod.
        """
        mod = self._require(key)
        chains: list[list[InstalledMod]] = []

        def walk(m: InstalledMod, chain: list[InstalledMod]) -> None:
            users = [u for u in self.dependents(m) if u is not mod and u not in chain]  # skip cycles
            if not users:
                if chain:
                    chains.append(chain)
                return
            for u in users:
                walk(u, [*chain, u])

        walk(mod, [])
        return mod, chains

    # ------------------------------------------------------------ pin / toggle

    @recorded
    def set_pinned(self, key: str, pinned: bool) -> InstalledMod:
        mod = self._require(key)
        mod.pinned = pinned
        self.manifest.save()
        return mod

    @recorded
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

    @recorded
    async def import_mrpack(self, pack: Path, progress: Progress | None = None) -> "mrpack.ImportResult":
        """Bring a Modrinth modpack's files into this environment (`fern import`)."""
        return await mrpack.import_pack(self, pack, progress)

    async def export_mrpack(
        self, dest: Path, version: str = "1.0.0", include: list[str] | None = None, progress: Progress | None = None
    ) -> "mrpack.ExportResult":
        """Write this environment as a Modrinth modpack (`fern export`)."""
        return await mrpack.export_pack(self, dest, version, include, progress)

    def undo(self, expected: Path | None = None) -> UndoResult:
        """Put the environment back as it was before the latest change (`fern undo`).

        ``expected``: the snapshot that was shown for confirmation; if another change came in
        since, nothing is done.
        """
        try:
            res = self.history.undo(expected)
        except HistoryError as e:
            raise FernError(str(e)) from None
        self._projects.clear()
        return res

    @recorded
    def toggle(self, key: str) -> InstalledMod:
        mod = self._require(key)
        src = self.manifest.path_of(mod)
        mod.disabled = not mod.disabled
        if src.exists():
            src.rename(self.manifest.path_of(mod))
        self.manifest.save()
        return mod

    def _require(self, key: str) -> InstalledMod:
        mod = self.manifest.find(key)
        if not mod:
            raise FernError(tr("'{key}' はインストールされていません", key=key))
        return mod

    # -------------------------------------------------------------- scan / sync

    @recorded
    async def scan(self, progress: Progress | None = None) -> ScanResult:
        """Register files Fern doesn't know yet: jars in the mods folder, and Modrinth's
        resource packs / shaders (/ data packs, once their folder is set) in theirs."""
        say = progress or (lambda _msg: None)
        res = ScanResult()
        known = {self.manifest.path_of(m) for m in self.manifest.mods}
        res.missing = [m for m in self.manifest.mods if not self.manifest.path_of(m).exists()]
        kinds: dict[Path, str | None] = {}  # unregistered file -> kind
        folders: list[str | None] = [None]
        if not is_plugin_loader(self.loader) and self.side != "server":
            folders += CLIENT_ONLY_KINDS
        if self.manifest.datapacks_dir:
            folders.append("datapack")
        for kind in folders:
            folder = self.manifest.dir_for(kind)
            if folder.is_dir():
                kinds |= {
                    p: kind for p in sorted(folder.iterdir())
                    # packs are usually .zip files; anything Modrinth knows is taken
                    if p.is_file() and p not in known and (kind or p.name.endswith((".jar", ".jar.disabled")))
                }
        jars = list(kinds)
        if not jars:
            return res
        say(tr('{n} 個の未登録ファイルを照合中 (Modrinth)…', n=len(jars)))
        sha1s = await _hash_all(sha1_file, jars)
        matched: dict[Path, ModFile] = {}
        try:
            by_hash = await self.mr.identify(list(sha1s.values()))
            matched = {p: by_hash[h] for p, h in sha1s.items() if h in by_hash}
        except SourceError as e:
            say(str(e))
        rest = [p for p in jars if p not in matched and kinds[p] is None]  # packs: Modrinth only
        if rest and self.use_curseforge:
            say(tr('{n} 個を CurseForge で照合中…', n=len(rest)))
            fps = await _hash_all(curseforge_fingerprint, rest)
            try:
                by_fp = await self.cf.identify(list(fps.values()))
                matched |= {p: by_fp[fp] for p, fp in fps.items() if fp in by_fp}
            except SourceError as e:
                say(str(e))
        rest = [p for p in jars if p not in matched and kinds[p] is None]
        sha256s: dict[Path, str] = {}
        if rest and self.use_hangar:
            say(tr('{n} 個を Hangar で照合中…', n=len(rest)))
            sha256s = await _hash_all(sha256_file, rest)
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
                depends_on=[d.project_id for d in f.dependencies if d.required and d.project_id] if not kinds[p] else [],
                kind=kinds[p],
            )
            self.manifest.mods.append(mod)
            res.added.append(mod)
            if not kinds[p] and (why := side_conflict(project, self.side)):
                res.wrong_side.append((mod, why))
        # packs Modrinth doesn't know are often made by hand: not worth a warning
        res.unknown += [p.name for p in jars if p not in matched and kinds[p] is None]
        self.manifest.save()
        return res

    async def sync(self, progress: Progress | None = None) -> tuple[int, list[str]]:
        """Download every manifest entry whose file is missing (e.g. after cloning fern.toml)."""
        say = progress or (lambda _msg: None)
        missing = [m for m in self.manifest.mods if not self.manifest.path_of(m).exists()]
        errors: list[str] = []
        sem = asyncio.Semaphore(4)

        async def fetch(m: InstalledMod) -> None:
            if not m.url:
                errors.append(tr('{name}: 配布元が直接ダウンロードを許可していません。手動で {filename} を配置してください', name=m.name, filename=m.filename))
                return
            async with sem:
                say(f"↓ {m.name} {m.version}")
                try:
                    path = self.manifest.path_of(m)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    await self._download(m.url, path, m.sha1, m.sha256)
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


@dataclass
class Filters:
    query: str
    sort: str = "relevance"
    category: str | None = None
    kind: str | None = None


def split_filters(text: str) -> Filters:
    """Search words with ``sort:<order>``, ``cat:<category>`` and ``type:<kind>`` taken out."""
    words: list[str] = []
    f = Filters("")
    for w in text.split():
        key, sep, value = w.partition(":")
        key, value = key.lower(), value.lower()
        if sep and value and key == "sort":
            f.sort = value
        elif sep and value and key in ("cat", "category"):
            f.category = value
        elif sep and value and key == "type":
            f.kind = None if value in ("mod", "plugin") else value
        else:
            words.append(w)
    f.query = " ".join(words)
    return f


async def _hash_all[T](fn: Callable[[Path], T], paths: list[Path]) -> dict[Path, T]:
    """``fn`` over every file, in threads (hashlib and file reads let other threads run)."""
    return dict(zip(paths, await asyncio.gather(*(asyncio.to_thread(fn, p) for p in paths)), strict=True))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _exact(query: str, hits: list[Project]) -> Project | None:
    q = _norm(query)
    return next((p for p in hits if _norm(p.slug) == q or _norm(p.name) == q), None)


def _top_level_files(root: Path) -> dict[str, int]:
    return {p.name: p.stat().st_mtime_ns for p in root.iterdir() if p.is_file()}
