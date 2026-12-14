"""Modrinth modpacks (.mrpack): reading one into an environment, and writing one from it.

A .mrpack is a zip with ``modrinth.index.json`` (the files to download, with hashes, and the
Minecraft / loader versions) and ``overrides/`` (files copied as they are; ``client-overrides/``
and ``server-overrides/`` for one side only).
See https://support.modrinth.com/en/articles/8802351-modrinth-modpack-format-mrpack
"""

import asyncio
import json
import shutil
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from fern import server as server_sw
from fern.core import Fern, FernError, ScanResult
from fern.hashing import sha1_file, sha512_file
from fern.i18n import tr
from fern.manifest import MANIFEST_NAME, InstalledMod
from fern.models import is_plugin_loader
from fern.sources import SourceError

INDEX = "modrinth.index.json"
# mrpack dependency keys for each loader
LOADER_KEYS = {"fabric": "fabric-loader", "quilt": "quilt-loader", "forge": "forge", "neoforge": "neoforge"}
# hosts a .mrpack may download from; anything else goes into overrides/ as the file itself
ALLOWED_HOSTS = ("cdn.modrinth.com", "github.com", "raw.githubusercontent.com", "gitlab.com")


class PackError(FernError):
    pass


@dataclass
class PackInfo:
    name: str
    version: str
    summary: str
    minecraft: str
    loader: str
    files: list[dict]


@dataclass
class ImportResult:
    downloaded: int = 0
    overrides: int = 0
    skipped: list[str] = field(default_factory=list)  # files for the other side
    errors: list[str] = field(default_factory=list)
    backup: Path | None = None  # files the overrides replaced
    scan: ScanResult | None = None


@dataclass
class ExportResult:
    path: Path
    files: int = 0  # downloaded by the launcher
    overrides: int = 0  # carried inside the pack
    left_out: list[tuple[InstalledMod, str]] = field(default_factory=list)


# --------------------------------------------------------------------------- read


def read_info(pack: Path) -> PackInfo:
    """The pack's name, versions and files, from its index."""
    try:
        with zipfile.ZipFile(pack) as z:
            index = json.loads(z.read(INDEX))
    except FileNotFoundError:
        raise PackError(tr('{path} が見つかりません', path=pack)) from None
    except KeyError:
        raise PackError(tr('{path} に {index} がありません (.mrpack ではありません)', path=pack, index=INDEX)) from None
    except (zipfile.BadZipFile, ValueError) as e:
        raise PackError(tr('{path} を読み込めません: {e}', path=pack, e=e)) from None
    if index.get("game") != "minecraft":
        raise PackError(tr('Minecraft のパックではありません'))
    deps = index.get("dependencies") or {}
    loader = next((l for l, key in LOADER_KEYS.items() if key in deps), None)
    if "minecraft" not in deps or not loader:
        raise PackError(tr('パックの Minecraft / ローダーのバージョンがわかりません'))
    return PackInfo(
        name=index.get("name") or pack.stem,
        version=index.get("versionId") or "",
        summary=index.get("summary") or "",
        minecraft=deps["minecraft"],
        loader=loader,
        files=list(index.get("files") or []),
    )


def _safe(root: Path, rel: str) -> Path | None:
    """``rel`` under ``root``, or None for paths that would leave it (absolute, .., drive letters)."""
    p = PurePosixPath(rel.replace("\\", "/"))
    if p.is_absolute() or not p.parts or ".." in p.parts or ":" in p.parts[0]:
        return None
    return root.joinpath(*p.parts)


def _target(root: Path, rel: str) -> Path | None:
    """Where a pack may write ``rel``: inside the setup, but never fern.toml or Fern's own .fern/
    (a pack must not rewrite the manifest or plant undo history)."""
    dest = _safe(root, rel)
    if dest is None:
        return None
    first = PurePosixPath(rel.replace("\\", "/")).parts[0].lower()  # case-insensitive file systems
    return None if first == ".fern" or first == MANIFEST_NAME else dest


async def import_pack(fern: Fern, pack: Path, progress=None) -> ImportResult:
    """Download the pack's files into the environment, copy its overrides, then register what
    Fern can manage (mods, resource packs, shaders) as `fern scan` does."""
    say = progress or (lambda _msg: None)
    info = read_info(pack)
    if (info.minecraft, info.loader) != (fern.mc, fern.loader):
        raise PackError(
            tr('このパックは {minecraft} / {loader} 用です (この環境は {mc} / {env_loader})', minecraft=info.minecraft, loader=info.loader, mc=fern.mc, env_loader=fern.loader)
        )
    root = fern.manifest.root
    res = ImportResult()
    side = fern.side
    sem = asyncio.Semaphore(4)
    backup = root / ".fern" / "backups" / f"{time.strftime('%Y%m%d-%H%M%S')}-import"

    def set_aside(dest: Path) -> Path:
        """Move a file the pack replaces into the import's backup folder."""
        res.backup = backup
        kept = backup / dest.relative_to(root)
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(dest, kept)
        return kept

    async def fetch(entry: dict) -> None:
        rel = entry.get("path", "")
        dest = _target(root, rel)
        if dest is None:
            res.errors.append(tr('{path}: 環境の外か Fern 自身のファイルを指すため無視しました', path=rel))
            return
        env = entry.get("env") or {}
        if side and env.get(side) == "unsupported":
            res.skipped.append(rel)
            return
        hashes = entry.get("hashes") or {}
        sha1 = hashes.get("sha1")
        async with sem:
            kept = None
            if dest.exists():
                if sha1 and await asyncio.to_thread(sha1_file, dest) == sha1:
                    return  # already there
                kept = set_aside(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            last: Exception | None = None
            say(f"↓ {rel}")
            for url in entry.get("downloads") or []:
                try:
                    await fern._download(url, dest, sha1=sha1)
                    res.downloaded += 1
                    return
                except (FernError, SourceError) as e:  # try the next mirror
                    last = e
            if kept:
                shutil.move(kept, dest)  # nothing replaced it: put it back
        res.errors.append(f"{rel}: {last or tr('ダウンロード先がありません')}")

    await asyncio.gather(*(fetch(e) for e in info.files))

    def copy_overrides() -> None:
        prefixes = ["overrides/", "server-overrides/" if side == "server" else "client-overrides/"]
        with zipfile.ZipFile(pack) as z:
            for item in z.infolist():
                prefix = next((p for p in prefixes if item.filename.startswith(p)), None)
                if prefix is None or item.is_dir():
                    continue
                dest = _target(root, item.filename[len(prefix):])
                if dest is None:
                    res.errors.append(tr('{path}: 環境の外か Fern 自身のファイルを指すため無視しました', path=item.filename))
                    continue
                if dest.exists():
                    set_aside(dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(item) as src, dest.open("wb") as out:
                    shutil.copyfileobj(src, out)
                res.overrides += 1

    await asyncio.to_thread(copy_overrides)  # big packs carry hundreds of files: keep the TUI responsive

    if not fern.manifest.datapacks_dir:
        # data packs in the pack: register them from where it puts them
        for entry in info.files:
            parts = PurePosixPath(entry.get("path", "")).parts
            if "datapacks" in parts[:-1] and _target(root, entry["path"]):
                fern.manifest.datapacks_dir = "/".join(parts[: parts.index("datapacks") + 1])
                break
    res.scan = await fern.scan(progress)
    return res


# -------------------------------------------------------------------------- write


async def loader_version(fern: Fern) -> str:
    """The mod loader's version for the pack index: the installed server's, else the newest."""
    server = fern.manifest.server
    if not (server and server.software == fern.loader):
        try:
            server = await server_sw.latest(fern.client, fern.loader, fern.mc, fern.config.allow_prerelease)
        except SourceError as e:
            raise PackError(str(e)) from None
    if not server:
        raise PackError(tr('{loader} の {mc} 用のバージョンが見つかりません', loader=fern.loader, mc=fern.mc))
    # Fabric: "<loader>+<installer>"; Quilt, Forge and NeoForge: the loader version itself
    return server.build.split("+")[0] if fern.loader == "fabric" else server.build


async def export_pack(
    fern: Fern, dest: Path, version: str = "1.0.0", include: list[str] | None = None, progress=None
) -> ExportResult:
    """Write the environment as a .mrpack. Files Modrinth hosts are listed for download, the rest
    (CurseForge files and whatever ``include`` names, e.g. config) travel inside the pack."""
    say = progress or (lambda _msg: None)
    manifest = fern.manifest
    if is_plugin_loader(fern.loader) or fern.loader not in LOADER_KEYS:
        raise PackError(tr('.mrpack にできるのは Fabric / Quilt / Forge / NeoForge の環境だけです'))
    root = manifest.root
    res = ExportResult(dest)
    overrides: dict[str, Path] = {}
    hosted: list[tuple[InstalledMod, Path, str]] = []
    for m in sorted(manifest.mods, key=lambda m: m.name.lower()):
        path = manifest.path_of(m)
        if m.disabled:
            res.left_out.append((m, tr('無効')))
            continue
        if not path.exists():
            res.left_out.append((m, tr('ファイルがありません (`fern sync` で再取得)')))
            continue
        rel = f"{manifest.dir_name(m.kind)}/{m.filename}"
        if m.url and urlparse(m.url).hostname in ALLOWED_HOSTS:
            hosted.append((m, path, rel))
        else:
            overrides[f"overrides/{rel}"] = path

    async def entry(m: InstalledMod, path: Path, rel: str) -> dict:
        say(f"# {m.filename}")
        sha1, sha512 = await asyncio.gather(
            asyncio.to_thread(sha1_file, path) if not m.sha1 else asyncio.sleep(0, m.sha1),
            asyncio.to_thread(sha512_file, path),
        )
        return {"path": rel, "hashes": {"sha1": sha1, "sha512": sha512}, "downloads": [m.url], "fileSize": path.stat().st_size}

    files = list(await asyncio.gather(*(entry(*h) for h in hosted)))  # hashed in threads, in parallel
    for inc in include or []:
        base = _safe(root, inc)
        if base is None or not base.exists():
            raise PackError(tr('{path} が見つかりません', path=inc))
        for p in [base] if base.is_file() else sorted(q for q in base.rglob("*") if q.is_file()):
            overrides[f"overrides/{p.relative_to(root).as_posix()}"] = p

    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": version,
        "name": manifest.name,
        "files": files,
        "dependencies": {"minecraft": fern.mc, LOADER_KEYS[fern.loader]: await loader_version(fern)},
    }
    def write() -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.part")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(INDEX, json.dumps(index, indent=2, ensure_ascii=False))
                for arc, path in overrides.items():
                    z.write(path, arc)
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)  # left over only when writing failed

    await asyncio.to_thread(write)
    res.files, res.overrides = len(files), len(overrides)
    return res
