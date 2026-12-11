"""Updating Fern itself from GitHub Releases.

Only the standalone binary (built with PyInstaller) replaces itself. When Fern runs from
source (`uv tool install .`, `uv run fern`), it only says how to update.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

from fern import __version__
from fern.config import cache_dir
from fern.sources import SourceError
from fern.i18n import tr

REPO = "katabame/Fern"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
CHECK_INTERVAL = 24 * 60 * 60  # GitHub allows 60 unauthenticated API calls an hour
SOURCE_HINT = tr('ソースから入れている場合は、リポジトリで `git pull` してから `uv tool install --reinstall .` を実行してください')


@dataclass
class Release:
    version: str  # "0.4.0"
    page: str  # release page on GitHub
    asset: str | None = None  # binary for this platform
    url: str | None = None
    sha256: str | None = None
    size: int = 0


def version_tuple(v: str) -> tuple[int, ...]:
    parts = []
    for p in v.lstrip("v").split("."):
        digits = "".join(c for c in p if c.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts)


def is_newer(release: Release, current: str = __version__) -> bool:
    return version_tuple(release.version) > version_tuple(current)


def is_binary() -> bool:
    """Running as the standalone PyInstaller build."""
    return bool(getattr(sys, "frozen", False))


def asset_name(system: str | None = None, machine: str | None = None) -> str | None:
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    if system == "linux" and machine in ("x86_64", "amd64"):
        return "fern-linux-x86_64"
    if system == "darwin" and machine in ("arm64", "aarch64"):
        return "fern-macos-arm64"
    if system == "windows" and machine in ("amd64", "x86_64"):
        return "fern-windows-x86_64.exe"
    return None


async def latest_release(client: httpx.AsyncClient) -> Release | None:
    try:
        r = await client.get(LATEST_API, headers={"Accept": "application/vnd.github+json"})
    except httpx.HTTPError as e:
        raise SourceError(tr('GitHub への接続に失敗しました: {e}', e=e)) from e
    if r.status_code == 404:
        return None
    if r.status_code >= 400:
        raise SourceError(tr('GitHub API エラー {status_code}', status_code=r.status_code))
    data = r.json()
    rel = Release(version=data["tag_name"].lstrip("v"), page=data.get("html_url", ""))
    wanted = asset_name()
    for a in data.get("assets", []):
        if a.get("name") == wanted:
            digest = a.get("digest") or ""
            rel.asset, rel.url, rel.size = wanted, a["browser_download_url"], a.get("size", 0)
            rel.sha256 = digest.removeprefix("sha256:") if digest.startswith("sha256:") else None
    return rel


def _cache_file() -> Path:
    return cache_dir() / "update-check.json"


async def check(client: httpx.AsyncClient, force: bool = False) -> Release | None:
    """A newer Fern release, if any. Asks GitHub at most once a day unless ``force``."""
    path = _cache_file()
    if not force:
        try:
            cached = json.loads(path.read_text("utf-8"))
            if time.time() - cached["checked"] < CHECK_INTERVAL:
                rel = Release(**cached["release"]) if cached.get("release") else None
                return rel if rel and is_newer(rel) else None
        except (OSError, ValueError, KeyError, TypeError):
            pass
    rel = await latest_release(client)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"checked": time.time(), "release": asdict(rel) if rel else None}), "utf-8")
    except OSError:
        pass
    return rel if rel and is_newer(rel) else None


def executable() -> Path:
    return Path(sys.executable).resolve()


def _old_path(exe: Path) -> Path:
    return exe.with_name(exe.stem + ".old" + exe.suffix)


def cleanup(exe: Path | None = None) -> None:
    """Remove the previous binary a Windows update had to leave next to the new one."""
    exe = exe or executable()
    try:
        _old_path(exe).unlink(missing_ok=True)
    except OSError:
        pass


async def install(client: httpx.AsyncClient, release: Release, exe: Path | None = None) -> Path:
    """Replace the running binary with ``release``. Returns the path that was updated."""
    if not release.url or not release.asset:
        raise SourceError(tr('この環境 ({system} {machine}) 向けのバイナリが {version} にありません', system=platform.system(), machine=platform.machine(), version=release.version))
    if not release.sha256:
        raise SourceError(tr('リリースにハッシュがないため検証できません。手動で更新してください: ') + release.page)
    exe = exe or executable()
    tmp = exe.with_name(f".{exe.name}.update")  # same folder, so the final rename is atomic
    h = hashlib.sha256()
    try:
        async with client.stream("GET", release.url) as r:
            if r.status_code >= 400:
                raise SourceError(tr('ダウンロード失敗 (HTTP {status_code})', status_code=r.status_code))
            with tmp.open("wb") as out:
                async for chunk in r.aiter_bytes(1 << 16):
                    out.write(chunk)
                    h.update(chunk)
    except PermissionError:
        raise SourceError(tr('{parent} に書き込めません。権限のある場所に置くか、手動で更新してください', parent=exe.parent)) from None
    except httpx.HTTPError as e:
        tmp.unlink(missing_ok=True)
        raise SourceError(tr('ダウンロード失敗: {e}', e=e)) from e
    if h.hexdigest() != release.sha256.lower():
        tmp.unlink(missing_ok=True)
        raise SourceError(tr('ハッシュが一致しません。更新を中止しました'))
    try:
        tmp.chmod(exe.stat().st_mode | 0o111)
        if os.name == "nt":
            # a running .exe can't be overwritten, but it can be renamed out of the way
            old = _old_path(exe)
            old.unlink(missing_ok=True)
            exe.rename(old)
            try:
                tmp.rename(exe)
            except OSError:
                old.rename(exe)
                raise
        else:
            os.replace(tmp, exe)  # the running process keeps the old inode
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise SourceError(tr('{exe} を置き換えられませんでした: {e}', exe=exe, e=e)) from e
    return exe
