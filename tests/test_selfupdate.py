"""Updating Fern itself, against a fake GitHub Releases API."""

import hashlib

import httpx
import pytest

from fern import selfupdate
from fern.sources import SourceError

NEW_BINARY = b"new-fern-binary"
CALLS: list[str] = []
LATEST = {"tag": "v9.0.0", "digest": "sha256:" + hashlib.sha256(NEW_BINARY).hexdigest()}


def handler(request: httpx.Request) -> httpx.Response:
    CALLS.append(request.url.path)
    if request.url.path.endswith("/releases/latest"):
        assets = [
            {"name": name, "size": len(NEW_BINARY), "digest": LATEST["digest"],
             "browser_download_url": f"https://github.com/dl/{name}"}
            for name in ("fern-linux-x86_64", "fern-macos-arm64", "fern-windows-x86_64.exe")
        ]
        return httpx.Response(200, json={"tag_name": LATEST["tag"], "html_url": "https://github.com/r", "assets": assets})
    if request.url.path.startswith("/dl/"):
        return httpx.Response(200, content=NEW_BINARY)
    return httpx.Response(404)


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(selfupdate, "asset_name", lambda: "fern-linux-x86_64")
    CALLS.clear()
    LATEST.update(tag="v9.0.0", digest="sha256:" + hashlib.sha256(NEW_BINARY).hexdigest())
    c = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    yield c
    await c.aclose()


def test_version_comparison():
    assert selfupdate.is_newer(selfupdate.Release("0.10.0", ""), "0.9.1")
    assert not selfupdate.is_newer(selfupdate.Release("0.3.0", ""), "0.3.0")
    assert not selfupdate.is_newer(selfupdate.Release("0.2.9", ""), "0.3.0")


def test_asset_for_platform():
    assert selfupdate.asset_name("Linux", "x86_64") == "fern-linux-x86_64"
    assert selfupdate.asset_name("Darwin", "arm64") == "fern-macos-arm64"
    assert selfupdate.asset_name("Windows", "AMD64") == "fern-windows-x86_64.exe"
    assert selfupdate.asset_name("Linux", "aarch64") is None


async def test_check_asks_github_once_a_day(client):
    rel = await selfupdate.check(client)
    assert (rel.version, rel.asset, rel.sha256) == ("9.0.0", "fern-linux-x86_64", hashlib.sha256(NEW_BINARY).hexdigest())
    assert await selfupdate.check(client) == rel  # from the cache
    assert CALLS.count("/repos/katabame/Fern/releases/latest") == 1
    await selfupdate.check(client, force=True)
    assert CALLS.count("/repos/katabame/Fern/releases/latest") == 2


async def test_check_is_quiet_when_current(client):
    LATEST["tag"] = "v0.0.1"
    assert await selfupdate.check(client) is None


async def test_install_replaces_binary(client, tmp_path):
    exe = tmp_path / "bin" / "fern"
    exe.parent.mkdir()
    exe.write_bytes(b"old")
    exe.chmod(0o755)
    rel = await selfupdate.check(client)
    assert await selfupdate.install(client, rel, exe) == exe
    assert exe.read_bytes() == NEW_BINARY
    assert exe.stat().st_mode & 0o111
    assert sorted(p.name for p in exe.parent.iterdir()) == ["fern"]  # no temp file left


async def test_install_rejects_wrong_hash(client, tmp_path):
    exe = tmp_path / "fern"
    exe.write_bytes(b"old")
    LATEST["digest"] = "sha256:" + "0" * 64
    rel = await selfupdate.check(client, force=True)
    with pytest.raises(SourceError, match="ハッシュ"):
        await selfupdate.install(client, rel, exe)
    assert exe.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == ["fern"]


async def test_install_needs_a_binary_for_this_platform(client, tmp_path, monkeypatch):
    monkeypatch.setattr(selfupdate, "asset_name", lambda: None)
    rel = await selfupdate.check(client, force=True)
    with pytest.raises(SourceError, match="バイナリ"):
        await selfupdate.install(client, rel, tmp_path / "fern")


async def test_install_needs_a_hash(client, tmp_path):
    LATEST["digest"] = ""
    rel = await selfupdate.check(client, force=True)
    with pytest.raises(SourceError, match="検証"):
        await selfupdate.install(client, rel, tmp_path / "fern")
